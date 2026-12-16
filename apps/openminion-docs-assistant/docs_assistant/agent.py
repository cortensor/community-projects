"""OpenMinion docs assistant: an Agent that answers questions from a bundled
Markdown corpus, cites its sources, and saves answers only with approval.

Built on the documented ``openminion==0.1.25`` Python surface only:
``Agent``, ``tool``, ``ProviderError``, ``TurnTimeoutError``,
``AgentOutputValidationError``.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from pydantic import BaseModel, Field

from openminion import (
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    tool,
)

from . import search as search_mod

# Module-level context set by configure() before tools are built. Tools are
# plain functions; they read their directories from here.
_CTX: dict = {"docs_dir": None, "outputs_dir": None}

INSTRUCTIONS = (
    "You are a documentation assistant for the OpenMinion Python SDK. "
    "Answer the user's question using ONLY the bundled docs corpus, through "
    "the search_docs, read_doc, and list_docs tools. "
    "Search first, then read the most relevant files before answering. "
    "Cite every doc file you used, by relative path, in the sources field. "
    "If the docs do not cover the question, say so plainly and set "
    "confidence to low instead of inventing an answer. "
    "When the user asks to save an answer, use save_answer; saving needs "
    "operator approval and you must show the exact file first. "
    "Keep answers short and concrete. "
    "NEVER call save_answer unless the user explicitly asks you to save the "
    "answer in this turn. Answering a question is not saving; do not call "
    "save_answer to answer a question. "
    "Your final reply must be the structured Answer: the answer text, the "
    "sources list, and the confidence level. Never reply with free-form "
    "Markdown prose; always return the structured answer."
)


class Answer(BaseModel):
    """Structured answer returned by the agent."""

    answer: str = Field(description="The answer text.")
    sources: list[str] = Field(
        default_factory=list,
        description="Doc files the answer was drawn from, as relative paths.",
    )
    confidence: str = Field(
        default="medium",
        description="high, medium, or low, by how directly the docs cover it.",
    )


def configure(docs_dir: str | Path, outputs_dir: str | Path) -> None:
    """Point the tools at a docs corpus and an outputs directory."""
    _CTX["docs_dir"] = str(docs_dir)
    _CTX["outputs_dir"] = str(outputs_dir)
    Path(outputs_dir).mkdir(parents=True, exist_ok=True)


@tool(min_scope="READ_ONLY", idempotent=True)
def search_docs(query: str, top_k: int = 5) -> str:
    """Search the bundled docs for a question and return ranked matches."""
    docs = search_mod.load_docs(_CTX["docs_dir"])
    hits = search_mod.search(query, docs, top_k=top_k)
    if not hits:
        return "No docs matched that query."
    lines = []
    for hit in hits:
        lines.append(f"- {hit['path']} ({hit['title']}, score {hit['score']}):")
        if hit["snippet"]:
            lines.append(f"  {hit['snippet']}")
    return "\n".join(lines)


@tool(min_scope="READ_ONLY", idempotent=True)
def read_doc(path: str) -> str:
    """Read one bundled doc file by name, e.g. '02-providers.md'."""
    try:
        return search_mod.read_doc(_CTX["docs_dir"], path)
    except (ValueError, FileNotFoundError) as exc:
        return f"Cannot read doc: {exc}"


@tool(min_scope="READ_ONLY", idempotent=True)
def list_docs() -> str:
    """List the bundled docs with their titles."""
    docs = search_mod.load_docs(_CTX["docs_dir"])
    if not docs:
        return "No docs found."
    return "\n".join(f"- {d['path']}: {d['title']}" for d in docs)


@tool(min_scope="WRITE", idempotent=False)
def save_answer(question: str, answer: str, filename: str) -> str:
    """Save a question and its answer as a Markdown file under outputs/.

    The file name must be a plain ``*.md`` name; directories are rejected.
    This tool needs operator approval before it runs.
    """
    name = Path(filename).name
    if not name.endswith(".md") or name != filename or "/" in filename:
        return "Refused: filename must be a plain *.md name without directories."
    target = Path(_CTX["outputs_dir"]) / name
    target.write_text(
        f"# Q: {question}\n\n{answer}\n", encoding="utf-8"
    )
    return f"Saved to {target}"


def build_agent(
    docs_dir: str | Path,
    outputs_dir: str | Path,
    session_id: str = "docs-assistant",
    config_path: str | None = None,
    model: str | None = None,
    plain: bool = False,
) -> Agent:
    """Build the docs assistant agent with its four tools.

    With *plain* set, no ``output_type`` is requested, so the raw text reply
    is returned: useful for the echo-provider wiring check, whose reply is
    not JSON.
    """
    configure(docs_dir, outputs_dir)
    kwargs: dict = {
        "instructions": INSTRUCTIONS,
        "tools": [search_docs, read_doc, list_docs, save_answer],
        "session_id": session_id,
    }
    if not plain:
        kwargs["output_type"] = Answer
    if config_path:
        kwargs["config_path"] = config_path
    if model:
        kwargs["model"] = model
    return Agent(**kwargs)


def ask_operator(tool_name: str, args: dict, approval_id: str) -> bool:
    """Approval callback: show the exact request, ask the operator."""
    print("\n--- approval requested ---", file=sys.stderr)
    print(f"tool: {tool_name}", file=sys.stderr)
    print(f"args: {json.dumps(args, ensure_ascii=False, indent=2)}", file=sys.stderr)
    print(f"approval id: {approval_id}", file=sys.stderr)
    if os.environ.get("DOCS_AGENT_AUTO_APPROVE") == "1":
        print("auto-approved (DOCS_AGENT_AUTO_APPROVE=1)", file=sys.stderr)
        return True
    decision = input("Allow this exact action? [y/N] ").strip().lower()
    return decision in ("y", "yes")


def auto_approve(tool_name: str, args: dict, approval_id: str) -> bool:
    """Approval callback for the demo: auto-approve and log it.

    The demo runs unattended, so there is no operator to ask. Approving a
    tool call here only lets the agent continue (e.g. a stray save_answer
    writes one Markdown file under outputs/); the final answer is still
    validated against the Answer schema, so this cannot smuggle in a bad
    answer. Used only by the demo command.
    """
    print("\n--- approval auto-granted (demo) ---", file=sys.stderr)
    print(f"tool: {tool_name}", file=sys.stderr)
    print(f"args: {json.dumps(args, ensure_ascii=False, indent=2)}", file=sys.stderr)
    print(f"approval id: {approval_id}", file=sys.stderr)
    return True


def markdown_to_answer(raw_text: str) -> Answer:
    """Convert a free-form Markdown reply into a structured Answer.

    Fallback for models that ignore the structured-output instruction and
    return plain Markdown. The body becomes the answer, doc filenames
    mentioned in the text (or listed on a 'Sources:' line) become the
    sources, and confidence is low because the model did not follow the
    structured format. The returned Answer is a validated pydantic model,
    so this still goes through the Answer schema.
    """
    text = (raw_text or "").strip()
    sources: list[str] = []
    body_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        # A "Sources:" line lists doc files; fold them into sources.
        if stripped.lower().startswith("sources:"):
            rest = stripped[len("Sources:"):].strip()
            for part in re.split(r"[,;\s]+", rest):
                name = part.strip().strip("`\"'()[]")
                if name.endswith(".md"):
                    sources.append(name)
            continue
        body_lines.append(line)
        # Any doc filename mentioned inline is a source.
        for name in re.findall(r"\b\d{2}-[a-z0-9][a-z0-9\-]*\.md\b", line):
            if name not in sources:
                sources.append(name)
    # Dedupe, preserving order.
    seen: set[str] = set()
    deduped: list[str] = []
    for name in sources:
        if name not in seen:
            seen.add(name)
            deduped.append(name)
    answer = "\n".join(body_lines).strip() or text
    return Answer(answer=answer, sources=deduped, confidence="low")


def run_question(
    agent: Agent,
    question: str,
    timeout_seconds: float = 180,
    approval_callback=None,
):
    """Run one question and return the AgentRunResult (raises on failure)."""
    return agent.run(
        question,
        timeout_seconds=timeout_seconds,
        approval_callback=approval_callback,
    )


def format_result(result) -> str:
    """Render a run result as human-readable text plus the validated JSON."""
    out: Answer | None = getattr(result, "output", None)
    lines = []
    if out is not None:
        lines.append(out.answer)
        lines.append("")
        lines.append("Sources: " + (", ".join(out.sources) if out.sources else "none"))
        lines.append(f"Confidence: {out.confidence}")
    else:
        lines.append(result.text)
    lines.append(f"(session={result.session_id} run={result.run_id})")
    return "\n".join(lines)


__all__ = [
    "Answer",
    "AgentOutputValidationError",
    "ProviderError",
    "TurnTimeoutError",
    "ask_operator",
    "auto_approve",
    "build_agent",
    "configure",
    "format_result",
    "list_docs",
    "markdown_to_answer",
    "read_doc",
    "run_question",
    "save_answer",
    "search_docs",
]

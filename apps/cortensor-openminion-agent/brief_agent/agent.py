"""Research-brief agent built on the OpenMinion 0.1 Python SDK.

Workflow (one useful, repeatable job): take a topic, search the public web
with the read-only tools, open the most relevant pages, and return one cited
brief as Markdown + JSON. The verified run used the Gemini free-tier config
(agents-gemini.json); the default agents.json points at a free keyless
endpoint that has not yet been verified live. No wallet, no spending.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from openminion import Agent, AgentOutputValidationError, ProviderError
from pydantic import BaseModel, Field

from .tools import (
    clear_recorded_urls,
    fetch_url,
    fetched_urls,
    recorded_urls,
    search_web,
)

MAX_TOOL_CALLS = 6
TURN_TIMEOUT_SECONDS = 600

INSTRUCTIONS = (
    "You are a careful research assistant. Research the user's topic with "
    "the read-only web tools, then return one cited brief. Your FIRST action "
    "must be a search_web call — never answer from memory and never refuse "
    "for lack of live data, because the tools give you the live data. Rules: "
    "call search_web 2-3 times with different angles; open the 2-3 most "
    "relevant pages with fetch_url; use at most 6 tool calls in total; "
    "cite ONLY URLs the tools actually returned; if a tool fails, say so "
    "briefly in the summary and use only what the tools returned; write "
    "the brief in the same language as the topic. "
    "IMPORTANT: call search_web and fetch_url with ONLY their normal "
    "arguments (query, count, url). Do NOT add a task_update field to any "
    "tool call — the task is already set and adding one breaks the run. "
    "YOUR FINAL ANSWER MUST BE PLAIN MARKDOWN PROSE — do NOT return JSON, "
    "a JSON object, or a code block. Format it exactly like this: a short "
    "title line, then a 3-5 sentence summary paragraph, then 3-6 numbered "
    "key points (one per line, starting with '1. ', '2. ', ...), then a "
    "line that says 'Sumber:' followed by the full URLs of every source "
    "you used, one URL per line. The brief is incomplete without the "
    "Sumber section — list at least 3 URLs there. Copy the URLs exactly "
    "as the tools returned them."
)


class Brief(BaseModel):
    """Structured brief returned by the agent."""

    title: str = Field(description="Short title of the brief.")
    summary: str = Field(description="3-5 sentence summary of the findings.")
    key_points: list[str] = Field(description="3-6 bullet findings.")
    citations: list[str] = Field(
        description="Source URLs actually returned by the tools."
    )


def slugify(text: str) -> str:
    """Make a filesystem-safe slug from a topic."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if len(slug) > 60:
        # Plain truncation made long topics that differ only past
        # char 60 collide and overwrite each other's artifacts;
        # keep a hash of the full slug inside the 60-char budget.
        digest = hashlib.sha1(slug.encode("utf-8")).hexdigest()[:8]
        slug = slug[:51].strip("-") + "-" + digest
    if slug:
        return slug
    # Non-ASCII topics (e.g. CJK) slugify to nothing; a bare "brief"
    # would make every such topic overwrite the previous artifacts.
    digest = hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:8]
    return f"brief-{digest}"


def _brief_from_raw_text(topic: str, raw_text: str) -> Brief:
    """Fallback when the model reply is not valid structured output.

    The agent instructions ask for Markdown prose: a title line, a summary
    paragraph, numbered key points, and a 'Sumber:' section with one URL
    per line. The runtime prefixes the final answer with the agent id
    (``brief-agent: ...``) and the closure judge may re-list the sources
    as numbered items, so strip both before parsing.
    """
    text = raw_text.strip()
    # Strip the leading "brief-agent: " prefix added by the runtime —
    # only that exact id, or a title like "Solana: meme coins" loses
    # its first word.
    text = re.sub(r"^brief-agent:\s+", "", text, count=1, flags=re.IGNORECASE)
    lines = [line.strip() for line in text.splitlines()]

    def _clean_heading(line: str) -> str:
        return line.lstrip("#").strip().strip("*").strip()

    # Everything from the sources heading on is the source list, never
    # key points: a numbered source list without URLs ("1. Solana
    # documentation") would otherwise be parsed as findings.
    # Heading-shaped only: "Sumber:", "## Sources", "**Referensi:**", or
    # "Sumber: https://..." on one line. A bare prefix match also fired
    # on prose ("Sources of growth include..."), which cut every key
    # point after it, while heading forms ("## Sources") were missed
    # entirely and their numbered source names became key points.
    # Indonesian briefs (the topic language drives the reply language)
    # head the list "Daftar Pustaka:" / "Rujukan:" / "Sumber-sumber:"
    # as often as "Sumber:" — unrecognised, their numbered source
    # names were parsed as key points.
    sources_re = re.compile(
        r"^(?:#{1,6}\s*)?(?:\*\*|__)?\s*"
        r"(?:daftar\s+pustaka|sumber(?:-sumber)?|rujukan|bibliografi"
        r"|sources?|referensi|references?)"
        r"\s*(?::\s*)?(?:\*\*|__)?\s*(?::\s*(?:https?://\S+)?)?\s*$",
        re.IGNORECASE,
    )

    title = topic.strip()
    title_index = -1
    title_from_line = False
    for index, line in enumerate(lines):
        if not line:
            continue
        title_index = index
        if line.startswith("#"):
            candidate = _clean_heading(line)
            if candidate:
                title = candidate
                title_from_line = True
            break
        # A reply that starts straight with its key points (or a URL /
        # the sources heading) has no title line: taking "1. First
        # finding..." as the title duplicated the point as the heading.
        if (
            re.match(r"^(?:\d+[.)]|[-*•])\s+", line)
            or line.startswith(("http://", "https://"))
            or sources_re.match(line)
        ):
            break
        if len(line) < 100:
            title = line.strip("*").strip()
            title_from_line = True
        break
    sources_index = next(
        (i for i, line in enumerate(lines) if sources_re.match(line)),
        len(lines),
    )

    # Key points: numbered or bulleted list items, markdown cleaned.
    # Items containing a URL are sources, not points. A plain line right
    # after a point line is that point's description.
    points: list[str] = []
    for index, line in enumerate(lines[:sources_index]):
        match = re.match(r"^(?:\d+[.)]|[-*•])\s+(.+)$", line)
        if not match:
            continue
        point = match.group(1).strip()
        # Strip bold/italic markers (including unbalanced leftovers such
        # as "**" after a nested "*...*" title).
        point = re.sub(r"\*\*([^*]+)\*\*", r"\1", point)
        point = point.replace("**", "").strip("*").strip()
        # Items carrying an actual URL are sources, not points — but a
        # bare substring check also dropped findings that merely mention
        # the protocol ("http adoption rose...", "HTTPS is now...").
        if not point or re.search(r"https?://|\bwww\.", point, re.IGNORECASE):
            continue
        if index + 1 < len(lines):
            nxt = lines[index + 1]
            if (
                nxt
                and not nxt.startswith("#")
                and not sources_re.match(nxt)
                # A conclusion line right after the last point is its
                # own section, not that point's description.
                and not re.match(
                    r"^(?:kesimpulan|conclusion|penutup)\b", nxt, re.IGNORECASE
                )
                and not re.match(r"^(?:\d+[.)]|[-*•])\s+", nxt)
                and not nxt.startswith(("http://", "https://"))
                and len(nxt) > 20
            ):
                title_part = point.rstrip(":").strip()
                desc = re.sub(r"\*\*([^*]+)\*\*", r"\1", nxt)
                desc = desc.replace("**", "").strip()
                point = f"{title_part}: {desc}"
        if point not in points:
            points.append(point)
    points = points[:6]

    # Summary: first substantial paragraph that is not a heading, list
    # item, or URL line.
    summary = ""
    for index, line in enumerate(lines[:sources_index]):
        # Skip the title line only when it actually became the title:
        # a long first paragraph (>= 100 chars) is the summary itself,
        # and skipping it left the raw-text fallback (points + sources
        # included) as the "summary".
        if not line or (index == title_index and title_from_line):
            continue
        if line.startswith("#"):
            continue
        if sources_re.match(line):
            continue
        if re.match(r"^(?:\d+[.)]|[-*•])\s+", line):
            continue
        if line.startswith(("http://", "https://")):
            continue
        if len(line) < 40:
            continue
        summary = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        break
    if not summary:
        # Fallback: prose lines only. Dumping every line up to the
        # sources heading made the "summary" a verbatim copy of the
        # key-points list when the reply had no summary paragraph.
        prose = [
            line
            for index, line in enumerate(lines[:sources_index])
            if line
            and not (index == title_index and title_from_line)
            and not line.startswith("#")
            and not sources_re.match(line)
            and not re.match(r"^(?:\d+[.)]|[-*•])\s+", line)
            and not line.startswith(("http://", "https://"))
        ]
        summary = (
            "\n".join(prose).strip()[:1500]
            or "The model returned no usable summary."
        )

    urls: list[str] = []
    for url in re.findall(r"https?://[^\s\"')\]]+", text):
        url = url.rstrip(".,)")
        if url not in urls:
            urls.append(url)

    return Brief(
        title=title,
        summary=summary,
        key_points=points,
        citations=urls,
    )


def _one_line(value: object) -> str:
    """Collapse to one line: a newline in the topic/model label (both
    caller/config supplied, unlike the sanitised brief fields) would
    otherwise inject a fake heading/Sources section into the artifact,
    and raw < > would render as HTML in Markdown viewers."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text.replace("<", "&lt;").replace(">", "&gt;")


def _render_markdown(topic: str, brief: Brief, model: str) -> str:
    lines = [f"# {_one_line(brief.title)}", ""]
    lines.append(f"**Topic:** {_one_line(topic)}")
    lines.append(
        "**Generated:** "
        + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        + f" | **Model:** {_one_line(model)} (via OpenMinion 0.1)"
    )
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(_one_line(brief.summary))
    lines.append("")
    if brief.key_points:
        lines.append("## Key points")
        lines.append("")
        for point in brief.key_points:
            lines.append(f"- {_one_line(point)}")
        lines.append("")
    lines.append("## Sources")
    lines.append("")
    if brief.citations:
        for index, url in enumerate(brief.citations, start=1):
            lines.append(f"{index}. {_one_line(url)}")
    else:
        lines.append("No sources were returned by the tools for this run.")
    lines.append("")
    return "\n".join(lines)


def _model_label_from_config(config_path: str | Path) -> str:
    """Name the real model from the agent config (never hardcode one).

    Any malformed shape (top-level list, agents as a list, ...) yields
    "unknown model" instead of crashing before the Agent even starts;
    the SDK then reports the config error itself.
    """
    try:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "unknown model"
    if not isinstance(config, dict):
        return "unknown model"
    agents = config.get("agents")
    if not isinstance(agents, dict):
        agents = {}
    default_agent = config.get("default_agent")
    if not isinstance(default_agent, str) or default_agent not in agents:
        default_agent = next(iter(agents), "")
    agent_cfg = agents.get(default_agent)
    overrides = (
        agent_cfg.get("provider_config_overrides")
        if isinstance(agent_cfg, dict)
        else None
    )
    if not isinstance(overrides, dict) or not overrides:
        providers = config.get("providers")
        openai_cfg = providers.get("openai") if isinstance(providers, dict) else None
        overrides = openai_cfg if isinstance(openai_cfg, dict) else {}
    model = str(overrides.get("model") or "unknown model").strip()
    base_url = str(overrides.get("base_url") or "")
    # Hostname match, not substring: a lookalike host or path
    # (generativelanguage.googleapis.com.evil.example) must not earn
    # the honest "Gemini (free tier)" label.
    host = (urllib.parse.urlparse(base_url).hostname or "").lower()
    if host == "generativelanguage.googleapis.com":
        return f"Gemini {model} (free tier)"
    if host == "pollinations.ai" or host.endswith(".pollinations.ai"):
        return f"Pollinations {model} (free, no key)"
    return model


def _citation_key(url: str) -> tuple:
    """Identity of a cited page, ignoring spelling variants of it.

    The same page arrives spelled several ways in one run — the search
    result ("http://example.com/a#frag"), the fetched final URL after
    the https/trailing-slash redirect ("https://example.com/a/"), a
    default port, a capitalised host — and exact-string dedupe cited
    it two or three times, wasting slots under the cap. Scheme,
    fragment, default port, host case, and a trailing path slash do
    not change which page it is; host (www. included), non-default
    port, path, and query do. The first spelling seen is the one
    cited, and it is always a URL a tool actually returned.
    """
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return (url,)
    # IDNA spelling is the same host: a search result spelled
    # "münchen.de" and the fetched final URL spelled
    # "xn--mnchen-3ya.de" cited the same page twice.
    try:
        host = host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        pass
    if not host:
        return (url,)
    if port in (80, 443):
        port = None
    path = parsed.path.rstrip("/") or "/"
    return (host, port, path, parsed.query)


def _verified_citations(recorded: list[str]) -> list[str]:
    """Dedupe tool-returned URLs (first-seen order), capped at 6."""
    seen_keys: set[tuple] = set()
    seen: list[str] = []
    for url in recorded:
        if not url:
            continue
        key = _citation_key(url)
        if key not in seen_keys:
            seen_keys.add(key)
            seen.append(url)
    return seen[:6]


def _citation_urls(fetched: list[str], recorded: list[str]) -> list[str]:
    """Citations: pages actually opened first, then search results.

    Search records up to 5 URLs per query, so pure first-seen order
    would fill the cap with unread results and drop the fetched pages
    the brief is actually based on.
    """
    return _verified_citations(list(fetched) + list(recorded))


# Scheme/www URLs, e-mail addresses, and bare domains ("solana.com/learn",
# "invented.example") all smuggle an unverified source into prose. The
# bare-domain arm is generic over the TLD but spares file-name-like
# suffixes so legitimate prose ("Node.js", "agents-gemini.json") survives
# — including multi-extension names ("model.onnx.json", "dump.sql.gz"),
# whose middle extension used to be read as a TLD and stripped, leaving
# mangled prose behind ("See.json"). A domain immediately followed by
# ".<file extension>" is a file name, not a source. Localhost and
# inet_aton address spellings ("localhost:8080/admin", "127.1/admin",
# "2130706433/admin", "0x7f000001") smuggle the same way, but only with
# a port/path (or as a full 8-digit hex address): the bare word
# "localhost" and plain numbers are ordinary prose and survive.
# Domain labels are Unicode ([^\W_] = letter/digit) and the dot may be
# ideographic/fullwidth: "münchen.de" and "example。com" are the same
# smuggled source in IDNA spelling and used to pass untouched. A
# non-ASCII TLD ("example.cоm" with a Cyrillic о, "example.рф") is the
# same trick one label later; that arm requires an ASCII letter/digit
# in the label before the dot so ordinary CJK prose ("…です。次の…",
# no ASCII label) is still not a "domain". Underscore domains in
# e-mail ("tips@ex_ample.com") and public IPv6 literals (bracketed or
# bare "::" form) smuggle the same way and are stripped too; a plain
# clock time ("12:30:45", no "::") survives.
_FILE_EXTS = (
    r"js|ts|md|py|json|txt|csv|html?|css|png|jpe?g|gif|webp|svg|"
    r"mp[34]|wav|pdf|docx?|xlsx?|pptx?|zip|tar|gz|ya?ml|toml|xml|sh|rs|"
    r"go|java|cpp|hpp|onnx|sql|heic|heif|flac|epub|parquet|gguf|ggml|"
    r"apk|avif|odt|ods|odp|rar|xz|bz2|bak|log|ini|cfg|conf|env|lock|"
    r"wasm|bin|exe|dll|dylib|so|ps1|bat|cmd|ipynb|pkl|npy|safetensors|"
    r"tflite|proto|graphql|prisma|hcl|nix|db|sqlite|ckpt|pt|pb|mov|mkv|"
    r"webm|avi"
)
_ADDR_SUFFIX = r"(?:(?::\d+)(?:/[^\s\"')\]]*)?|/[^\s\"')\]]*)"
_URL_IN_PROSE_RE = re.compile(
    r"https?://[^\s\"')\]]+"
    r"|\bwww\.[^\s\"')\]]+"
    r"|\b[\w.+-]+@(?:[\w-]+[.。．])+[^\W\d_]{2,}\b"
    # Bare IPv4 with optional port/path ("8.8.8.8/admin"); a three-part
    # version number ("1.2.3") does not match and survives.
    r"|\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?:[/?#][^\s\"')\]]*)?"
    r"|\blocalhost" + _ADDR_SUFFIX +
    r"|\[(?:[0-9a-fA-F]{0,4}:){2,}[0-9a-fA-F:.]*\](?::\d+)?(?:/[^\s\"')\]]*)?"
    r"|\b[0-9a-fA-F]{0,4}(?::[0-9a-fA-F]{0,4})*::[0-9a-fA-F:]*(?:/[^\s\"')\]]*)?"
    r"|\b127(?:\.\d{1,3}){1,2}" + _ADDR_SUFFIX +
    r"|\b\d{8,10}" + _ADDR_SUFFIX +
    r"|\b0[xX][0-9a-fA-F]{8}\b(?::\d+)?(?:/[^\s\"')\]]*)?"
    r"|\b(?:[^\W_](?:[^\W_-]*[^\W_])?[.。．])+"
    r"(?!(?:" + _FILE_EXTS + r")\b)" +
    r"[a-z]{2,}(?!\.(?:" + _FILE_EXTS + r")\b)(?:[:/?#][^\s\"')\]]*)?"
    # Non-ASCII TLD, ASCII-bearing label before the final dot.
    r"|\b(?:[^\W_](?:[^\W_-]*[^\W_])?[.。．])*"
    r"[a-zA-Z0-9][^\W_-]*[.。．]"
    r"(?!(?:" + _FILE_EXTS + r")\b)" +
    r"[^\W\d_]{2,}(?!\.(?:" + _FILE_EXTS + r")\b)(?:[:/?#][^\s\"')\]]*)?",
    re.IGNORECASE,
)


def _clean_prose(value: object) -> str:
    """One-line prose with model-supplied URLs removed.

    Citations come only from tool-returned URLs (Sources section);
    a URL the model embeds in its title/summary/points would smuggle
    an unverified source past that rule, so prose never carries one.
    """
    text = _URL_IN_PROSE_RE.sub("", str(value or ""))
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return text.strip(" \t-–—:;,")


def _sanitize_brief(topic: str, brief: Brief, citations: list[str]) -> Brief:
    """Normalize a model brief before it becomes the artifact."""
    title = _clean_prose(brief.title) or _clean_prose(topic) or "Research brief"
    # Cap lengths like the title already was: an unbounded summary/point
    # (model returned a whole page back) made a multi-hundred-KB artifact.
    summary = (
        _clean_prose(brief.summary) or "The model returned no usable summary."
    )[:4000]
    raw_points = brief.key_points
    if isinstance(raw_points, str):
        raw_points = [raw_points]
    elif not isinstance(raw_points, (list, tuple)):
        raw_points = []
    points: list[str] = []
    for raw in raw_points:
        point = _clean_prose(raw)[:1000]
        if point and point not in points:
            points.append(point)
    return Brief(
        title=title[:200],
        summary=summary,
        key_points=points[:6],
        citations=citations,
    )


def run_brief(
    topic: str,
    *,
    config_path: str | Path,
    output_dir: str | Path,
    model_label: str | None = None,
) -> dict:
    """Run one research brief and write the Markdown + JSON artifacts."""
    topic = topic.strip()
    if not topic:
        raise ValueError("topic is empty")
    if model_label is None:
        model_label = _model_label_from_config(config_path)
    # The free endpoint ignores the credential, but the SDK requires the
    # credential variable to be set for a custom OpenAI-compatible provider.
    os.environ.setdefault("OPENAI_COMPATIBLE_API_KEY", "free")
    # Citations must belong to this run only, even when run_brief is
    # called more than once in the same process.
    clear_recorded_urls()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    with Agent(
        instructions=INSTRUCTIONS,
        output_type=Brief,
        config_path=str(config_path),
        agent_id="brief-agent",
        tools=[search_web, fetch_url],
        session_id=f"brief-{slugify(topic)}",
    ) as agent:
        try:
            result = agent.run(
                f"Research this topic and return the brief: {topic}\n"
                f"Use at most {MAX_TOOL_CALLS} tool calls.",
                timeout_seconds=TURN_TIMEOUT_SECONDS,
            )
            brief = result.output
        except AgentOutputValidationError as exc:
            brief = _brief_from_raw_text(topic, exc.raw_text)
        except ProviderError:
            raise

    # Citations come ONLY from URLs the tools actually returned during
    # this run (recorded by the tools themselves). Model-claimed
    # citations are dropped: the model can forget sources, but it can
    # also invent them, and a "cited brief" must never cite a page no
    # tool ever returned. If no tool returned a URL, the brief honestly
    # has no citations. Pages actually opened are cited before search
    # results, and URLs embedded in the model's prose are stripped.
    brief = _sanitize_brief(
        topic, brief, _citation_urls(fetched_urls(), recorded_urls())
    )

    slug = slugify(topic)
    markdown_path = output_dir / f"brief-{slug}.md"
    json_path = output_dir / f"brief-{slug}.json"
    markdown_path.write_text(
        _render_markdown(topic, brief, model_label), encoding="utf-8"
    )
    json_path.write_text(
        brief.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    return {
        "topic": topic,
        "brief": brief,
        "markdown_path": str(markdown_path),
        "json_path": str(json_path),
    }

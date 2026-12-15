"""A tiny scripted model that runs on your machine: no network, no key.

`rehearse check` uses it to see what OpenMinion does with a skill (does it load, how much of the
recipe reaches the model) without paying for a single token. The tests use it to drive the whole
pipeline. It is not a judge of quality: only a real model can tell you whether the agent follows
the recipe well, which is what `rehearse run` is for.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from .observe import SELECTOR_MARKER, SNIPPET_HEADER, request_text

PickPolicy = Callable[[str, list[str]], list[str]]
_STOP = set("a an the and or of to in on for with by is are be each every it its this that at as from into than then".split())


def pick_first(_request: str, catalog: list[str]) -> list[str]:
    return catalog[:1]


def pick_only(skill_id: str) -> PickPolicy:
    return lambda _req, catalog: [skill_id] if skill_id in catalog else []


_NOT_KEYWORDS = _STOP | set("user users asks task tasks needs when what your have about help make want".split())


def keywords_for(title: str, triggers: list[str]) -> list[str]:
    """Words from the skill's title and triggers that a request for it would likely contain."""
    words = re.findall(r"[a-z][a-z0-9-]+", " ".join([title, *triggers]).lower())
    stems = {w[:-3] if w.endswith("ing") and len(w) > 6 else w for w in words if len(w) >= 4 and w not in _NOT_KEYWORDS}
    return sorted(stems)


def pick_by_keywords(skill_id: str, keywords: list[str]) -> PickPolicy:
    words = [k.lower() for k in keywords]
    return lambda req, catalog: [skill_id] if skill_id in catalog and any(w in req.lower() for w in words) else []


def _completion(content: str, model: str = "rehearsal-stub") -> dict[str, Any]:
    return {
        "id": "rehearsal-stub",
        "object": "chat.completion",
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": None,  # no usage: Rehearsal falls back to its own size estimate and says so
    }


def _schema_of(body: dict[str, Any]) -> dict[str, Any] | None:
    for tool in body.get("tools") or []:
        fn = tool.get("function") or {}
        if fn.get("name") == "submit_output":
            return fn.get("parameters") or {}
    return None


def _minimal(schema: dict[str, Any], defs: dict[str, Any]) -> Any:
    if "$ref" in schema:
        return _minimal(defs.get(schema["$ref"].split("/")[-1], {}), defs)
    if "default" in schema:
        return schema["default"]
    if "anyOf" in schema:
        return _minimal(schema["anyOf"][0], defs)
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        props = schema.get("properties") or {}
        return {k: _minimal(v, defs) for k, v in props.items() if k in (schema.get("required") or [])}
    return {"array": [], "string": "", "boolean": False, "integer": 0, "number": 0}.get(kind or "", None)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and len(w) > 2}


class StubModel:
    """Answers each kind of OpenMinion call with something the runtime accepts."""

    def __init__(self, pick: PickPolicy = pick_first) -> None:
        self.pick = pick

    def __call__(self, body: dict[str, Any]) -> dict[str, Any]:
        text = request_text(body)
        schema = _schema_of(body)
        if SELECTOR_MARKER in text:
            m = re.search(r'User message:\s*"(.*?)"\s*(?:\n|Rules:)', text, re.DOTALL)
            catalog = list(dict.fromkeys(re.findall(r"\bid=([^\s|]+)", text)))
            return _completion(json.dumps({"skill_ids": self.pick(m.group(1) if m else text, catalog), "intent": "stub"}))
        if "freshness-routing classifier" in text:
            return _completion(json.dumps({
                "intent": "task", "domain": "general", "time_sensitive": False, "needs_live_data": False,
                "needs_sources": False, "needs_exact_date": False, "answer_mode": "local_only",
                "reason": "stub", "confidence": 0.9,
            }))
        if "ANSWER TO GRADE" in text:
            return _completion(json.dumps(self._grade(text)))
        if "practice requests" in text and "WHEN TO USE IT" in text:
            return _completion(json.dumps(self._draft(text)))
        if schema is not None and "Tool-calling contract" in text and "You MUST call `submit_output`" in text:
            return _completion(json.dumps(_minimal(schema, schema.get("$defs") or {})))
        return _completion(self._act(text))

    # ---- the agent's answer -------------------------------------------------------------------
    @staticmethod
    def _act(text: str) -> str:
        i = text.find(SNIPPET_HEADER)
        if i < 0:
            return "Here is a direct answer. (stub model: no skill guidance was in the prompt)"
        snippet = text[i:]
        steps = re.findall(r"^#{2,3}\s+(.+)$", snippet, re.M)
        lines = ["Following the skill guidance I was given (stub model):"]
        lines += [f"{n}. {s.strip()}" for n, s in enumerate(steps, 1)] or ["1. (the guidance had no steps I could see)"]
        if "[truncated]" in snippet:
            lines.append("The rest of the guidance was cut off before it reached me.")
        return "\n".join(lines)

    # ---- the judge ----------------------------------------------------------------------------
    @staticmethod
    def _grade(text: str) -> dict[str, Any]:
        checks_block = text.split("USER REQUEST:", 1)[0]
        checks = [m.group(1).strip() for m in re.finditer(r"^\s*\d+\.\s+(.+)$", checks_block, re.M)]
        fenced = re.search(r"^(ANSWER-[0-9a-f]+)\n(.*?)\n\1$", text, re.M | re.S)
        answer = fenced.group(2) if fenced else text.split("<<<", 1)[-1].split(">>>", 1)[0]
        have = _words(answer)
        verdicts = []
        for check in checks:
            need = _words(check)
            ok = bool(need) and len(need & have) / len(need) >= 0.6
            verdicts.append({"check": check, "passed": ok,
                             "evidence": "most key words appear in the answer" if ok else "key words missing from the answer"})
        return {"verdicts": verdicts, "summary": f"stub judge: {sum(v['passed'] for v in verdicts)}/{len(verdicts)} checks"}

    # ---- the case writer ----------------------------------------------------------------------
    @staticmethod
    def _draft(text: str) -> dict[str, Any]:
        n_use = int((re.search(r"Write (\d+) requests", text) or [0, 3])[1])
        n_skip = int((re.search(r"Then write (\d+) near-miss", text) or [0, 2])[1])
        trig_block = text.split("WHEN TO USE IT:", 1)[-1].split("\n\n", 1)[0]
        triggers = [t.strip("- ").strip() for t in trig_block.splitlines() if t.strip("- ").strip()] or ["this task"]
        cases = [{"id": f"use-{i + 1}", "request": f"Can you help me with {triggers[i % len(triggers)].lower()}?",
                  "expect": "use", "note": "stub draft"} for i in range(n_use)]
        cases += [{"id": f"skip-{i + 1}", "request": ["What's a good name for a cat?", "Translate 'good morning' to French.",
                                                       "What is 17 times 23?"][i % 3], "expect": "skip", "note": "stub draft"}
                  for i in range(n_skip)]
        return {"cases": cases}

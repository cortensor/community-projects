"""Read one case's recorded model calls and answer three questions:

1. Did OpenMinion's skill picker choose the rehearsed skill?  (the SDK result does not say which)
2. How much of the recipe actually reached the model?        (steps and checks found in the prompt)
3. What did the model answer?                                 (so a reply OpenMinion swapped out can be spotted)
4. What did the turn cost?                                    (calls and tokens)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .skillfile import SkillDoc, approx_tokens, normalize

SELECTOR_MARKER = "internal skill selection helper"
SNIPPET_HEADER = "[SKILL SNIPPET]"
TRUNCATION_MARK = "[truncated]"


def request_messages(body: dict[str, Any]) -> list[str]:
    """The text of each message in a model request, one string per message."""
    out: list[str] = []
    for m in body.get("messages") or []:
        c = m.get("content")
        if isinstance(c, str):
            out.append(c)
        elif isinstance(c, list):
            out.append("\n".join(str(p.get("text", "")) for p in c if isinstance(p, dict)))
    return out


def request_text(body: dict[str, Any]) -> str:
    return "\n".join(request_messages(body))


def response_text(payload: Any) -> str:
    """The reply's text, plus the arguments of any native tool calls (structured replies often use them)."""
    try:
        msg = payload["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        return ""
    if not isinstance(msg, dict):
        return ""
    parts = [str(msg.get("content") or "")]
    for call in msg.get("tool_calls") or []:
        fn = (call or {}).get("function") or {}
        args = fn.get("arguments")
        parts.append(args if isinstance(args, str) else json.dumps(args or {}))
    return "\n".join(p for p in parts if p)


def _find_skill_ids(data: Any) -> list[str] | None:
    """Find "skill_ids" whether the picker replied with plain JSON, a {"tool_calls": [...]} wrapper,
    or tool-call arguments."""
    if isinstance(data, dict):
        if isinstance(data.get("skill_ids"), list):
            return [str(i).strip() for i in data["skill_ids"] if str(i).strip()]
        for value in data.values():
            if isinstance(value, str) and "skill_ids" in value:
                try:
                    value = json.loads(value)
                except json.JSONDecodeError:
                    continue
            found = _find_skill_ids(value)
            if found is not None:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _find_skill_ids(item)
            if found is not None:
                return found
    return None


def _parse_pick(text: str) -> list[str] | None:
    """Read the picker's choice; tolerate code fences, prose and several JSON blobs."""
    decoder = json.JSONDecoder()
    for start in [m.start() for m in re.finditer(r"\{", text)]:
        try:
            data, _ = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        found = _find_skill_ids(data)
        if found is not None:
            return found
    return None


def _respond_calls(payload: Any) -> list[dict[str, Any]]:
    """Arguments of every `respond` call in a reply: native tool calls, or calls the model wrote as JSON
    in its text ({"tool_calls": [{"name": "respond", "arguments": {...}}]}); OpenMinion accepts both."""
    try:
        msg = payload["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        return []
    if not isinstance(msg, dict):
        return []
    found: list[dict[str, Any]] = []

    def take(name: Any, args: Any) -> None:
        if name != "respond":
            return
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                return
        if isinstance(args, dict):
            found.append(args)

    for call in msg.get("tool_calls") or []:
        fn = (call or {}).get("function") or {}
        take(fn.get("name"), fn.get("arguments"))
    content = msg.get("content")
    if not found and isinstance(content, str) and "respond" in content:
        decoder = json.JSONDecoder()
        for start in [m.start() for m in re.finditer(r"\{", content)]:
            try:
                data, _ = decoder.raw_decode(content[start:])
            except json.JSONDecodeError:
                continue
            calls = data.get("tool_calls") if isinstance(data, dict) else None
            for call in calls if isinstance(calls, list) else [data]:
                if isinstance(call, dict):
                    fn = call["function"] if isinstance(call.get("function"), dict) else call
                    take(fn.get("name"), fn.get("arguments"))
            if found:
                break
    return found


def reply_texts(exchanges: list[dict[str, Any]]) -> list[str]:
    """Everything the model sent back in these calls, newest first: `respond` answers, then the reply text
    (with any tool-call arguments). Used to recover output OpenMinion did not pass on."""
    texts: list[str] = []
    for ex in reversed(exchanges):
        if int(ex.get("status") or 0) != 200:
            continue
        payload = ex.get("response")
        texts += [a["answer"] for a in reversed(_respond_calls(payload)) if isinstance(a.get("answer"), str)]
        texts.append(response_text(payload))
    return [t for t in texts if t]


def _task_update_note(args: dict[str, Any]) -> str | None:
    """A reason OpenMinion 0.1.26 refuses a reply: a task_update that starts or replaces a task without
    the `objective` its schema says start/replace requires."""
    tu = args.get("task_update")
    if isinstance(tu, dict) and tu.get("operation") in ("start", "replace") and not str(tu.get("objective") or "").strip():
        return f"the model's task_update ({tu.get('operation')}) had no objective"
    return None


def _offers_respond(body: dict[str, Any]) -> bool:
    return any(((t or {}).get("function") or {}).get("name") == "respond" for t in body.get("tools") or [])


# Where a skill block ends inside its message: the next `[SECTION]` header, or the retry instruction OpenMinion
# appends to the system message after an invalid reply (modules/brain/retry.py), which has no header.
_BLOCK_END = re.compile(r"\n\[[A-Z][A-Z \-]+\]\s*\n|\n+(?=Your previous unified entry response was invalid)")
_FIT_MARK = "\n...[truncated]"  # OpenMinion's section fitter ends a cut section with this (context/pack/budgeting.py)


def _snippet_blocks(text: str) -> list[str]:
    """Every `[SKILL SNIPPET]` block in a prompt (one per selected skill), each up to the next `[SECTION]`, the
    section fitter's cut mark, or OpenMinion's retry instruction, whichever comes first."""
    blocks = []
    for m in re.finditer(re.escape(SNIPPET_HEADER), text):
        rest = text[m.end():]
        nxt = _BLOCK_END.search(rest)
        block = rest[: nxt.start()] if nxt else rest
        cut = block.find(_FIT_MARK)
        blocks.append(block[: cut + len(_FIT_MARK)] if cut >= 0 else block)
    return blocks


def is_skill_block(block: str, skill_id: str) -> bool:
    """Is this snippet block the given skill's? OpenMinion writes a `Skill ID: <id>` line; otherwise match the
    id as a whole word, so skill `notes` is not mistaken for its neighbour `release-notes`."""
    sid = re.escape(skill_id)
    if re.search(r"^\s*Skill ID:\s*\S", block, re.M | re.I):
        return bool(re.search(rf"^\s*Skill ID:\s*{sid}\s*$", block, re.M | re.I))
    return bool(re.search(rf"(?<![\w-]){sid}(?![\w-])", block, re.I))


def _snippet_block(text: str, skill_id: str) -> str | None:
    return next((b for b in _snippet_blocks(text) if is_skill_block(b, skill_id)), None)


def skill_block(body: dict[str, Any], skill_id: str) -> str | None:
    """The skill's block as the model received it. Searched message by message, so the block ends where its
    message ends: the user's request and the conversation after it are not part of the skill."""
    return next((b for msg in request_messages(body) if (b := _snippet_block(msg, skill_id)) is not None), None)


def picker_sees(skill: SkillDoc, view: str) -> dict[str, bool | None]:
    """Does what the picker is shown include the author's description and when-to-use triggers?"""
    hay = normalize(view)
    declared = [t for t in (skill.front_matter.get("when_to_use") or []) if isinstance(t, str)] if isinstance(
        skill.front_matter.get("when_to_use"), list) else ([skill.front_matter["when_to_use"]] if isinstance(
        skill.front_matter.get("when_to_use"), str) else [])
    return {
        "description": (normalize(skill.description)[:60] in hay) if skill.front_matter.get("description") and view else None,
        "when_to_use": any(normalize(t)[:40] in hay for t in declared) if declared and view else None,
    }


_FILLER = {"a", "an", "and", "any", "are", "as", "at", "be", "by", "contain", "contains", "each", "every", "for",
           "from", "has", "have", "in", "include", "includes", "is", "it", "its", "of", "on", "or", "that", "the",
           "this", "to", "with"}


def _words(text: str) -> set[str]:
    words: set[str] = set()
    for w in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower()):
        if w in _FILLER:
            continue
        if len(w) > 5 and w.endswith(("ing", "ed")):
            w = w[:-3] if w.endswith("ing") else w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        words.add(w)
    return words


def said_in_other_words(unit: str, text: str) -> bool:
    """Every content word of `unit` (lightly stemmed) appears somewhere in `text`. Deliberately generous:
    used so Rehearsal never claims a rule missed the model when the skill said it elsewhere, e.g. a Skill
    Card's "Hard rules" line repeating a check in different words."""
    need = _words(unit)
    return bool(need) and need <= _words(text)


def coverage(units: list[tuple[str, str]], text: str) -> tuple[list[str], list[str], list[str]]:
    """Which recipe units (steps, checks) appear in a piece of prompt text: whole, partly, or not at all."""
    hay = normalize(text)
    delivered: list[str] = []
    partial: list[str] = []
    missing: list[str] = []
    for kind, unit in units:
        label = f"{kind}: {unit}"
        u = normalize(unit).rstrip(".")
        if u and u in hay:
            delivered.append(label)
        elif u and u[:40] in hay:
            partial.append(label)
        else:
            missing.append(label)
    return delivered, partial, missing


@dataclass
class Observation:
    calls: int = 0
    failed_calls: int = 0
    selector_ran: bool = False
    catalog_ids: list[str] = field(default_factory=list)
    picked_ids: list[str] | None = None
    snippet_seen: bool = False
    snippet_truncated: bool = False
    snippet_tokens: int = 0
    delivered: list[str] = field(default_factory=list)
    partial: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tokens_estimated: bool = False
    largest_request_tokens: int = 0
    picker_view: str = ""
    model_answer: str | None = None   # the `answer` of the model's last `respond` call, when there is one
    snippet_text: str = ""            # the skill block exactly as the model received it
    in_other_words: list[str] = field(default_factory=list)  # parts not found verbatim whose words did arrive
    model_note: str | None = None     # something in that reply OpenMinion is known to refuse

    def picked(self, skill_id: str) -> bool:
        return bool(self.picked_ids) and skill_id.lower() in {p.lower() for p in self.picked_ids or []}

    @property
    def delivery_ratio(self) -> float | None:
        total = len(self.delivered) + len(self.partial) + len(self.missing)
        return None if total == 0 or not self.snippet_seen else len(self.delivered) / total

    def to_dict(self) -> dict[str, Any]:
        d = self.__dict__.copy()
        d["delivery_ratio"] = self.delivery_ratio
        return d


def observe(exchanges: list[dict[str, Any]], skill: SkillDoc, skill_id: str) -> Observation:
    obs = Observation()
    units = skill.recipe_units()
    best_snippet: str | None = None
    for ex in exchanges:
        body = ex.get("request") or {}
        payload = ex.get("response") or {}
        status = int(ex.get("status") or 0)
        obs.calls += 1
        if status != 200:
            obs.failed_calls += 1
        text = request_text(body)
        req_tokens = approx_tokens(json.dumps(body))
        obs.largest_request_tokens = max(obs.largest_request_tokens, req_tokens)
        usage = payload.get("usage") if isinstance(payload, dict) else None
        if isinstance(usage, dict) and usage.get("prompt_tokens") is not None:
            obs.prompt_tokens += int(usage.get("prompt_tokens") or 0)
            obs.completion_tokens += int(usage.get("completion_tokens") or 0)
        else:
            obs.tokens_estimated = True
            obs.prompt_tokens += req_tokens
            obs.completion_tokens += approx_tokens(response_text(payload))

        if SELECTOR_MARKER in text:
            obs.selector_ran = True
            obs.catalog_ids = list(dict.fromkeys(re.findall(r"\bid=([^\s|]+)", text)))
            entry = re.search(r"- id=" + re.escape(skill_id) + r"\b.*?(?=\n\s*- id=|\n\s*Maximum skills|\n\s*User message:|\Z)",
                              text, re.DOTALL)
            if entry:
                obs.picker_view = " ".join(entry.group(0).split())[2:]
            pick = _parse_pick(response_text(payload)) if status == 200 else None
            if pick is not None:
                obs.picked_ids = pick
            continue

        if status == 200 and _offers_respond(body):  # an answer turn: the last one decides what the model said
            calls = _respond_calls(payload)
            answer = calls[-1].get("answer") if calls else None
            obs.model_answer = answer if isinstance(answer, str) else None
            obs.model_note = _task_update_note(calls[-1]) if calls else None

        block = skill_block(body, skill_id)
        if block is not None:
            obs.snippet_seen = True
            if best_snippet is None or len(block) > len(best_snippet):
                best_snippet = block

    if best_snippet is not None:
        obs.snippet_truncated = TRUNCATION_MARK in best_snippet
        obs.snippet_tokens = approx_tokens(best_snippet)
        obs.delivered, obs.partial, obs.missing = coverage(units, best_snippet)
        obs.snippet_text = best_snippet.strip()
        obs.in_other_words = [u for u in obs.partial + obs.missing if said_in_other_words(u.split(": ", 1)[1], best_snippet)]
    return obs

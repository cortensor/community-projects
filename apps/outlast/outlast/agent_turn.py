"""Run one OpenMinion Agent turn inside a step, record it, and let its failure be sorted.

The turn itself is at-least-once: it can repeat only if the process dies after the model
answered and before the step committed.
"""

from __future__ import annotations

import fcntl
import inspect
import json
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from outlast.errors import OutputInvalid, classify

# OpenMinion 0.1.27 runs storage migrations (a snapshot, then Alembic) whenever a runtime is
# built, with no lock. Two builds at once fail, can leave the OpenMinion home unusable and can
# kill the process (docs/upstream/U8-concurrent-agent-start.md). An agent builds its runtime
# at its first run, so Outlast builds it instead, through OpenMinion's public APIRuntime, one
# at a time (this lock inside a process, a file lock beside OpenMinion's data between
# processes), and hands it to the agent factory. The turn, the slow part, is not held back.
STARTING = threading.Lock()

build_runtime: Callable[[], Any] | None = None  # None: OpenMinion's own. Tests put a recorder here.


@dataclass
class TurnResult:
    output: Any
    text: str
    session_id: str | None
    run_id: str | None
    thread_id: str | None
    seconds: float
    used_fallback: bool


# ---- reading a reply ---------------------------------------------------------------------
#
# OpenMinion asks the model to answer by calling its `respond` tool with the arguments
# {"answer": ..., "freshness": ...}. A model that writes those arguments as its visible
# reply instead gets them handed back as the reply text, and an agent with an `output_type`
# then refuses the reply for its shape. oss-20b on Cortensor's Portal did this in most
# turns (2026-12-18). The functions below find the answer inside.

_DECODER = json.JSONDecoder()
_ENVELOPE = frozenset({"answer", "freshness"})
_SPEAKER = re.compile(r"[\w.-]{1,60}:\s*(?=\{)")  # the agent's id OpenMinion puts before a plain reply


def _between(text: str) -> str:
    """`text`, which starts outside a JSON string, with every backslash escape that stands
    outside a string made blank. Valid JSON has none there, so nothing valid changes."""
    out, inside, index = [], False, 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            out.append(text[index:index + 2] if inside else "  ")
            index += 2
            continue
        if char == '"':
            inside = not inside
        out.append(char)
        index += 1
    return "".join(out)


def _decode(text: str, index: int) -> tuple[Any, int] | None:
    """The JSON value that starts at `index` and where it ends, or None. A second try
    forgives escapes written between the parts of the value (`{\\n"title": ...}`)."""
    tries = [(text, index)]
    if "\\" in text[index:]:
        tries.append((_between(text[index:]), 0))
    for source, at in tries:
        try:
            value, end = _DECODER.raw_decode(source, at)
        except ValueError:
            continue
        return value, index + end - at
    return None


def json_values(text: str) -> Iterator[Any]:
    """Every JSON object and array in `text`, in order. One that lies inside another is
    given only when the outer one could not be read."""
    index = 0
    while index < len(text):
        found = _decode(text, index) if text[index] in "{[" else None
        if found is None:
            index += 1
        else:
            yield found[0]
            index = found[1]


def _is_envelope(value: Any) -> bool:
    return isinstance(value, dict) and "answer" in value and set(value) <= _ENVELOPE


def _inside(value: Any) -> list[Any]:
    """The JSON an answer envelope holds: empty when `value` is no envelope, or its answer
    holds no JSON."""
    if not _is_envelope(value):
        return []
    answer = value["answer"]
    if isinstance(answer, (dict, list)):
        return [answer]
    return list(json_candidates(answer)) if isinstance(answer, str) else []


def json_candidates(text: str) -> Iterator[Any]:
    """Every JSON object and array a reply offers as data, in order: as `json_values`, with
    OpenMinion's answer envelope opened. An object that is exactly {"answer"} or
    {"answer", "freshness"} gives the JSON in its answer in its place; when its answer
    holds no JSON, the object itself is given."""
    for value in json_values(text):
        yield from _inside(value) or [value]


def extract_json(text: str) -> Any:
    """The first JSON object or array a reply offers as data (`json_candidates`).

    Model replies often wrap JSON in a sentence, a code fence, a speaker prefix or
    OpenMinion's answer envelope.
    """
    for value in json_candidates(text):
        return value
    raise ValueError("no JSON object or array in the reply")


def answer_of(text: str) -> str:
    """The model's answer, when the whole reply is OpenMinion's answer envelope (with or
    without the speaker's name before it): a text answer as it is, any other as JSON. Every
    other reply comes back unchanged."""
    body = text.strip()
    speaker = _SPEAKER.match(body)
    if speaker:
        body = body[speaker.end():]
    found = _decode(body, 0) if body.startswith("{") else None
    if found is None or found[1] != len(body) or not _is_envelope(found[0]):
        return text
    answer = found[0]["answer"]
    if isinstance(answer, str):
        return answer
    return json.dumps(answer, ensure_ascii=False) if isinstance(answer, (dict, list)) else text


def refused_reply(exc: BaseException) -> str | None:
    """The reply an OpenMinion agent refused because it does not fit the agent's
    `output_type`: AgentOutputValidationError carries it as `raw_text`. None for any other
    error."""
    raw = getattr(exc, "raw_text", None)
    return raw if isinstance(raw, str) and classify(exc) == "validation" else None


def data_folder() -> Path:
    """Where OpenMinion keeps its data for this process: OPENMINION_DATA_ROOT when that is
    set, else `.openminion` under OPENMINION_HOME, else `.openminion` under the current
    folder. Never the user's home folder: OpenMinion does not look there either."""
    home = Path(os.environ.get("OPENMINION_HOME") or Path.cwd()).expanduser()
    folder = Path(os.environ.get("OPENMINION_DATA_ROOT", "").strip() or ".openminion").expanduser()
    return (folder if folder.is_absolute() else home / folder).resolve()


@contextmanager
def starting() -> Iterator[None]:
    """Hold the right to build an OpenMinion runtime: one thread of one process at a time
    for one OpenMinion data folder."""
    with STARTING:
        folder = data_folder()
        handle = open(folder / "outlast-start.lock", "a+") if folder.is_dir() else None  # noqa: SIM115
        try:
            if handle is not None:
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield
        finally:
            if handle is not None:
                handle.close()  # closing gives the file lock back


def _openminion_runtime() -> Any:
    from openminion import APIRuntime  # what an Agent builds for itself at its first run

    return APIRuntime.from_config_path(None, logging_mode="interactive")


def _takes_runtime(factory: Callable[..., Any]) -> bool:
    try:
        return "runtime" in inspect.signature(factory).parameters
    except (TypeError, ValueError):
        return False


def _run(factory: Callable[..., Any], message: str, options: dict[str, Any]) -> Any:
    """One turn of the agent `factory` makes.

    A factory with a parameter named `runtime` is given a runtime built here, alone, and
    the turn then runs beside other turns. A factory without one makes an agent that
    builds its own runtime at its first run, so that whole run is kept alone instead.
    """
    if not _takes_runtime(factory):
        with starting(), factory() as agent:
            return agent.run(message, **options)
    with starting():
        runtime = (build_runtime or _openminion_runtime)()
    try:
        with factory(runtime=runtime) as agent:
            return agent.run(message, **options)
    finally:
        runtime.close()


def run_turn(
    ctx: Any,
    agent_factory: Callable[..., Any],
    message: str,
    *,
    fallback_factory: Callable[..., Any] | None = None,
    parse_fallback: Callable[[str], Any] | None = None,
    timeout_seconds: float | None = None,
    session_id: str | None = None,
) -> TurnResult:
    """Run the agent `agent_factory` makes, as a context manager, and call its `run(message)`.

    Give the factory a parameter named `runtime` and pass it on, `lambda runtime:
    Agent(..., runtime=runtime)`: Outlast then builds the OpenMinion runtime itself, one at
    a time, and turns of different jobs overlap. A factory that takes nothing still works;
    its whole turn runs alone.

    A reply the agent refuses because it does not fit its `output_type` is handed to
    `parse_fallback` at once, when one is given: what it returns is the turn's output, with
    no further request. When it cannot read the reply either, the refusal stands as a
    validation failure.

    From the third output-validation failure of this step, when `fallback_factory` is
    given, that agent runs instead and `parse_fallback(reply_text)` (default:
    `extract_json`) produces the output. A reply the parser refuses is one more
    validation failure.
    """
    use_fallback = fallback_factory is not None and ctx.validation_failures >= 2
    factory = fallback_factory if use_fallback else agent_factory
    options: dict[str, Any] = {}
    if timeout_seconds is not None:
        options["timeout_seconds"] = timeout_seconds
    if session_id is not None:
        options["session_id"] = session_id
    began = time.monotonic()
    result, read_leniently = None, use_fallback
    try:
        try:
            result = _run(factory, message, options)
            output, text = result.output, result.text
            if use_fallback:
                try:
                    output = (parse_fallback or extract_json)(text)
                except Exception as exc:
                    raise OutputInvalid(f"fallback reply could not be read: {exc}") from exc
        except Exception as refusal:
            raw = refused_reply(refusal) if parse_fallback is not None else None
            if raw is None:
                raise
            try:
                output = parse_fallback(raw)
            except Exception:
                raise refusal from None  # the reader cannot read it either: the refusal stands
            text, read_leniently = raw, True
    except Exception as exc:
        ctx.event(
            "agent_turn", ok=False, error_type=type(exc).__name__[:120],
            seconds=round(time.monotonic() - began, 3), used_fallback=use_fallback,
        )
        raise
    seconds = round(time.monotonic() - began, 3)
    ids = {
        "session_id": _short(getattr(result, "session_id", None)),
        "run_id": _short(getattr(result, "run_id", None)),
        "thread_id": _short(getattr(result, "thread_id", None)),
    }
    ctx._store.step_set_ids(ctx.job_key, ctx._seq, **ids)
    ctx.event("agent_turn", ok=True, seconds=seconds, used_fallback=read_leniently, **ids)
    return TurnResult(
        output=output, text=text, seconds=seconds, used_fallback=read_leniently, **ids
    )


def _short(value: Any) -> str | None:
    return None if value is None else str(value)[:120]

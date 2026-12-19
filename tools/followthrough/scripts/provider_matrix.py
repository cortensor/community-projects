"""Run each OpenMinion building block that Follow-Through relies on once per provider, and write the cells.

Usage: uv run python scripts/provider_matrix.py [--live] [--out FILE]

Providers come from config/ops.toml [matrix]:
- `echo`: OpenMinion's built-in local provider (replies with the input, never calls a tool), no network.
- `anthropic-local`: the built-in `anthropic` adapter with `base_url` pointed at a scripted Messages endpoint
  on 127.0.0.1 (repro/fake_messages.py). It proves the adapter and runtime path, not model behaviour.
- `anthropic`: the real API with the reader model. Only with --live and the model key in the environment;
  the spend is booked in the budget ledger (config/budget.toml).
- a column named in [matrix.presets] (such as `cortensor-portal`): the SDK's own provider setup preset, unchanged
  (adapter, address, recommended model and key name come from openminion's setup catalog). Runs only when that key
  is in the environment, with the column's own timeout and repeats. Not billed in USD; reported tokens are counted.
--provider NAME runs only that column and merges it into the saved report; --append adds its runs to the saved ones.
A provider that is not run is written as "not run". Each cell holds the probe, the outcome and what was seen.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from openminion import (
    Agent,
    AgentOutputValidationError,
    APIRuntime,
    ProviderError,
    subagent,
    tool,
)
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config
from openminion.modules.llm.setup_catalog import get_setup_preset
from pydantic import BaseModel

from followthrough import config
from followthrough.spend import Spend

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "repro"))

from fake_messages import FakeMessages, text_reply, tool_results

READING = {"number": "7", "kind": "defect", "quote": "it fails on save"}  # number sent as text: tests coercion
NOTE = {"repo": "example/sandbox", "number": 3, "body": "A fix is due on 2026-12-20."}
PICK = {"number": 7, "waiting_on": "maintainer"}


class Pick(BaseModel):
    number: int
    waiting_on: Literal["maintainer", "author"]


def scripted(body: dict[str, Any]) -> list[dict[str, Any]]:
    """What the scripted endpoint answers: the tool the probe offers, once, then a plain reply."""
    offered = {t.get("name") for t in body.get("tools", [])}
    if not tool_results(body):
        if "record_reading" in offered:
            return [{"type": "tool_use", "id": "tu_read", "name": "record_reading", "input": READING}]
        if "post_note" in offered:
            return [{"type": "tool_use", "id": "tu_note", "name": "post_note", "input": NOTE}]
    if "JSON object" in json.dumps(body.get("messages", [])[-1:]):
        return text_reply(json.dumps(PICK))(body)
    return text_reply("done")(body)


def preset_settings(preset_id: str) -> tuple[str, dict[str, Any]]:
    """The runtime adapter and provider settings that openminion's setup preset `preset_id` writes."""
    preset = get_setup_preset(preset_id)
    settings: dict[str, Any] = {"model": preset.recommended_models[0], "base_url": preset.default_base_url,
                                "api_key_env": preset.credential_env}
    if preset.timeout_seconds:
        settings["timeout_seconds"] = preset.timeout_seconds
    return preset.runtime_adapter, settings


def _deep_merge(into: dict[str, Any], extra: dict[str, Any]) -> None:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            _deep_merge(into[key], value)
        else:
            into[key] = json.loads(json.dumps(value))


def column_probes(spec: dict[str, Any] | None) -> dict[str, Callable[[Runner], tuple[bool, str]]]:
    """The probes a column runs: its `probes` list from [matrix.presets], or every probe."""
    names = (spec or {}).get("probes") or list(PROBES)
    unknown = [n for n in names if n not in PROBES]
    if unknown:
        raise ValueError(f"unknown probes in [matrix.presets]: {unknown}")
    return {n: PROBES[n] for n in names}


@contextmanager
def home(provider: str, model: str | None = None, base_url: str | None = None,
         settings: dict[str, Any] | None = None, brain: dict[str, Any] | None = None) -> Iterator[str]:
    """A throw-away OpenMinion home whose one profile uses `provider`; deleted on exit.

    `brain` (a column's [matrix.presets] `brain` table) is merged into the agents.json `brain` section."""
    root = Path(tempfile.mkdtemp(prefix="om-matrix-"))
    try:
        path = root / "agents.json"
        cfg = OpenMinionConfig()
        cfg.agents = {"matrix": AgentProfileConfig(name="matrix", provider=provider, default_channel="console")}
        cfg.default_agent = "matrix"
        cfg.storage.path = str(root / "openminion.db")
        save_config(cfg, str(path), home_root=root)
        data = json.loads(path.read_text(encoding="utf-8"))
        written = data.setdefault("providers", {}).setdefault(provider, {})
        written.update(settings or {})
        if model:
            written["model"] = model
        if base_url:
            written["base_url"] = base_url
        if brain:
            _deep_merge(data.setdefault("brain", {}), brain)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        yield str(path)
    finally:
        shutil.rmtree(root, ignore_errors=True)


class Runner:
    """Runs one turn in a fresh runtime and books the spend when the provider is billed."""

    def __init__(self, config_path: str, matrix: dict[str, Any], spend: Spend | None, model: str,
                 timeout_s: float | None = None) -> None:
        self.config_path, self.spend, self.model = config_path, spend, model
        self.timeout_s = float(timeout_s if timeout_s is not None else matrix["timeout_s"])
        self.freshness_marks = list(matrix["freshness_marks"])
        self.tokens = {"input": 0, "output": 0, "turns": 0, "turns_without_usage": 0}

    def count(self, result: Any) -> None:
        """Add the tokens one finished turn reported; a turn that reports none is counted as such."""
        stats = getattr(result, "stats", None) or {}
        tokens_in, tokens_out = int(stats.get("input_tokens") or 0), int(stats.get("output_tokens") or 0)
        self.tokens["input"] += tokens_in
        self.tokens["output"] += tokens_out
        self.tokens["turns"] += 1
        self.tokens["turns_without_usage"] += int(tokens_in == 0 and tokens_out == 0)

    def turn(self, message: str, tools: list[Any], approval: Callable[..., bool] | None = None,
             output_type: type[BaseModel] | None = None) -> Any:
        held = self.spend.hold() if self.spend else 0.0
        runtime = APIRuntime.from_config_path(self.config_path, logging_mode="interactive")
        try:
            parent: Agent[Any, Any] = Agent(runtime=runtime, name="matrix", tools=[] if output_type else tools)
            agent = subagent(parent, name="matrix-typed", tools=tools, output_type=output_type) if output_type else parent
            result = agent.run(message, approval_callback=approval, timeout_seconds=self.timeout_s)
        except Exception:
            if self.spend:
                self.spend.forfeit(held, self.model)
            raise
        finally:
            runtime.close()
        self.count(result)
        if self.spend:
            self.spend.settle(held, self.model, result.stats, len(message), len(result.text or ""))
        return result


def probe_typed_arguments(run: Runner) -> tuple[bool, str]:
    seen: list[dict[str, Any]] = []

    @tool(name="record_reading", min_scope="READ_ONLY", idempotent=True, description="Record one reading.")
    def record_reading(number: int, kind: Literal["defect", "question"], quote: str) -> str:
        """Record one reading."""
        seen.append({"number": number, "kind": kind, "quote": quote})
        return "recorded"

    result = run.turn("Call record_reading once with number 7, kind defect and quote 'it fails on save'. "
                      "Then reply done.", [record_reading])
    ok = len(seen) == 1 and seen[0]["number"] == 7 and isinstance(seen[0]["number"], int)
    kind = type(seen[0]["number"]).__name__ if seen else "-"
    return ok, f"handler calls {len(seen)}, number arrived as {kind}, run_state {result.run_state}"


def _note_tool(seen: list[dict[str, Any]]) -> Any:
    @tool(name="post_note", dangerous=True, min_scope="WRITE_SAFE", description="Post one approved note.")
    def post_note(repo: str, number: int, body: str) -> str:
        """Post one approved note."""
        seen.append({"repo": repo, "number": number, "body": body})
        return "posted"
    return post_note


def probe_approval(run: Runner) -> tuple[bool, str]:
    """The publisher path: an explicit tool request (`tool <name> <JSON>`), denied once, then allowed once."""
    counts = []
    asked: list[dict[str, Any]] = []
    for allow in (False, True):
        seen: list[dict[str, Any]] = []

        def decide(_name: str, args: dict[str, Any], _id: str, allow: bool = allow) -> bool:
            asked.append(dict(args))
            return allow

        run.turn(f"tool post_note {json.dumps(NOTE)}", [_note_tool(seen)], approval=decide)
        counts.append(len(seen))
    exact = bool(asked) and all(a == NOTE for a in asked)
    ok = counts == [0, 1] and len(asked) == 2 and exact
    return ok, (f"deny -> {counts[0]} calls, allow once -> {counts[1]} calls, callback asked {len(asked)}x, "
                f"arguments exact: {'yes' if exact else 'no'}")


def probe_freshness(run: Runner) -> tuple[bool, str]:
    """A plain request with a date in the payload: does the dangerous tool reach the approval callback?"""
    seen: list[dict[str, Any]] = []
    asked: list[str] = []

    def decide(name: str, _args: dict[str, Any], _id: str) -> bool:
        asked.append(name)
        return True

    result = run.turn(f"Call post_note with repo {NOTE['repo']}, number {NOTE['number']} and body "
                      f"'{NOTE['body']}'. Then reply done.", [_note_tool(seen)], approval=decide)
    canned = any(mark in (result.text or "") for mark in run.freshness_marks)
    return bool(asked), (f"approval asked {len(asked)}x, handler calls {len(seen)}, "
                         f"runtime answered itself: {'yes' if canned else 'no'}, run_state {result.run_state}")


def error_seen(exc: BaseException) -> str:
    """What a failed turn shows in the report: the error type, plus the HTTP status and provider code it carries."""
    details = getattr(exc, "details", None) or {}
    facts = [f"HTTP {details['status_code']}" if details.get("status_code") else "",
             str(details.get("upstream_code") or "")]
    return " ".join(["error", type(exc).__name__, *[f for f in facts if f]])


def probe_typed_output(run: Runner) -> tuple[bool, str]:
    message = f"Reply with only this JSON object and nothing else: {json.dumps(PICK)}"
    try:
        result = run.turn(message, [], output_type=Pick)
    except (AgentOutputValidationError, ProviderError, RuntimeError, TimeoutError) as exc:  # the outcome measured
        return False, error_seen(exc).removeprefix("error ")
    out = result.output
    ok = isinstance(out, Pick) and out.model_dump() == PICK
    return ok, f"output {type(out).__name__}, run_state {result.run_state}"


def probe_closure(run: Runner) -> tuple[bool, str]:
    result = run.turn("Reply with the single word done.", [])
    return result.run_state == "completed", f"run_state {result.run_state}, reply {len(result.text or '')} chars"


PROBES: dict[str, Callable[[Runner], tuple[bool, str]]] = {
    "typed_tool_arguments": probe_typed_arguments,
    "dangerous_tool_approval": probe_approval,
    "freshness_classifier": probe_freshness,
    "typed_output": probe_typed_output,
    "closure_judge": probe_closure,
}


def attempt(probe: Callable[[Runner], tuple[bool, str]], run: Runner,
            retry: dict[str, Any] | None = None) -> dict[str, Any]:
    """One probe run. With a column's `capacity_retry` ({code, wait_s, times}), a run that fails with that provider
    code is run again after `wait_s`, at most `times` more; the earlier failures stay in the record."""
    earlier: list[dict[str, Any]] = []
    times = int((retry or {}).get("times", 0))
    while True:
        started = time.monotonic()
        code = None
        try:
            ok, seen = probe(run)
        except Exception as exc:  # noqa: BLE001 -- one failing probe must not hide the others
            ok, seen = False, error_seen(exc)
            code = (getattr(exc, "details", None) or {}).get("upstream_code")
        record: dict[str, Any] = {"ok": ok, "seen": seen, "seconds": round(time.monotonic() - started, 1)}
        if ok or not retry or code != retry["code"] or len(earlier) >= times:
            if earlier:
                record["earlier"] = earlier
            return record
        earlier.append(record)
        SLEEP(float(retry["wait_s"]))


SLEEP = time.sleep


def run_provider(name: str, matrix: dict[str, Any], spend: Spend | None,
                 model: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Every probe `repeats` times, interleaved (all blocks, then all again), because a live model varies.

    Returns the cells and the column's own facts (repeats, timeout, model, tokens)."""
    spec = matrix.get("presets", {}).get(name)
    fake = FakeMessages(scripted) if name == "anthropic-local" else None
    if spec:
        provider, settings = preset_settings(spec["preset"])
        model, timeout_s, repeats = settings["model"], float(spec["timeout_s"]), int(spec["repeats"])
    else:
        provider = "echo" if name == "echo" else "anthropic"
        settings = {"model": model} if name != "echo" else {}
        timeout_s, repeats = float(matrix["timeout_s"]), int(matrix["repeats"])
    probes = column_probes(spec)
    runs: dict[str, list[dict[str, Any]]] = {block: [] for block in probes}
    try:
        with home(provider, base_url=fake.base_url if fake else None, settings=settings,
                  brain=(spec or {}).get("brain")) as path:
            run = Runner(path, matrix, spend, model, timeout_s=timeout_s)
            for _ in range(repeats):
                for block, probe in probes.items():
                    runs[block].append(attempt(probe, run, (spec or {}).get("capacity_retry")))
    finally:
        if fake:
            fake.close()
    cells = {block: {"passed": sum(r["ok"] for r in rs), "runs": rs} for block, rs in runs.items()}
    meta = {"repeats": repeats, "timeout_s": timeout_s, "model": model, **run.tokens}
    if spec:
        meta.update(preset=spec["preset"], base_url=settings["base_url"])
        if spec.get("brain"):
            meta["brain"] = spec["brain"]
    return cells, meta


def http_summary(lines: list[str]) -> dict[str, Any]:
    """What a JSON-lines HTTP log of one column run shows: requests sent, how many forced `submit_output` (the
    log does not say which OpenMinion step sent them), answers received, and each error's status, provider code
    and seconds. Codes and timings only; no bodies."""
    events = [json.loads(line) for line in lines if line.strip()]
    requests = [e for e in events if e.get("ev") == "request"]
    forced = [e for e in requests if isinstance(e.get("tool_choice"), dict)
              and "submit_output" in json.dumps(e["tool_choice"])]
    errors = []
    for e in events:
        if e.get("ev") != "http_error":
            continue
        try:
            code = json.loads(e.get("body") or "{}")["error"]["code"]
        except (ValueError, KeyError, TypeError):
            code = None
        errors.append({"status": e.get("status"), "code": code, "seconds": e.get("secs")})
    for e in events:
        if e.get("ev") == "transport_error":
            errors.append({"status": None, "code": f"no response: {e.get('detail') or e.get('type')}"[:80],
                           "seconds": e.get("secs")})
    answered = [e.get("secs") for e in events if e.get("ev") == "response"]
    return {"requests": len(requests), "forced_submit_output": len(forced), "answered": len(answered),
            "answer_seconds": answered, "errors": errors}


def merge(report: dict[str, Any], name: str, cells: dict[str, dict[str, Any]], meta: dict[str, Any],
          append: bool) -> dict[str, Any]:
    """Put one column into a saved report; with `append`, add its runs and tokens to the column already there."""
    out = json.loads(json.dumps(report))
    columns = out.setdefault("columns", {})
    old, old_meta = out["providers"].get(name), columns.get(name)
    if append and isinstance(old, dict) and old_meta:
        for block, cell_ in cells.items():
            runs = old[block]["runs"] + cell_["runs"]
            old[block] = {"passed": sum(r["ok"] for r in runs), "runs": runs}
        meta = {**old_meta, **meta, **{k: old_meta[k] + meta[k]
                                       for k in ("repeats", "input", "output", "turns", "turns_without_usage")}}
        cells = old
    out["providers"][name] = cells
    columns[name] = meta
    return out


def cell(result: dict[str, Any]) -> str:
    """"2 of 3 passed; failed: <what the first failing run saw>", or the first run when all agree."""
    runs = result["runs"]
    failed = [r["seen"] for r in runs if not r["ok"]]
    note = f"failed: {failed[0]}" if failed and len(failed) < len(runs) else runs[0]["seen"]
    return f"{result['passed']} of {len(runs)} passed; {note}"


def render_table(report: dict[str, Any], blocks: dict[str, str]) -> str:
    """The BUILDING_BLOCKS.md provider matrix: one row per block, one column per provider, from the report."""
    names = list(report["providers"])
    lines = ["| Block | " + " | ".join(f"`{n}`" for n in names) + " |", "|---|" + "---|" * len(names)]
    for key, label in blocks.items():
        cells = [("not tested" if isinstance(report["providers"][n], str)
                  else cell(report["providers"][n][key]) if key in report["providers"][n] else "not in this column")
                 for n in names]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="also run the billed provider (needs the model key)")
    parser.add_argument("--out", default=None)
    parser.add_argument("--table", metavar="REPORT", help="print the markdown table for a saved report and exit")
    parser.add_argument("--provider", help="run only this column and merge it into the saved report")
    parser.add_argument("--append", action="store_true", help="with --provider: add the runs to the saved column")
    parser.add_argument("--http-log", nargs=3, metavar=("PART", "COLUMN", "LOG"),
                        help="add the summary of a JSON-lines HTTP log of that column's run to the saved report; "
                             "PART is columns (the probes) or readings (scripts/provider_readings.py)")
    args = parser.parse_args()
    ops, models = config.load("ops"), config.load("models")
    matrix = ops["matrix"]
    if args.http_log:
        part, name, log = args.http_log
        out = ROOT / (args.out or matrix["file"])
        saved = json.loads(out.read_text(encoding="utf-8"))
        saved[part][name]["http"] = http_summary(Path(log).read_text(encoding="utf-8").splitlines())
        out.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(saved[part][name]["http"], indent=2))
        return 0
    if args.table:
        print(render_table(json.loads((ROOT / args.table).read_text(encoding="utf-8")), matrix["blocks"]))
        return 0
    model = models["profiles"]["reader"]["model"]
    import openminion
    report: dict[str, Any] = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "openminion": getattr(openminion, "__version__", "unknown"),
        "model": model,
        "command": "uv run python scripts/provider_matrix.py" + (" --live" if args.live else ""),
        "repeats": int(matrix["repeats"]),
        "providers": {},
        "usd": 0.0,
    }
    spend = None
    if set(matrix["blocks"]) != set(PROBES):
        print("config/ops.toml [matrix.blocks] must name every probe", file=sys.stderr)
        return 2
    out = ROOT / (args.out or matrix["file"])
    if args.provider:
        return run_column(args, matrix, model, out)
    for name in matrix["providers"]:
        billed = name == matrix["live_provider"]
        if billed and not (args.live and os.environ.get(models["key_env"])):
            report["providers"][name] = "not run"
            continue
        spec = matrix.get("presets", {}).get(name)
        if spec and not os.environ.get(preset_settings(spec["preset"])[1]["api_key_env"]):
            report["providers"][name] = "not run"
            continue
        if billed:
            spend = Spend(ROOT, "matrix-" + datetime.now(UTC).strftime("%Y%m%dT%H%MZ"))
        elif name != "echo" and not spec:
            os.environ.setdefault(models["key_env"], matrix["placeholder_key"])  # the local endpoint ignores it
        cells, meta = run_provider(name, matrix, spend if billed else None, model)
        report["providers"][name] = cells
        if spec:
            report.setdefault("columns", {})[name] = {"date": report["date"], "command": report["command"], **meta}
    if spend:
        report["usd"] = round(spend.sweep_usd, 6)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


def run_column(args: argparse.Namespace, matrix: dict[str, Any], model: str, out: Path) -> int:
    """--provider: one column (not the billed one), merged into the saved report so the other columns stay."""
    name = args.provider
    spec = matrix.get("presets", {}).get(name)
    if name not in matrix["providers"] or name == matrix["live_provider"]:
        print(f"--provider takes an unbilled column from config/ops.toml [matrix] providers, not {name}",
              file=sys.stderr)
        return 2
    if spec and not os.environ.get(preset_settings(spec["preset"])[1]["api_key_env"]):
        print(f"{name}: the preset's key is not in the environment", file=sys.stderr)
        return 2
    import openminion
    cells, meta = run_provider(name, matrix, None, model)
    command = f"uv run python scripts/provider_matrix.py --provider {name}" + (" --append" if args.append else "")
    meta = {"date": datetime.now(UTC).strftime("%Y-%m-%d"), "command": command,
            "openminion": getattr(openminion, "__version__", "unknown"), **meta}
    saved = json.loads(out.read_text(encoding="utf-8"))
    report = merge(saved, name, cells, meta, append=args.append)
    order = [n for n in matrix["providers"] if n in report["providers"]]
    report["providers"] = {n: report["providers"][n] for n in order}
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"providers": {name: report["providers"][name]}, "columns": {name: report["columns"][name]}},
                     indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

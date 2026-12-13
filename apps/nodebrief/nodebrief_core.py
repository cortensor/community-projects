"""NodeBrief core: schemas, metric math, tools, agent and demo in one module."""

from __future__ import annotations

# --- schemas ---
"""Typed shapes the agent must return, and the internal stats record."""


from typing import Literal

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    """One number the brief is allowed to claim, tied to a computed metric."""

    metric: str = Field(description="Metric id exactly as returned by the stats tool.")
    value: float = Field(description="Value of that metric, unchanged from the tool output.")
    window: str = Field(description="Window id the value came from.")


class Brief(BaseModel):
    """The operator brief the agent returns for one metrics export."""

    headline: str = Field(description="One sentence summary of the window.")
    verdict: Literal["healthy", "degraded", "incident"] = Field(
        description="Overall verdict for the current window."
    )
    evidence: list[Evidence] = Field(
        description="Every number cited in the brief, each copied from the stats tool."
    )
    findings: list[str] = Field(description="Short observations, one per line, no new numbers.")
    actions: list[str] = Field(description="Concrete next steps for the node operator.")


# --- metrics ---
"""Deterministic metric math.

Every number the agent is allowed to put in a brief is computed here. The model
never does arithmetic; it reads these results and cites them.
"""


import json
from pathlib import Path
from typing import Any


def load_export(path: str | Path) -> dict[str, Any]:
    """Load a metrics export and validate the minimum shape."""

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if "windows" not in data or not isinstance(data["windows"], list):
        raise ValueError("export must contain a 'windows' list")
    for window in data["windows"]:
        for field in ("id", "samples"):
            if field not in window:
                raise ValueError(f"window missing '{field}'")
    return data


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return float(ordered[index])


def compute_window_stats(path: str | Path, window_id: str) -> dict[str, Any]:
    """Compute the metric set for one window. Pure and reproducible."""

    export = load_export(path)
    window = next((w for w in export["windows"] if w["id"] == window_id), None)
    if window is None:
        raise ValueError(f"unknown window '{window_id}'")

    samples = window["samples"]
    latencies = [float(s["latency_ms"]) for s in samples]
    errors = [s for s in samples if s.get("status") != "ok"]
    error_counts: dict[str, int] = {}
    for sample in errors:
        code = str(sample.get("error_code") or "unknown")
        error_counts[code] = error_counts.get(code, 0) + 1

    total = len(samples)
    return {
        "window": window_id,
        "requests": total,
        "errors": len(errors),
        "error_rate_pct": round(100.0 * len(errors) / total, 2) if total else 0.0,
        "latency_p50_ms": round(_percentile(latencies, 0.50), 1),
        "latency_p95_ms": round(_percentile(latencies, 0.95), 1),
        "latency_p99_ms": round(_percentile(latencies, 0.99), 1),
        "top_error_code": max(error_counts, key=error_counts.get) if error_counts else "none",
        "top_error_count": max(error_counts.values()) if error_counts else 0,
        "models": sorted({str(s.get("model", "unknown")) for s in samples}),
    }


def compute_compare_windows(path: str | Path, current: str, baseline: str) -> dict[str, Any]:
    """Delta between two windows on the metrics that decide a verdict."""

    now = compute_window_stats(path, current)
    before = compute_window_stats(path, baseline)
    return {
        "current": current,
        "baseline": baseline,
        "error_rate_delta_pct": round(now["error_rate_pct"] - before["error_rate_pct"], 2),
        "p95_delta_ms": round(now["latency_p95_ms"] - before["latency_p95_ms"], 1),
        "requests_delta": now["requests"] - before["requests"],
    }


def list_windows(path: str | Path) -> list[dict[str, Any]]:
    """Windows available in the export, oldest first."""

    export = load_export(path)
    return [
        {"window": w["id"], "samples": len(w["samples"]), "started_at": w.get("started_at", "")}
        for w in export["windows"]
    ]


def numeric_facts(stats: dict[str, Any]) -> set[str]:
    """Every number a brief is allowed to cite from one stats record."""

    facts: set[str] = set()
    for key, value in stats.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            facts.add(f"{key}={_norm(value)}")
    return facts


def _norm(value: float) -> str:
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


# --- reconcile ---
"""Reject briefs that cite numbers the deterministic tools never produced."""


import re
from typing import Any

from nodebrief_core import Brief

# A bare number, not the digits inside an identifier such as p95 or w-2026-12-12.
NUMBER = re.compile(r"(?<![A-Za-z0-9_.-])\d+(?:\.\d+)?")


def _allowed(values: list[float]) -> set[str]:
    allowed: set[str] = set()
    for value in values:
        allowed.add(f"{value:.2f}".rstrip("0").rstrip("."))
        allowed.add(f"{value:.1f}")
        allowed.add(f"{value:.0f}")
        allowed.add(str(int(value)) if float(value).is_integer() else "")
    return {item for item in allowed if item}


def check(brief: Brief, facts: dict[str, Any]) -> dict[str, Any]:
    """Return unsupported evidence rows and stray numbers in the prose."""

    allowed = _allowed([float(v) for v in facts.values()])
    bad_evidence = []
    for row in brief.evidence:
        key = f"{row.window}.{row.metric}"
        expected = facts.get(key)
        if expected is None or f"{float(expected):.2f}".rstrip("0").rstrip(".") != f"{row.value:.2f}".rstrip("0").rstrip("."):
            bad_evidence.append({"metric": row.metric, "window": row.window, "claimed": row.value, "computed": expected})

    prose = " ".join([brief.headline, *brief.findings, *brief.actions])
    stray = [token for token in NUMBER.findall(prose) if token.rstrip("0").rstrip(".") not in allowed and token not in allowed]
    return {"unsupported_evidence": bad_evidence, "stray_numbers": sorted(set(stray)), "ok": not bad_evidence and not stray}


# --- tools ---
"""Tools the agent may call. Reads are READ_ONLY, the file write needs approval."""


import json
from pathlib import Path
from typing import Any

from openminion import tool


_EXPORT = {"path": ""}


def bind_export(path: str) -> None:
    """Point the tools at one metrics export for this run."""

    _EXPORT["path"] = str(Path(path).resolve())


def _export_path() -> str:
    if not _EXPORT["path"]:
        raise RuntimeError("bind_export() must be called before the agent runs")
    return _EXPORT["path"]


@tool(min_scope="READ_ONLY", idempotent=True)
def list_metric_windows() -> str:
    """List the metric windows in the bound export, oldest first."""

    return json.dumps(list_windows(_export_path()), indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def window_stats(window_id: str) -> str:
    """Compute requests, errors, error rate, p50/p95/p99 latency and top error code for one window."""

    return json.dumps(compute_window_stats(_export_path(), window_id), indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def compare_windows(current: str, baseline: str) -> str:
    """Compare error rate, p95 latency and request count between two windows."""

    return json.dumps(compute_compare_windows(_export_path(), current, baseline), indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def node_report() -> str:
    """One call that returns both windows, their stats and the comparison between them."""

    windows = list_windows(_export_path())
    if len(windows) < 2:
        raise ValueError("need at least two windows to compare")
    current = windows[-1]["window"]
    baseline = windows[-2]["window"]
    return json.dumps(
        {
            "observed_at": load_export(_export_path()).get("exported_at", ""),
            "date": current,
            "windows": windows,
            "current": compute_window_stats(_export_path(), current),
            "baseline": compute_window_stats(_export_path(), baseline),
            "comparison": compute_compare_windows(_export_path(), current, baseline),
        },
        indent=2,
    )


@tool()
def write_brief(filename: str, body: str) -> str:
    """Save the finished brief as markdown in the output directory. This writes a file."""

    out_dir = Path(_export_path()).parent.parent / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    target = (out_dir / filename).resolve()
    if out_dir.resolve() not in target.parents:
        raise ValueError("filename must stay inside the output directory")
    target.write_text(body, encoding="utf-8")
    return f"wrote {target.name} ({len(body)} bytes)"


def computed_facts(path: str, window_ids: list[str]) -> dict[str, Any]:
    """Every number the brief is allowed to cite, keyed for the reconciler."""

    facts: dict[str, Any] = {}
    for window_id in window_ids:
        stats = compute_window_stats(path, window_id)
        for key, value in stats.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                facts[f"{window_id}.{key}"] = float(value)
    return facts


# --- agent ---
"""Build the brief agent: instructions, tools, typed output."""


from openminion import Agent

from nodebrief_core import Brief
from nodebrief_core import compare_windows, list_metric_windows, node_report, window_stats, write_brief

INSTRUCTIONS = """\
You are a node operations analyst for a Cortensor inference node.

You never do arithmetic yourself. Every number you report must come from a tool
result, copied unchanged.

Work in this order:
1. Call node_report once. It returns both windows, their stats and the comparison.
2. Return the brief from that single result. Use the individual tools only if
   node_report is missing a number you need. Do not call write_brief in this turn; the operator asks for the save separately.

Rules for the brief:
- verdict is "healthy" when the error rate is under 1 percent and p95 latency is
  under 2000 ms, "degraded" when one of those thresholds is crossed, and
  "incident" when both are crossed.
- evidence holds every number you cite, with the metric name exactly as the
  stats tool spelled it and the window id it came from.
- findings describe what changed, in plain language, without new numbers.
- actions are concrete next steps for the node operator.
"""


def build_agent(session_id: str) -> Agent:
    """Return an agent bound to the four node-brief tools."""

    return Agent(
        instructions=INSTRUCTIONS,
        tools=[node_report, list_metric_windows, window_stats, compare_windows, write_brief],
        output_type=Brief,
        session_id=session_id,
    )


# --- demo ---
"""Run the node brief end to end and show every step.

    python -m nodebrief.demo --metrics fixtures/node-metrics.json
    python -m nodebrief.demo --metrics fixtures/node-metrics.json --approve-writes
"""


import argparse
import json
import sys
from pathlib import Path

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

from nodebrief_core import build_agent
from nodebrief_core import check


def _approval(allow: bool):
    def callback(tool_name: str, args: dict, approval_id: str) -> bool:
        print(f"[approval] {tool_name} wants to run with {sorted(args)} (id {approval_id})")
        print(f"[approval] operator answer: {'approve' if allow else 'deny'}")
        return allow

    return callback


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", default="fixtures/node-metrics.json")
    parser.add_argument("--approve-writes", action="store_true", help="approve the file write")
    parser.add_argument("--session", default="nodebrief-demo")
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args(argv)

    metrics_path = Path(args.metrics).resolve()
    bind_export(str(metrics_path))

    prompt = (
        "Produce the operator brief for the newest window in this export, "
        "compared with the window before it."
    )

    try:
        with build_agent(args.session) as agent:
            print(f"[run] session={args.session} export={metrics_path.name}")
            result = agent.run(
                prompt,
                timeout_seconds=args.timeout,
                approval_callback=_approval(args.approve_writes),
            )
            brief = result.output
            print("\n[agent] tool calls and tokens:", json.dumps(result.stats, sort_keys=True))
            print("\n[brief]")
            print(brief.model_dump_json(indent=2))

            windows = [w["window"] for w in json.loads(list_metric_windows())]
            facts = computed_facts(str(metrics_path), windows)
            report = check(brief, facts)
            print("\n[reconcile]", json.dumps(report, indent=2))
            if not report["ok"]:
                print("[reconcile] brief rejected: it cites numbers the tools never produced")
                return 2

            save = agent.run(
                "Save this brief as brief.md with write_brief, then confirm the file name.",
                timeout_seconds=args.timeout,
                approval_callback=_approval(args.approve_writes),
            )
            print("\n[save]", save.text.strip()[:400])
    except ProviderError as exc:
        print(f"[provider error] {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    except TurnTimeoutError as exc:
        print(f"[timeout] {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print(f"[invalid output] {exc.raw_text}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
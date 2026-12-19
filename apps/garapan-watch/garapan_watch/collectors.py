"""Read-only collectors.

Garapan Watch never signs, spends, or posts. It only reads status artifacts
that other automation already produced (proof JSON files, strategy logs,
volume-run reports) or bundled sample fixtures, and normalizes them into
ProjectStatus records.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class ProjectStatus:
    project: str
    date: str
    ok: bool
    headline: str
    metrics: dict = field(default_factory=dict)
    source: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _load_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _num(value) -> float | None:
    """Numeric value or None. Real artifacts store numbers as strings
    (e.g. Polyester volume_usdt), so parse those; bools never count."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _zero_claim_streak(proof_dir: Path, stem_prefix: str, date: str) -> int:
    """Consecutive days ending at `date` whose proof file claimed zero.

    Walks backwards day by day over <prefix>-<date>.json files; stops at the
    first missing/unreadable/non-zero day. Capped at 60 days.
    """
    from datetime import date as _date, timedelta
    try:
        day = _date.fromisoformat(date)
    except ValueError:
        return 0
    streak = 0
    for _ in range(60):
        data = _load_json(proof_dir / f"{stem_prefix}-{day.isoformat()}.json")
        if not isinstance(data, dict) or _num(data.get("claimed")) != 0:
            break
        streak += 1
        day -= timedelta(days=1)
    return streak


def collect_proof_dir(proof_dir: Path, date: str) -> list[ProjectStatus]:
    """Collect one status per project from proof JSONs named *-<date>.json."""
    out: list[ProjectStatus] = []
    if not proof_dir.is_dir():
        return out
    for path in sorted(proof_dir.glob(f"*-{date}.json")):
        data = _load_json(path)
        if not isinstance(data, dict):
            out.append(ProjectStatus(path.stem, date, False,
                                     "proof file unreadable", {}, path.name))
            continue
        project = str(data.get("project") or path.stem.rsplit("-", 3)[0])
        blocked = data.get("blocked")
        metrics = {k: _num(data.get(k)) for k in
                   ("xp_before", "xp_after", "xp_delta", "rank", "rank_after",
                    "ap_after", "claimed", "seats", "heat", "pending", "balance")
                   if _num(data.get(k)) is not None}
        # Some proofs nest HEAT as {"earned_this_run": n, ...}.
        if "heat" not in metrics and isinstance(data.get("heat"), dict):
            earned = _num(data["heat"].get("earned_this_run"))
            if earned is not None:
                metrics["heat"] = earned
        # A proof whose internal date disagrees with its filename is stale.
        if isinstance(data.get("date"), str) and data["date"] != date:
            metrics["proof_date"] = data["date"]
        # Live emission-stopped detection: count zero-claim days backwards.
        if metrics.get("claimed") == 0:
            prefix = path.stem[: -(len(date) + 1)]
            streak = _zero_claim_streak(proof_dir, prefix, date)
            if streak:
                metrics["zero_days"] = streak
        if isinstance(data.get("cycles"), list):
            metrics["cycles"] = len(data["cycles"])
        steps = data.get("steps") if isinstance(data.get("steps"), dict) else {}
        skipped = [f"{k}: {v}" for k, v in steps.items()
                   if isinstance(v, str) and v.startswith("skipped")]
        bits = []
        if "xp_delta" in metrics: bits.append(f"XP +{metrics['xp_delta']}")
        if "rank_after" in metrics: bits.append(f"rank #{metrics['rank_after']}")
        if "ap_after" in metrics: bits.append(f"AP {metrics['ap_after']}")
        if "claimed" in metrics:
            bits.append(f"claimed {metrics['claimed']}"
                        + (f"/{metrics['seats']} seats" if "seats" in metrics else ""))
        if "heat" in metrics: bits.append(f"HEAT {metrics['heat']}")
        if isinstance(data.get("cycles"), list):
            bits.append(f"{len(data['cycles'])} cycles")
        if skipped:
            metrics["skipped_steps"] = len(skipped)
        headline = (f"blocked: {blocked}" if blocked
                    else ", ".join(bits) or "daily run recorded")
        if skipped:
            headline += f" ({len(skipped)} step(s) skipped)"
        out.append(ProjectStatus(project, date, not blocked, headline,
                                 metrics, path.name))
    return out


def collect_cardinal(log_path: Path) -> ProjectStatus | None:
    """Latest cycle line from a Cardinal-style strategy.jsonl log."""
    if not log_path.is_file():
        return None
    last_cycle = None
    for line in log_path.read_text(errors="ignore").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("event") == "cycle":
            last_cycle = row
    if not last_cycle:
        return None
    sig = last_cycle.get("signal")
    signal = sig.get("side", "unknown") if isinstance(sig, dict) else (
        sig if isinstance(sig, str) else "unknown")
    equity = _num(last_cycle.get("equity"))
    cash = _num(last_cycle.get("wallet"))  # cash balance, not an address
    eq_txt = f"${equity:,.2f}" if equity is not None else "unknown"
    return ProjectStatus(
        "cardinal", str(last_cycle.get("ts", ""))[:10], True,
        f"signal {signal}, equity {eq_txt}",
        {"equity": equity, "signal": signal, "cash_usd": cash},
        log_path.name)


def collect_polyester(runs_dir: Path) -> ProjectStatus | None:
    """Newest volume-run JSON from a Polyester-style runs directory."""
    if not runs_dir.is_dir():
        return None
    runs = sorted(runs_dir.glob("run-*-live.json"))
    if not runs:
        return None
    data = _load_json(runs[-1])
    if not data:
        return None
    volume = _num(data.get("volume_usdt")) or 0
    target = _num(data.get("target_usdt")) or 0
    errors = data.get("errors")
    errors = errors if isinstance(errors, list) else []
    raw = runs[-1].stem[4:12]  # run-YYYYMMDD-... -> ISO date
    run_date = f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}" if raw.isdigit() else ""
    return ProjectStatus(
        "polyester", run_date, not errors,
        f"volume ${volume:,.0f} vs target ${target:,.0f}, "
        f"{data.get('orders', 0)} orders, {len(errors)} errors",
        {"volume_usdt": volume, "target_usdt": target,
         "orders": data.get("orders"), "errors": len(errors)},
        runs[-1].name)


def collect_sample(sample_dir: Path) -> list[ProjectStatus]:
    """Bundled fixtures so anyone can reproduce the demo without private data."""
    out = []
    for path in sorted(sample_dir.glob("*.json")):
        data = _load_json(path)
        if isinstance(data, dict) and "project" in data:
            metrics = data.get("metrics")
            out.append(ProjectStatus(
                str(data["project"]), str(data.get("date", "")),
                bool(data.get("ok", True)), str(data.get("headline", "")),
                metrics if isinstance(metrics, dict) else {}, path.name))
    return out


def collect_all(date: str, proof_dir: Path | None = None,
                cardinal_log: Path | None = None,
                polyester_runs: Path | None = None,
                sample_dir: Path | None = None) -> list[ProjectStatus]:
    statuses: list[ProjectStatus] = []
    if sample_dir:
        statuses += collect_sample(sample_dir)
    if proof_dir:
        statuses += collect_proof_dir(proof_dir, date)
    if cardinal_log and (s := collect_cardinal(cardinal_log)):
        statuses.append(s)
    if polyester_runs and (s := collect_polyester(polyester_runs)):
        statuses.append(s)
    return statuses


def today() -> str:
    """Local calendar date (the operator's day, not UTC's)."""
    return datetime.now().astimezone().strftime("%Y-%m-%d")

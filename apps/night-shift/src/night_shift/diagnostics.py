"""OpenMinion self-diagnostics runner and host/storage resource probes."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import psutil

from night_shift.config import NightShiftConfig
from night_shift.storage import init_db, save_diagnostic, utc_now_iso
from night_shift.observability import capture_handled


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError as exc:
                capture_handled(exc, "diagnostics.py:28")
                continue
    return total


def collect_resource_metrics(
    *,
    db_path: Path,
    home_root: Path,
    runs_dir: Path,
    disk_warn_threshold_mb: float = 1024.0,
) -> dict[str, Any]:
    """Measure process RSS, SQLite/OpenMinion store sizes, and disk free space."""
    proc = psutil.Process(os.getpid())
    mem_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    db_bytes = db_path.stat().st_size if db_path.exists() else 0
    om_dir = home_root / ".openminion"
    om_bytes = _dir_size_bytes(om_dir)
    sessions_dir = om_dir / "sessions"
    open_sessions = len(list(sessions_dir.glob("*"))) if sessions_dir.exists() else 0
    runs_dir.mkdir(parents=True, exist_ok=True)
    disk_usage = shutil.disk_usage(runs_dir)
    disk_free_mb = round(disk_usage.free / (1024 * 1024), 2)
    return {
        "process_rss_mb": mem_mb,
        "sqlite_db_bytes": db_bytes,
        "openminion_store_bytes": om_bytes,
        "open_sessions_count": open_sessions,
        "disk_free_mb": disk_free_mb,
        "disk_warning": disk_free_mb < disk_warn_threshold_mb,
    }


def _extract_json_from_cli_output(raw: str) -> dict[str, Any] | None:
    """OpenMinion CLI sometimes emits INFO logs before the JSON object on stdout."""
    idx = raw.find("{")
    while idx != -1:
        candidate = raw[idx:]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            capture_handled(exc, "diagnostics.py:70")
            pass
        idx = raw.find("{", idx + 1)
    return None


def resolve_openminion_executable() -> list[str]:
    scripts_dir = Path(sys.executable).parent
    for name in ("openminion.exe", "openminion"):
        candidate = scripts_dir / name
        if candidate.exists():
            return [str(candidate)]
    return [sys.executable, "-m", "openminion"]


def run_openminion_doctor(
    config: NightShiftConfig,
    *,
    home_root: Path,
    db_path: Path | None = None,
    check_turn: bool = False,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    """Run `openminion doctor --json` (optionally `--check-turn`) and persist result."""
    target_db = db_path or config.db_path
    init_db(target_db)
    cfg_path = config.write_openminion_config(
        home_root=home_root,
        timeout_seconds=timeout_seconds,
    )

    cmd = [
        *resolve_openminion_executable(),
        "--home-root",
        str(home_root),
        "--config",
        str(cfg_path),
        "doctor",
        "--json",
    ]
    if check_turn:
        cmd.append("--check-turn")

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        parsed = _extract_json_from_cli_output(proc.stdout) or _extract_json_from_cli_output(
            proc.stderr
        )
        summary = (parsed or {}).get("summary", {})
        counts = summary.get("counts", {})
        failed_ids = [
            c.get("id")
            for c in (parsed or {}).get("checks", [])
            if isinstance(c, dict) and c.get("status") == "fail"
        ]
        result = {
            "recorded_at": utc_now_iso(),
            "command": " ".join(cmd),
            "returncode": proc.returncode,
            "latency_ms": latency_ms,
            "ok": bool(summary.get("ok", proc.returncode == 0)),
            "counts": counts,
            "failed_ids": failed_ids,
            "raw_parsed": parsed is not None,
        }
    except subprocess.TimeoutExpired as exc:
        capture_handled(exc, "diagnostics.py:143")
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        result = {
            "recorded_at": utc_now_iso(),
            "command": " ".join(cmd),
            "returncode": -1,
            "latency_ms": latency_ms,
            "ok": False,
            "counts": {"fail": 1},
            "failed_ids": ["doctor.timeout"],
            "raw_parsed": False,
        }

    save_diagnostic(
        target_db,
        recorded_at=result["recorded_at"],
        command=result["command"],
        ok=result["ok"],
        counts=result["counts"],
        raw_payload=result,
    )
    return result

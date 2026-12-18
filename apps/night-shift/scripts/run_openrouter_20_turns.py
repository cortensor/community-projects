"""Collect real Cortensor metrics and run 20 OpenRouter Agent.run turns."""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from openminion import APIRuntime, Agent

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from night_shift.agent import (
    MORNING_INSTRUCTIONS,
    _unwrap_agent_text,
    compute_yesterday_deltas,
    extract_agent_telemetry,
    generate_morning_report,
    previous_report_metrics,
    run_collection_cycle,
)
from night_shift.config import NightShiftConfig
from night_shift.grounding import verify_report_grounding
from night_shift.storage import get_latest_metrics, init_db, utc_now_iso


def main() -> int:
    cfg = NightShiftConfig.from_env(root=ROOT).with_provider("openrouter")
    init_db(cfg.db_path)

    # 1. Fresh live collection from Cortensor public endpoints
    col_res = run_collection_cycle(cfg, db_path=cfg.db_path)
    latest = get_latest_metrics(cfg.db_path)
    flat_metrics = {k: float(v["value"]) for k, v in latest.items()}

    out_dir = cfg.runs_dir / "openrouter-20-turns"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "turns_20.jsonl"
    log_path.write_text("", encoding="utf-8")

    cfg_path = cfg.write_openminion_config(home_root=ROOT)
    runtime = APIRuntime.from_config_path(str(cfg_path), home_root=ROOT)

    turns_data: list[dict] = []
    tz = ZoneInfo(cfg.timezone)
    yesterday_line, extra_vals = compute_yesterday_deltas(
        flat_metrics,
        previous_report_metrics(
            cfg.db_path,
            report_date=datetime.now(tz).strftime("%Y-%m-%d"),
            now_utc=datetime.now(timezone.utc),
        ),
    )

    try:
        # Run 1 full grounded morning report outcome + verifier subagent first
        rep_outcome = generate_morning_report(
            cfg,
            db_path=cfg.db_path,
            runtime=runtime,
            send_telegram=False,
            now_local=datetime.now(tz),
            allow_fallback_on_provider_error=False,
            home_root=ROOT,
        )
        first_row = {
            "turn": 1,
            "kind": "morning_report",
            "provider": cfg.provider,
            "model": cfg.openrouter_model,
            "latency_ms": rep_outcome.telemetry.latency_ms if rep_outcome.telemetry else 0.0,
            "tokens": rep_outcome.telemetry.tokens if rep_outcome.telemetry else 0,
            "prompt_tokens": rep_outcome.telemetry.prompt_tokens if rep_outcome.telemetry else 0,
            "completion_tokens": rep_outcome.telemetry.completion_tokens if rep_outcome.telemetry else 0,
            "llm_calls_count": rep_outcome.telemetry.llm_calls_count if rep_outcome.telemetry else 0,
            "cost_usd": rep_outcome.telemetry.cost_usd if rep_outcome.telemetry else None,
            "grounding_ok": rep_outcome.grounding.ok,
            "verifier_verdict": rep_outcome.verifier.verdict if rep_outcome.verifier else "skipped",
            "ts": utc_now_iso(),
        }
        turns_data.append(first_row)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(first_row) + "\n")

        (out_dir / "morning_report.md").write_text(rep_outcome.body + "\n", encoding="utf-8")
        (out_dir / "verifier_outcome.json").write_text(
            json.dumps(rep_outcome.verifier.__dict__ if rep_outcome.verifier else {}, indent=2),
            encoding="utf-8",
        )

        # Run turns 2..20 sequentially with fresh session IDs so OpenMinion per-turn stats accumulate
        for idx in range(2, 21):
            sess = f"openrouter-turn-{idx:02d}-{int(time.time())}"
            agent = Agent(
                name="night-shift",
                agent_id="night-shift",
                session_id=sess,
                instructions=MORNING_INSTRUCTIONS,
                tools=[],
                runtime=runtime,
            )
            prompt = (
                f"Turn #{idx} digest ({datetime.now(tz).strftime('%Y-%m-%d')}):\n"
                f"Stored Cortensor metrics:\n{json.dumps(flat_metrics, indent=2, sort_keys=True)}\n"
                f"{yesterday_line}\n"
                "Incidents: No incidents.\n"
                "Write 5 concise mobile-friendly lines using ONLY numbers from the JSON above."
            )
            t0 = time.perf_counter()
            res = agent.run(prompt, session_id=sess, timeout_seconds=120.0)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            tel = extract_agent_telemetry(
                res,
                latency_ms=elapsed_ms,
                provider=cfg.provider,
                model=cfg.openrouter_model,
            )
            clean_body = _unwrap_agent_text(res.text)
            g = verify_report_grounding(clean_body, flat_metrics, extra_values=extra_vals)
            row = {
                "turn": idx,
                "kind": "digest_turn",
                "provider": tel.provider,
                "model": tel.model,
                "latency_ms": tel.latency_ms,
                "tokens": tel.tokens,
                "prompt_tokens": tel.prompt_tokens,
                "completion_tokens": tel.completion_tokens,
                "llm_calls_count": tel.llm_calls_count,
                "cost_usd": tel.cost_usd,
                "grounding_ok": g.ok,
                "ungrounded_numbers": g.ungrounded_numbers,
                "ts": utc_now_iso(),
            }
            turns_data.append(row)
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
    finally:
        runtime.close()

    latencies = sorted(r["latency_ms"] for r in turns_data)
    summary = {
        "collector_ok": sum(1 for r in col_res if r.ok),
        "collector_total": len(col_res),
        "turns": len(turns_data),
        "grounded_ok": sum(1 for r in turns_data if r["grounding_ok"]),
        "total_tokens": sum(r["tokens"] for r in turns_data),
        "total_llm_calls": sum(r["llm_calls_count"] for r in turns_data),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": latencies[int(0.95 * (len(latencies) - 1))] if latencies else 0.0,
        "provider": cfg.provider,
        "model": cfg.openrouter_model,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

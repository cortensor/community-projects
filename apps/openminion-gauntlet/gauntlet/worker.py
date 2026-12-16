"""Run probes for one target in an isolated process.

The runner starts one worker per target with OPENMINION_HOME pointing at that
target's private home. Results are written as tagged JSON lines on stdout.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

TAG = "@@GAUNTLET "


def emit(event: dict) -> None:
    sys.stdout.write(TAG + json.dumps(event) + "\n")
    sys.stdout.flush()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--probes", default="", help="comma-separated probe ids or blocks")
    parser.add_argument("--turn-timeout", type=float, default=150.0)
    args = parser.parse_args()

    import openminion

    from .probes import BLOCKS, REGISTRY, ProbeContext, execute
    from .targets import get_target

    target = get_target(args.target)
    wanted = {p.strip() for p in args.probes.split(",") if p.strip()}
    specs = [
        s for s in REGISTRY.values() if not wanted or s.id in wanted or s.block in wanted
    ]
    specs.sort(key=lambda s: BLOCKS.index(s.block))
    workspace = Path(tempfile.mkdtemp(prefix=f"gauntlet-{target.id}-"))
    ctx = ProbeContext(
        target_id=target.id,
        model=target.model,
        config_path=target.config_path,
        workspace=workspace,
        run_id=args.run_id,
        has_model=target.preset != "echo",
        turn_timeout=args.turn_timeout,
        env=dict(os.environ),
    )
    emit({"event": "start", "total": len(specs), "openminion_version": openminion.__version__})
    for index, spec in enumerate(specs, 1):
        emit({"event": "probe_start", "probe_id": spec.id, "index": index})
        record = execute(spec, ctx)
        emit({"event": "probe_result", "index": index, **record})
        tokens = int((record.get("telemetry") or {}).get("tokens") or 0)
        if target.tpm_limit and tokens and index < len(specs):
            # stay under the provider's tokens-per-minute cap between probes
            time.sleep(min(60.0, tokens * 60.0 / target.tpm_limit))
    emit({"event": "done"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

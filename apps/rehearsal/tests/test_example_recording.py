"""The committed recordings of real rehearsals (Cerebras, gpt-oss-120b): safe to share, and replayable."""

import json
import re
from pathlib import Path

import pytest

from rehearsal.runner import rehearse

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = [  # (plan, recording, made with input fingerprints?)
    ("plan-checkpoints.yaml", "plan-checkpoints.jsonl", False),                   # Rehearsal 0.1.0
    ("plan-checkpoints-revised.yaml", "plan-checkpoints-revised.jsonl", True),   # Rehearsal 0.1.1
    ("release-notes-compact.yaml", "release-notes-compact.jsonl", True),         # Rehearsal 0.1.1, a PASS
]
CASES = [pytest.param(ROOT / "examples" / "rehearsals" / plan, ROOT / "examples" / "recordings" / rec, fp, id=rec)
         for plan, rec, fp in EXAMPLES]


@pytest.mark.parametrize(("plan", "recording", "fingerprinted"), CASES)
def test_recording_holds_no_key_and_no_local_paths(plan: Path, recording: Path, fingerprinted: bool) -> None:
    text = recording.read_text(encoding="utf-8")
    assert not re.search(r"csk-[A-Za-z0-9]{8,}", text)          # Cerebras keys start with csk-
    assert "Bearer " not in text and "Authorization" not in text
    assert str(Path.home()) not in text and "/Users/" not in text
    assert "rehearsal-sandbox-" not in text and "/var/folders/" not in text
    assert "{REHEARSAL_SANDBOX}" in text                         # the sandbox path, scrubbed


@pytest.mark.slow
@pytest.mark.parametrize(("plan", "recording", "fingerprinted"), CASES)
def test_recording_replays_to_the_recorded_result(plan: Path, recording: Path, fingerprinted: bool, tmp_path) -> None:
    meta = json.loads(recording.read_text(encoding="utf-8").splitlines()[0])["meta"]
    report = rehearse(plan, replay=recording, out_dir=tmp_path / "runs")
    assert report.mode == "replay" and report.provider == f"replay of {meta['provider']}"
    assert report.replay_matches is True, report.replay_differences
    assert report.verdict == meta["result"]["verdict"]
    if fingerprinted:  # recorded with this exact skill and plan, so the replay can say so
        assert report.inputs_verified is True

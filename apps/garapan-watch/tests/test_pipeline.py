import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from garapan_watch.agent import run_pipeline
from garapan_watch.anomalies import detect
from garapan_watch.brief import approval_gate, render_brief
from garapan_watch.collectors import ProjectStatus

ROOT = Path(__file__).resolve().parent.parent


def test_sample_pipeline_flags_known_anomalies():
    statuses, anomalies = run_pipeline("2026-12-13",
                                       sample_dir=ROOT / "sample_data")
    assert len(statuses) == 5
    rules = {(a.project, a.rule) for a in anomalies}
    assert ("buzzchain", "emission_stopped") in rules
    assert ("flop", "faucet_failed") in rules
    assert ("flop", "run_blocked") in rules


def test_rank_drop_and_equity_drop():
    now = [ProjectStatus("x", "2026-12-13", True, "", {"rank": 200, "equity": 100})]
    prev = [ProjectStatus("x", "2026-12-12", True, "", {"rank": 100, "equity": 900})]
    rules = {a.rule for a in detect(now, prev)}
    assert rules == {"rank_dropped", "equity_drop"}


def test_volume_shortfall():
    s = [ProjectStatus("p", "2026-12-13", True, "",
                       {"volume_usdt": 100, "target_usdt": 50000})]
    assert detect(s)[0].rule == "volume_shortfall"


def test_brief_and_gate():
    statuses, anomalies = run_pipeline("2026-12-13",
                                       sample_dir=ROOT / "sample_data")
    brief = render_brief("2026-12-13", statuses, anomalies, "Summary text.")
    assert "Summary text." in brief and "emission_stopped" in brief
    assert approval_gate(brief, approve=True) == "posted (stub)"
    assert approval_gate(brief, approve=False,
                         ask=lambda _: "no") == "draft only"


def test_malformed_artifacts_do_not_crash(tmp_path):
    from garapan_watch.collectors import (collect_cardinal, collect_polyester,
                                          collect_proof_dir)
    (tmp_path / "c.jsonl").write_text(
        '{"event":"cycle","signal":"long","equity":null}\nnot json\n')
    s = collect_cardinal(tmp_path / "c.jsonl")
    assert s.metrics["equity"] is None and "unknown" in s.headline
    (tmp_path / "run-20261213-1-live.json").write_text(
        '{"volume_usdt":"abc","errors":"oops"}')
    s = collect_polyester(tmp_path)
    assert s.date == "2026-12-13" and s.ok
    (tmp_path / "x-2026-12-13.json").write_text("[1,2]")
    (tmp_path / "y-2026-12-13.json").write_text("{corrupt")
    (tmp_path / "z-2026-12-13.json").write_text(
        '{"date":"2026-11-24","claimed":true,"heat":{"earned_this_run":500}}')
    got = {s.project: s for s in collect_proof_dir(tmp_path, "2026-12-13")}
    assert got["x-2026-12-13"].ok is False
    assert "claimed" not in got["z"].metrics  # bool is not a number
    assert got["z"].metrics["heat"] == 500
    assert got["z"].metrics["proof_date"] == "2026-11-24"
    rules = {a.rule for a in detect(list(got.values()),
                                     brief_date="2026-12-13")}
    assert "stale_data" in rules


def test_zero_claim_streak_and_bad_metric_types(tmp_path):
    from garapan_watch.collectors import collect_proof_dir
    for d in ("2026-12-11", "2026-12-12", "2026-12-13"):
        (tmp_path / f"buzz-{d}.json").write_text(
            '{"claimed":0,"seats":101}')
    s = collect_proof_dir(tmp_path, "2026-12-13")[0]
    assert s.metrics["zero_days"] == 3
    assert detect([s])[0].rule == "emission_stopped"
    bad = ProjectStatus("a", "2026-12-13", True, "",
                        {"claimed": 0, "zero_days": "17",
                         "volume_usdt": "5", "target_usdt": 10})
    assert detect([bad]) == []  # wrong types: no crash, no false flag


def test_gate_eof_never_approves():
    def eof(_):
        raise EOFError
    assert approval_gate("b", approve=False, ask=eof) == "draft only"

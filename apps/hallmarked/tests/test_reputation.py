import json
import shutil

import pytest
from typer.testing import CliRunner

from hallmarked.canon import canonical_json
from hallmarked.cli import app
from hallmarked.reputation import (BundleFacts, Table, WorkerFacts, _canary_facts, _worker_facts, judge_agreement,
                                   log_usage, reputation, scan_bundles, select_workers, format_report)
from hallmarked.verify import VerifyReport
from hallmarked.roster import WorkerSpec
from test_canary import fast_canary, fast_worker_canary, roster  # noqa: F401  (fixtures)
from test_verify_judging import judged, judged_live, read, reseal  # noqa: F401  (fixtures)

runner = CliRunner()


def spec(i, model=None):
    return WorkerSpec(id=i, provider="echo", model=model or f"m-{i}")


def lines(*durations, tokens=None):
    return {"lines": [{"block": "agent", "operation": "run", "duration_ms": d,
                       "tokens": tokens} for d in durations]
            + [{"block": "agent", "operation": "close", "duration_ms": 999, "tokens": None}]}


def gather(tmp_path, *bundles):
    """Copy bundle folders under one scan root."""
    root = tmp_path / "scan"
    root.mkdir(exist_ok=True)
    for name, src in bundles:
        shutil.copytree(src, root / name)
    return root


# -- pure rules -------------------------------------------------------------------------------

def test_judge_agreement_counts_pairs_without_second_opinion():
    f = [{"judges": ["j1", "j2"], "votes": ["uphold", "uphold"], "second_opinion": None},
         {"judges": ["j1", "j2"], "votes": ["uphold", "reject"], "second_opinion": {"judge": "j3", "vote": "reject"}},
         {"judges": ["j1", "j2"], "votes": ["unsure", "unsure"], "second_opinion": None},
         {"judges": ["j1", "j2"], "votes": ["reject", None], "second_opinion": None},
         {"judges": [], "votes": [], "second_opinion": None}, "junk"]
    got = judge_agreement([x for x in f if isinstance(x, dict)])
    assert got == {"j1": (4, 1), "j2": (4, 1)}


def test_log_usage_sums_tokens_and_ignores_missing_data():
    tok = {"input_tokens": 10, "output_tokens": 5}
    assert log_usage(lines(100, 300, tokens=tok)) == (30, (100, 300))
    assert log_usage(lines(100, tokens=None)) == (None, (100,))  # missing is None, never 0
    assert log_usage({"lines": []}) == (None, ())
    assert log_usage("garbage") == (None, ())


def facts(model, wid, acceptable, reviews=1, **kw):
    w = WorkerFacts(worker=wid, model=model, first_attempt_reviews=reviews,
                    first_attempt_acceptable=acceptable, **kw)
    return BundleFacts(path=f"b-{model}-{wid}", counted=True, rubric="code-review@1", workers=(w,))


def test_reputation_rows_are_sorted_and_use_none_for_no_data():
    t = reputation([facts("zeta", "w2", 1, tokens=7, durations_ms=(10, 30)),
                    facts("alpha", "w9", 0, findings=4, fabricated=1),
                    facts("alpha", "w1", 1, reviews=1)])
    assert [(r["model"], r["worker"]) for r in t.workers] == [("alpha", "w1"), ("alpha", "w9"), ("zeta", "w2")]
    zeta = t.workers[2]
    assert zeta["tokens"] == 7 and zeta["latency_ms_median"] == 20 and zeta["fabricated_share"] is None
    alpha1 = t.workers[0]
    assert alpha1["tokens"] is None and alpha1["latency_ms_median"] is None
    assert alpha1["judge_agreement_rate"] is None
    model_alpha = t.models[0]
    assert model_alpha["model"] == "alpha" and model_alpha["first_attempt_pass_rate"] == 0.5
    assert model_alpha["fabricated_share"] == 0.25


# -- selection --------------------------------------------------------------------------------

def table_with(**rates):
    """rates: worker id -> (reviews, pass rate); model is m-<id>."""
    return Table(workers=[{"model": f"m-{i}", "worker": i, "first_attempt_reviews": n,
                           "first_attempt_pass_rate": r} for i, (n, r) in rates.items()])


def test_select_workers_keeps_exploration_slot_and_is_deterministic():
    cands = [spec("a"), spec("b"), spec("c"), spec("d")]
    t = table_with(a=(10, 0.9), b=(10, 0.8), c=(2, 0.5), d=(10, 0.7))
    first = select_workers(cands, t, 3)
    assert [w.id for w in first] == ["a", "b", "c"]  # c is least tested, a and b the best of the rest
    assert select_workers(cands, t, 3) == first
    assert [w.id for w in select_workers(cands, t, 1)] == ["c"]


def test_select_workers_treats_no_history_as_least_tested_and_breaks_ties_by_roster_order():
    cands = [spec("a"), spec("b"), spec("c"), spec("d")]
    t = table_with(a=(5, 0.5), b=(5, 0.5))  # c and d have no history
    assert [w.id for w in select_workers(cands, t, 2)] == ["a", "c"]
    assert [w.id for w in select_workers(cands, Table(), 2)] == ["b", "a"]  # a explores (first in roster order), b leads
    # a model name with a provider prefix still matches its history
    cands = [spec("a", "openai/m-a"), spec("b")]
    assert [w.id for w in select_workers(cands, table_with(a=(1, 1.0), b=(9, 0.1)), 1)] == ["a"]


def test_select_workers_bounds():
    cands = [spec("a"), spec("b")]
    for n in (0, -1):
        with pytest.raises(ValueError):
            select_workers(cands, Table(), n)
    assert select_workers(cands, Table(), 2) == cands
    assert select_workers(cands, Table(), 5) == cands


# -- bundles ----------------------------------------------------------------------------------

def test_counted_bundle_feeds_reputation(judged_live, tmp_path):
    root, pub, _ = judged_live
    got = scan_bundles(gather(tmp_path, ("live", root)), pub)
    assert [(b.path, b.counted) for b in got] == [("live", True)]
    t = reputation(got)
    assert [(r["model"], r["worker"]) for r in t.workers] == [
        ("model-j1", "j1"), ("model-j2", "j2"), ("model-w1", "w1"), ("model-w2", "w2")]
    w1 = next(r for r in t.workers if r["worker"] == "w1")
    assert (w1["first_attempt_reviews"], w1["first_attempt_pass_rate"]) == (1, 1.0)
    assert w1["findings"] == 1 and w1["fabricated"] == 0 and w1["fabricated_share"] == 0.0
    j1 = next(r for r in t.workers if r["worker"] == "j1")
    assert (j1["judge_pairs"], j1["judge_agreement_rate"]) == (2, 1.0)
    assert j1["first_attempt_pass_rate"] is None  # a judge wrote no reviews
    assert t.models[0]["rubric"] == "code-review@1"


def test_tokens_and_latency_come_from_findings_logs(judged_live, tmp_path):
    root, pub, priv = judged_live
    tok = {"input_tokens": 100, "output_tokens": 20}
    reseal(root, priv, {"findings/w1.json": canonical_json(lines(100, 300, 200, tokens=tok))})
    t = reputation(scan_bundles(gather(tmp_path, ("live", root)), pub))
    w1 = next(r for r in t.workers if r["worker"] == "w1")
    assert (w1["tokens"], w1["model_calls"], w1["latency_ms_median"]) == (360, 3, 200)
    w2 = next(r for r in t.workers if r["worker"] == "w2")
    assert w2["tokens"] is None and w2["latency_ms_median"] is None


def test_offline_bundle_is_listed_but_never_counts(judged, tmp_path):
    root, pub, _ = judged
    got = scan_bundles(gather(tmp_path, ("echo", root)), pub)
    assert [(b.counted, b.skip_reason) for b in got] == [(False, "offline")]
    t = reputation(got)
    assert t.workers == [] and t.models == [] and t.canary == []
    assert t.skipped[0]["reason"] == "offline" and t.counted == [] and t.scanned == 1


def test_tampered_bundle_is_skipped_with_its_stage(judged_live, tmp_path):
    root, pub, _ = judged_live
    bad = gather(tmp_path, ("live", root), ("tampered", root))
    path = bad / "tampered" / "reviews" / "w1.attempt1.json"
    path.write_text(path.read_text() + " ", encoding="utf-8")
    got = scan_bundles(bad, pub)
    by = {b.path: b for b in got}
    assert by["live"].counted and not by["tampered"].counted
    assert (by["tampered"].skip_reason, by["tampered"].stage) == ("verify", "manifest")
    t = reputation(got)
    assert [s["path"] for s in t.skipped] == ["tampered"]
    assert next(r for r in t.workers if r["worker"] == "w1")["first_attempt_reviews"] == 1  # only the good bundle


def test_offline_canary_is_skipped_as_offline_and_leaves_no_rows(fast_canary, tmp_path):  # noqa: F811
    can_root, can_pub, _, _ = fast_canary
    assert read(can_root, "job.json")["offline"] is True
    got = scan_bundles(gather(tmp_path, ("canary", can_root)), can_pub)
    assert [(b.counted, b.skip_reason, b.canary) for b in got] == [(False, "offline", ())]
    t = reputation(got)
    assert t.workers == [] and t.models == [] and t.canary == []


def _live_providers(job: dict) -> None:
    """Stand-in for a live roster: an echo member would keep the bundle out of every row."""
    for m in [*job["roster"]["workers"], *job["roster"]["judges"]]:
        m["provider"] = "live-stand-in"


def test_live_canary_feeds_only_canary_rows(fast_canary, tmp_path, monkeypatch):  # noqa: F811
    can_root, can_pub, priv, scores = fast_canary
    job = read(can_root, "job.json")
    job["offline"] = False
    _live_providers(job)
    reseal(can_root, priv, {"job.json": canonical_json(job)})
    # the echo roster no longer verifies once offline is false, so stand in for verify here
    monkeypatch.setattr("hallmarked.reputation.verify_bundle",
                        lambda p, k, allow_unpinned=False: VerifyReport(ok=True, failures=[], signature="pinned", rechecked=0))
    got = scan_bundles(gather(tmp_path, ("canary", can_root)), can_pub)
    assert [(b.counted, b.skip_reason, b.canary_kind) for b in got] == [(False, "canary", "judge")]
    t = reputation(got)
    assert t.workers == [] and t.models == []
    rows = {(r["worker"], r["kind"]): r for r in t.canary}
    assert {k[1] for k in rows} == {"judge"}
    for j, sc in scores["judges"].items():
        r = rows[(j, "judge")]
        assert (r["passed"], r["total"], r["pass_rate"]) == (sc["rejected"], sc["calls"], sc["score"])
    both = reputation([facts("model-j1", "j1", 1), *got])
    assert both.canary == t.canary
    assert [(r["model"], r["jobs"], r["first_attempt_reviews"]) for r in both.workers] == [("model-j1", 1, 1)]
    assert both.models[0]["canary_pass_rate"]["judge"] is None  # model-j1 differs from the roster's echo-j* names


def test_clean_canary_facts_and_model_rate(tmp_path):
    (tmp_path / "canary.json").write_text(json.dumps({"kind": "clean", "workers": {
        "w1": {"passed": True, "upheld_findings": 0}, "w2": {"passed": False, "upheld_findings": 1}}}))
    cf = _canary_facts(tmp_path, {}, {"w1": "m1", "w2": "m1"})
    assert [(c.kind, c.worker, c.passed, c.total) for c in cf] == [("clean", "w1", 1, 1), ("clean", "w2", 0, 1)]
    t = reputation([facts("m1", "w1", 1), BundleFacts(path="c", counted=False, skip_reason="canary", canary=cf)])
    assert t.models[0]["canary_pass_rate"] == {"worker": None, "clean": 0.5, "judge": None}


def test_findings_and_fabricated_count_attempt_one_only(tmp_path):
    (tmp_path / "checks").mkdir()
    (tmp_path / "judging.json").write_text("{}")
    (tmp_path / "job.json").write_text("{}")
    a1 = {"findings": [{}, {}], "fabricated": 1, "mechanically_acceptable": False}
    a2 = {"findings": [{}] * 5, "fabricated": 4, "mechanically_acceptable": True}
    (tmp_path / "checks" / "w1.attempt1.json").write_text(json.dumps(a1))
    (tmp_path / "checks" / "w1.attempt2.json").write_text(json.dumps(a2))
    job = {"roster": {"workers": [{"id": "w1", "model": "m1"}], "judges": []}}
    (w,) = _worker_facts(tmp_path, job)
    assert (w.first_attempt_reviews, w.first_attempt_acceptable, w.findings, w.fabricated) == (1, 0, 2, 1)


# -- signature handling (ruling R8) -------------------------------------------------------------

def test_scan_without_pinned_key_fails_closed(judged_live, tmp_path):
    root = gather(tmp_path, ("live", judged_live[0]))
    with pytest.raises(ValueError, match="pinned"):
        scan_bundles(root, None)


def test_self_attested_bundles_go_to_their_own_section(judged_live, tmp_path):
    live, pub, _ = judged_live
    root = gather(tmp_path, ("live", live))
    got = scan_bundles(root, None, allow_self_attested=True)
    assert [(b.counted, b.signature) for b in got] == [(True, "self_attested")]
    t = reputation(got)
    assert t.workers == [] and t.models == []  # main rows stay empty
    assert t.self_attested is not None and len(t.self_attested.workers) == 4
    d = t.to_dict()
    assert d["bundles"]["counted"] == [{"path": "live", "signature": "self_attested"}]
    assert len(d["self_attested"]["workers"]) == 4
    pinned = scan_bundles(root, pub, allow_self_attested=True)
    assert [b.signature for b in pinned] == ["pinned"]
    tp = reputation(pinned)
    assert len(tp.workers) == 4 and tp.self_attested is None


def test_worker_canary_scores_are_reported_per_worker(fast_worker_canary, tmp_path, monkeypatch):  # noqa: F811
    root, pub, priv = fast_worker_canary
    job = read(root, "job.json")
    job["offline"] = False
    _live_providers(job)
    reseal(root, priv, {"job.json": canonical_json(job)})
    monkeypatch.setattr("hallmarked.reputation.verify_bundle",
                        lambda p, k, allow_unpinned=False: VerifyReport(ok=True, failures=[], signature="pinned", rechecked=0))
    t = reputation(scan_bundles(gather(tmp_path, ("wc", root)), pub))
    rows = {r["worker"]: r for r in t.canary if r["kind"] == "worker"}
    assert (rows["w1"]["passed"], rows["w1"]["total"], rows["w1"]["pass_rate"]) == (2, 2, 1.0)
    assert (rows["w2"]["passed"], rows["w2"]["pass_rate"]) == (0, 0.0)


def test_scan_requires_a_directory(tmp_path):
    with pytest.raises(NotADirectoryError):
        scan_bundles(tmp_path / "missing", None, allow_self_attested=True)


# -- report command ---------------------------------------------------------------------------

def test_report_json_shape_and_determinism(judged_live, tmp_path):
    live, pub, _ = judged_live
    root = gather(tmp_path, ("b-live", live), ("a-copy", live))
    (root / "a-copy" / "final_review.md").write_text("tampered")
    key = tmp_path / "k.pub"
    import base64
    key.write_text(base64.b64encode(pub).decode() + "\n")
    args = ["report", "--bundles", str(root), "--public-key", str(key), "--json"]
    r1, r2 = runner.invoke(app, args), runner.invoke(app, args)
    assert r1.exit_code == 0, r1.output
    assert r1.output == r2.output
    data = json.loads(r1.output)
    assert list(data) == ["bundles", "canary", "leaderboard", "models", "workers"] and data["bundles"]["skipped"][0]["signature"] == "pinned"  # canonical: sorted keys
    assert data["bundles"]["scanned"] == 2 and data["bundles"]["counted"] == [{"path": "b-live", "signature": "pinned"}]
    assert [s["path"] for s in data["bundles"]["skipped"]] == ["a-copy"]
    assert data["bundles"]["skipped"][0]["reason"] == "verify"
    assert [e["rank"] for e in data["leaderboard"]] == [1, 2]
    assert set(data["models"][0]) >= {"model", "rubric", "fabricated_share", "canary_pass_rate",
                                      "judge_agreement_rate", "tokens", "latency_ms_median"}
    assert set(data["models"][0]["canary_pass_rate"]) == {"worker", "clean", "judge"}
    assert [(w["model"], w["worker"]) for w in data["workers"]] == sorted((w["model"], w["worker"]) for w in data["workers"])


def test_report_text_and_usage_errors(judged_live, tmp_path):
    live, pub, _ = judged_live
    root = gather(tmp_path, ("live", live))
    out = runner.invoke(app, ["report", "--bundles", str(root)])  # no pin: refused
    assert out.exit_code == 2
    out = runner.invoke(app, ["report", "--bundles", str(root), "--allow-self-attested"])
    assert out.exit_code == 0, out.output
    assert "self-attested" in out.output.splitlines()[0].lower() or "self-attested" in out.output.lower()
    for heading in ("leaderboard", "per-model reliability", "canary results"):
        assert heading in out.output
    assert "1 counted" in out.output and "signature=self_attested" in out.output
    js = json.loads(runner.invoke(app, ["report", "--bundles", str(root), "--allow-self-attested", "--json"]).output)
    assert js["workers"] == [] and len(js["self_attested"]["workers"]) == 4
    assert runner.invoke(app, ["report", "--bundles", str(tmp_path / "nope")]).exit_code == 2
    bad = tmp_path / "bad.pub"
    bad.write_text("not a key")
    assert runner.invoke(app, ["report", "--bundles", str(root), "--public-key", str(bad)]).exit_code == 2


def test_probe_and_post_bundles_are_skipped_with_an_honest_reason(judged_live, tmp_path, monkeypatch):
    from hallmarked.bundle import BundleWriter
    from hallmarked.checks import CHECKS_VERSION

    _, pub, priv = judged_live
    root = tmp_path / "scan"
    root.mkdir()
    w = BundleWriter(root / "probe", {"id": "pr", "kind": "probe", "checks_version": CHECKS_VERSION, "offline": False,
                                      "probes": []})
    w.add_json("probes/execution.run_turn.p.json", {"block": "execution"}, kind="probe_result")
    w.close(priv)
    w = BundleWriter(root / "post", {"id": "po", "kind": "post", "checks_version": CHECKS_VERSION})
    w.add_json("post.json", {"repo": "o/r"}, kind="post")
    w.close(priv)
    ok = lambda p, k=None, allow_unpinned=False: VerifyReport(ok=True, failures=[], signature="pinned", rechecked=0)  # noqa: E731
    monkeypatch.setattr("hallmarked.reputation.verify_bundle", ok)  # a post record's own verify stage is covered in test_post
    got = scan_bundles(root, pub)
    assert [(b.path, b.counted, b.skip_reason) for b in got] == [
        ("post", False, "post record, not a review job"), ("probe", False, "probe bundle, not a review job")]
    t = reputation(got)
    assert t.counted == [] and t.workers == [] and t.canary == [] and t.scanned == 2
    text = "\n".join(format_report(t))
    assert "probe bundle, not a review job" in text and "KeyError" not in text and "unreadable" not in text

import base64
import json
import shutil

import pytest
from typer.testing import CliRunner

from hallmarked.bundle import BundleWriter
from hallmarked.canon import canonical_json
from hallmarked.checks import CHECKS_VERSION
from hallmarked.cli import app
from hallmarked.notes import build_notes, check_recommendations, row_id
from test_canary import fast_canary  # noqa: F401  (fixture)
from test_verify_judging import judged, judged_live, read, reseal  # noqa: F401  (fixtures)

runner = CliRunner()


def _result(**kw) -> dict:
    base = dict(block="skills", name="load", status="worked", reason="", provider="prov-a", model="m-a",
                duration_ms=5, details={}, offline=False, openminion_version="0.1.25", findings=[])
    base.update(kw)
    return base


def live(block, name, provider="prov-a", **kw):
    return _result(block=block, name=name, provider=provider, **kw)


def echo(block, name, **kw):
    return _result(block=block, name=name, provider="echo", model="echo", offline=True, **kw)


def probe_bundle(root, priv, name, results, job_id=None, declared=(), created_at=None):
    job = {"id": job_id or name, "kind": "probe", "checks_version": CHECKS_VERSION, "offline": False,
           "probes": [{"block": b, "name": n, "needs_live": False} for b, n in declared]}
    if created_at is not None:
        job["created_at"] = created_at
    w = BundleWriter(root / name, job)
    for r in results:
        w.add_json(f"probes/{r['block']}.{r['name']}.{r['provider']}.json", r, kind="probe_result")
    w.close(priv)
    return root / name


def key_file(tmp_path, pub):
    p = tmp_path / "k.pub"
    p.write_text(base64.b64encode(pub).decode() + "\n")
    return p


@pytest.fixture
def scan_root(tmp_path):
    root = tmp_path / "scan"
    root.mkdir()
    return root


def notes_for(root, pub):
    return build_notes(root, pub)


# -- matrix ------------------------------------------------------------------------------------

def test_live_cell_has_status_reason_and_bundle_path(judged_live, scan_root):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb1", [live("skills", "load", status="worked_with_workaround",
                                               reason="needed a retry")])
    n = notes_for(scan_root, pub)
    assert "worked with workaround" in n.building_blocks and "needed a retry" in n.building_blocks
    assert "`pb1`" in n.building_blocks
    assert row_id("probe", "skills", "load", "prov-a") in n.row_ids
    assert "| Probe | prov-a |" in n.building_blocks


def test_offline_probe_never_fills_a_live_cell(judged_live, scan_root):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb-offline", [echo("skills", "load")], declared=[("skills", "load")])
    n = notes_for(scan_root, pub)
    matrix = n.building_blocks.split("## Roles in real jobs")[0]
    assert "No live probe results" in matrix and "echo" not in matrix.split("## Matrix")[1]
    assert row_id("probe", "skills", "load", "echo") not in n.row_ids
    assert row_id("offline", "skills", "load") in n.row_ids
    off = n.building_blocks.split("## Offline (echo) results")[1].split("## Not run")[0]
    assert "worked (offline)" in off
    assert "never run against a live provider" in n.building_blocks.split("## Not run")[1]
    assert any("offline results" in e.reason and e.path == "pb-offline" for e in n.excluded)


def test_mixed_bundle_keeps_echo_out_of_live_provider_columns(judged_live, scan_root):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "mix", [echo("skills", "load"), live("skills", "load", reason="")])
    n = notes_for(scan_root, pub)
    matrix = n.building_blocks.split("## Matrix")[1].split("## Roles")[0]
    assert "prov-a" in matrix and "echo" not in matrix and "(offline)" not in matrix


def test_not_run_is_not_shown_as_tested(judged_live, scan_root):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb", [live("daemon", "start", status="not_run", reason="no daemon in test")])
    n = notes_for(scan_root, pub)
    matrix = n.building_blocks.split("## Matrix")[1].split("## Roles")[0]
    assert "**not run**" in matrix and "worked" not in matrix
    nr = n.building_blocks.split("## Not run")[1]
    assert "no daemon in test" in nr and row_id("notrun", "daemon", "start", "prov-a") in n.row_ids


def test_newest_by_created_at_wins_even_when_names_sort_wrongly(judged_live, scan_root):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "probe-run2", [live("skills", "load", status="failed", reason="old failure")],
                 created_at="2026-12-01T10:00:00Z")
    probe_bundle(scan_root, priv, "probe-run10", [live("skills", "load", reason="")],
                 created_at="2026-12-02T10:00:00Z")  # "probe-run10" < "probe-run2" as strings, yet it is newer
    n = notes_for(scan_root, pub)
    matrix = n.building_blocks.split("## Matrix")[1].split("## Roles")[0]
    assert "`probe-run10`" in matrix and "old failure" not in matrix
    sup = [e for e in n.excluded if "superseded" in e.reason]
    assert [(e.path, e.reason) for e in sup] == [("probe-run2", "superseded by `probe-run10`")]
    assert "superseded by `probe-run10`" in n.building_blocks.split("## Excluded bundles")[1]
    assert "created_at" in matrix


def test_undated_bundles_sort_first_and_are_said_so(judged_live, scan_root):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "zz-undated", [live("skills", "load", status="failed", reason="undated")])
    probe_bundle(scan_root, priv, "aa-dated", [live("skills", "load")], created_at="2026-12-01T10:00:00Z")
    n = notes_for(scan_root, pub)
    matrix = n.building_blocks.split("## Matrix")[1].split("## Roles")[0]
    line = next(ln for ln in matrix.splitlines() if ln.startswith("| skills.load"))
    assert "`aa-dated`" in line and "undated" not in line
    assert "Probe bundles without `created_at` (ordered first): `zz-undated`." in matrix


def test_partial_run_does_not_hide_other_blocks(judged_live, scan_root):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "full", [live("skills", "load"), live("memory", "recall", reason="r")],
                 created_at="2026-12-01T10:00:00Z")
    probe_bundle(scan_root, priv, "only-skills", [live("skills", "load", status="failed", reason="now broken")],
                 created_at="2026-12-02T10:00:00Z")
    n = notes_for(scan_root, pub)
    assert row_id("probe", "memory", "recall", "prov-a") in n.row_ids
    matrix = n.building_blocks.split("## Matrix")[1].split("## Roles")[0]
    assert "`full`" in matrix and "now broken" in matrix  # memory from the older bundle, skills from the newer
    assert [(e.path, e.reason) for e in n.excluded if "superseded" in e.reason] == [
        ("full", "partly superseded by `only-skills`")]


def test_created_at_is_written_and_verify_checks_it(judged_live, scan_root):
    from hallmarked.verify import verify_bundle
    _, pub, priv = judged_live
    good = probe_bundle(scan_root, priv, "ok", [live("skills", "load")], created_at="2026-12-01T10:00:00Z")
    assert verify_bundle(good, pub).ok
    bad = probe_bundle(scan_root, priv, "bad", [live("skills", "load")], created_at="yesterday")
    assert any(f.stage == "probes" and "created_at" in f.detail for f in verify_bundle(bad, pub).failures)


def test_unverifiable_bundle_is_excluded_and_listed(judged_live, scan_root):
    _, pub, priv = judged_live
    good = probe_bundle(scan_root, priv, "good", [live("skills", "load")])
    shutil.copytree(good, scan_root / "tampered")
    f = scan_root / "tampered" / "probes" / "skills.load.prov-a.json"
    f.write_text(f.read_text().replace('"worked"', '"failed"'))
    n = notes_for(scan_root, pub)
    assert [e.path for e in n.excluded if "verify" in e.reason] == ["tampered"]
    assert "`tampered`" in n.building_blocks.split("## Excluded bundles")[1]
    assert "`tampered`" not in n.building_blocks.split("## Excluded bundles")[0]


def test_bundle_signed_by_another_key_is_excluded(judged_live, scan_root):
    from hallmarked.signing import generate_keypair
    _, pub, _ = judged_live
    other_priv, _ = generate_keypair()
    probe_bundle(scan_root, other_priv, "foreign", [live("skills", "load")])
    n = notes_for(scan_root, pub)
    assert [e.path for e in n.excluded] == ["foreign"] and "No live probe results" in n.building_blocks


# -- job bundles -------------------------------------------------------------------------------

def test_offline_job_bundle_is_excluded_and_listed(judged, scan_root):
    root, pub, _ = judged
    shutil.copytree(root, scan_root / "echo-job")
    n = notes_for(scan_root, pub)
    assert [(e.path, e.reason) for e in n.excluded] == [("echo-job", "offline job")]
    assert "No counted real jobs" in n.learned and "`echo-job`" in n.learned.split("## Excluded bundles")[1]


def test_canary_job_bundle_is_excluded_and_listed(fast_canary, scan_root):  # noqa: F811
    can_root, can_pub, _, _ = fast_canary
    shutil.copytree(can_root, scan_root / "canary")
    n = notes_for(scan_root, can_pub)
    assert [e.path for e in n.excluded] == ["canary"] and "No counted real jobs" in n.learned


def test_reliability_row_cites_its_bundle(judged_live, scan_root):
    root, pub, _ = judged_live
    shutil.copytree(root, scan_root / "job1")
    n = notes_for(scan_root, pub)
    rid = row_id("reliability", "model-w1", "code-review@1")
    assert rid in n.row_ids
    line = next(ln for ln in n.learned.splitlines() if f"row:{rid}`" in ln)
    assert "`job1`" in line and "100.0%" in line


def test_memory_fallback_is_shown_instead_of_worked(judged_live, scan_root):
    root, pub, priv = judged_live
    job = read(root, "job.json")
    assert {r["role"] for r in job["memory"].values()} == {"fallback:lessons_file"}  # what the orchestrator wrote
    shutil.copytree(root, scan_root / "job1")
    probe_bundle(scan_root, priv, "pb", [live("memory", "recall", provider="prov-a", reason="")])
    n = notes_for(scan_root, pub)
    matrix = n.building_blocks.split("## Matrix")[1].split("## Roles")[0]
    assert "**fallback:lessons_file** (probe: worked)" in matrix
    assert "**worked**" not in matrix
    assert row_id("role", "memory", "prov-a", "fallback:lessons_file") in n.row_ids


def test_failure_kinds_and_workarounds_come_from_findings_logs(judged_live, scan_root):
    root, pub, priv = judged_live
    bad = {"block": "agent", "operation": "run", "provider": "prov-a", "model": "m", "outcome": "error",
           "exception_type": "TimeoutError", "workaround": None}
    wk = {"block": "memory", "operation": "memory blocks pin", "provider": "prov-b", "model": "m",
          "outcome": "ok", "exception_type": None, "workaround": "pin needs --agent-id"}
    reseal(root, priv, {"findings/w1.json": canonical_json({"lines": [bad, bad, wk]})})
    shutil.copytree(root, scan_root / "job1")
    n = notes_for(scan_root, pub)
    fail = next(ln for ln in n.learned.splitlines() if "TimeoutError" in ln)
    assert "| 2 |" in fail and "`job1`" in fail and "prov-a" in fail
    work = next(ln for ln in n.learned.splitlines() if "pin needs --agent-id" in ln)
    assert "memory.memory blocks pin" in work and "`job1`" in work


# -- determinism and CLI -----------------------------------------------------------------------

def _cli(tmp_path, root, pub, out, *extra):
    return runner.invoke(app, ["notes", "--bundles", str(root), "--public-key", str(key_file(tmp_path, pub)),
                               "--out", str(out), *extra])


def test_output_is_byte_identical_and_has_no_absolute_paths(judged_live, scan_root, tmp_path):
    root, pub, priv = judged_live
    shutil.copytree(root, scan_root / "job1")
    probe_bundle(scan_root, priv, "pb", [live("skills", "load"), live("memory", "recall", reason="r | x"),
                                         echo("skills", "load")])
    o1, o2 = tmp_path / "o1", tmp_path / "o2"
    assert _cli(tmp_path, scan_root, pub, o1).exit_code == 0
    assert _cli(tmp_path, scan_root, pub, o2).exit_code == 0
    for name in ("BUILDING_BLOCKS_TESTED.md", "WHAT_WE_LEARNED.md"):
        a, b = (o1 / name).read_bytes(), (o2 / name).read_bytes()
        assert a == b and a
        assert str(tmp_path).encode() not in a
    assert "r \\| x" in (o1 / "BUILDING_BLOCKS_TESTED.md").read_text()


def test_recommendations_are_appended_verbatim_when_citations_exist(judged_live, scan_root, tmp_path):
    root, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb", [live("skills", "load")])
    out = tmp_path / "out"
    out.mkdir()
    rec = f"# Recs\n\nIntro line.\n\n- Keep skills as is [row:{row_id('probe', 'skills', 'load', 'prov-a')}].\n"
    (out / "WHAT_WE_LEARNED.recommendations.md").write_text(rec)
    r = _cli(tmp_path, scan_root, pub, out)
    assert r.exit_code == 0, r.output
    assert (out / "WHAT_WE_LEARNED.md").read_text().endswith(rec)


def test_missing_row_citation_exits_1_and_writes_nothing(judged_live, scan_root, tmp_path):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb", [live("skills", "load")])
    out = tmp_path / "out"
    out.mkdir()
    (out / "WHAT_WE_LEARNED.recommendations.md").write_text("- Do it [row:probe.nope.nope.prov-a]\n")
    r = _cli(tmp_path, scan_root, pub, out)
    assert r.exit_code == 1 and "probe.nope.nope.prov-a" in r.output
    assert not (out / "WHAT_WE_LEARNED.md").exists() and not (out / "BUILDING_BLOCKS_TESTED.md").exists()


def test_uncited_recommendation_exits_1(judged_live, scan_root, tmp_path):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb", [live("skills", "load")])
    out = tmp_path / "out"
    out.mkdir()
    (out / "WHAT_WE_LEARNED.recommendations.md").write_text("- Do it with no evidence\n")
    assert _cli(tmp_path, scan_root, pub, out).exit_code == 1


def test_check_recommendations_pure():
    ids = {"a.b", "c"}
    assert check_recommendations("header only\n\nplain text [row:<id>]\n", ids) == []
    assert check_recommendations("- x [row:a.b]\n  continued [row:c]\n1. y [row:c]\n", ids) == []
    assert len(check_recommendations("- x [row:zzz]\n- y\n", ids)) == 2


def test_usage_errors_exit_2(judged_live, scan_root, tmp_path):
    _, pub, _ = judged_live
    out = tmp_path / "out"
    assert _cli(tmp_path, tmp_path / "nope", pub, out).exit_code == 2
    assert runner.invoke(app, ["notes", "--bundles", str(scan_root), "--out", str(out)]).exit_code == 2  # no pin
    bad = tmp_path / "bad.pub"
    bad.write_text("not a key")
    assert runner.invoke(app, ["notes", "--bundles", str(scan_root), "--public-key", str(bad),
                               "--out", str(out)]).exit_code == 2
    r = _cli(tmp_path, scan_root, pub, out, "--recommendations", str(tmp_path / "missing.md"))
    assert r.exit_code == 2


def test_committed_recommendations_cite_rows_of_the_committed_evidence():
    from pathlib import Path
    from hallmarked.signing import load_key
    repo = Path(__file__).resolve().parent.parent
    text = (repo / "docs" / "WHAT_WE_LEARNED.recommendations.md").read_text()
    n = build_notes(repo / "evidence", load_key(repo / "keys" / "hallmarked.pub"))
    assert not n.excluded or all(e.path == "probe-offline" for e in n.excluded)
    assert check_recommendations(text, n.row_ids) == []


# -- canary, post and triage bundles -----------------------------------------------------------

def _stub_verify(monkeypatch):
    from hallmarked.verify import VerifyReport
    ok = lambda p, k=None, allow_unpinned=False: VerifyReport(ok=True, failures=[], signature="pinned", rechecked=0)  # noqa: E731
    monkeypatch.setattr("hallmarked.reputation.verify_bundle", ok)
    monkeypatch.setattr("hallmarked.notes.verify_bundle", ok)


def test_live_canary_feeds_the_canary_table_and_offline_canary_is_excluded(fast_canary, scan_root, monkeypatch):  # noqa: F811
    can_root, pub, priv, scores = fast_canary
    shutil.copytree(can_root, scan_root / "canary-offline")
    n = notes_for(scan_root, pub)
    assert [(e.path, e.reason) for e in n.excluded] == [("canary-offline", "offline canary job")]
    assert "No live canary jobs." in n.learned
    # live stand-in (the way test_reputation does it): non-echo providers, verify stubbed
    job = read(can_root, "job.json")
    job["offline"] = False
    for m in [*job["roster"]["workers"], *job["roster"]["judges"]]:
        m["provider"] = "live-stand-in"
    reseal(can_root, priv, {"job.json": canonical_json(job)})
    shutil.rmtree(scan_root / "canary-offline")
    shutil.copytree(can_root, scan_root / "canary-live")
    _stub_verify(monkeypatch)
    n = notes_for(scan_root, pub)
    assert n.excluded == ()
    section = n.learned.split("## Canary results")[1].split("## Top failure kinds")[0]
    for j, sc in scores["judges"].items():
        (rid,) = [r for r in n.row_ids if r.startswith("canary.") and r.endswith(f".{j}.judge")]
        line = next(ln for ln in section.splitlines() if f"row:{rid}`" in ln)
        assert f"| {sc['rejected']} | {sc['calls']} |" in line and "`canary-live`" in line
    assert "live canary" in n.learned.split("## Per-model")[0]


def test_post_record_is_listed_with_an_honest_reason(judged_live, scan_root, monkeypatch):
    _, pub, priv = judged_live
    w = BundleWriter(scan_root / "post-record", {"id": "p", "kind": "post", "checks_version": CHECKS_VERSION})
    w.add_json("post.json", {"repo": "o/r"}, kind="post")
    w.close(priv)
    _stub_verify(monkeypatch)  # the record's own verify stage is covered in test_post
    n = notes_for(scan_root, pub)
    assert [(e.path, e.reason) for e in n.excluded] == [("post-record", "post record, not a review")]
    assert "offline" not in n.building_blocks.split("## Excluded bundles")[1].split("post record")[0].splitlines()[-1]


def test_triage_job_counts_as_a_real_job_under_its_own_rubric(tmp_path, scan_root, monkeypatch):
    from hallmarked.signing import generate_keypair
    _, pub = generate_keypair()
    t = scan_root / "triage-job"
    for rel, obj in {
        "job.json": {"id": "t", "kind": "triage", "rubric": {"name": "issue-triage", "version": 1, "kind": "triage"},
                     "roster": {"workers": [{"id": "w1", "provider": "prov-a", "model": "model-w1"}], "judges": []}},
        "result.json": {"status": "accepted"},
        "checks/w1.attempt1.json": {"findings": [{}], "labels": [{}], "duplicates": [], "fabricated": 1,
                                    "mechanically_acceptable": False}}.items():
        (t / rel).parent.mkdir(parents=True, exist_ok=True)
        (t / rel).write_text(json.dumps(obj))
    _stub_verify(monkeypatch)  # a hand-built directory; a real triage bundle is verified in test_triage
    n = notes_for(scan_root, pub)
    rid = row_id("reliability", "model-w1", "issue-triage@1")
    assert rid in n.row_ids and n.excluded == ()
    line = next(ln for ln in n.learned.splitlines() if f"row:{rid}`" in ln)
    assert "50.0%" in line and "`triage-job`" in line  # fabricated share 1 of 2 items


# -- final-review wave: block-level roles from canary jobs ------------------------------------

def _with_live_canary(monkeypatch, scan_root, route):
    """A scan whose canary_facts holds one live canary job.json (blocks.tasks = route). The notes
    scanner only reads job.json for roles, so the bundle itself is a directory with that file."""
    import hallmarked.notes as notes_mod
    from hallmarked.reputation import BundleFacts
    d = scan_root / "canary1"
    d.mkdir()
    (d / "job.json").write_text(json.dumps({"blocks": {"skills": "used", "memory": "fallback:lessons_file",
                                                       "tasks": route}}))
    real = notes_mod.scan

    def fake_scan(root, public_raw):
        sc = real(root, public_raw)
        sc.canary_facts.append(BundleFacts(path="canary1", counted=False, skip_reason="canary"))
        return sc

    monkeypatch.setattr(notes_mod, "scan", fake_scan)


def test_canary_block_roles_are_listed_and_overlay_every_provider_cell(judged_live, scan_root, monkeypatch):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb", [live("tasks", "schedule", provider="prov-a"),
                                         live("tasks", "schedule", provider="prov-b")])
    _with_live_canary(monkeypatch, scan_root, "fallback:crontab")
    n = notes_for(scan_root, pub)
    matrix = n.building_blocks.split("## Matrix")[1].split("## Roles in real jobs")[0]
    assert matrix.count("**fallback:crontab** (probe: worked)") == 2
    canary_sec = n.building_blocks.split("## Roles in canary jobs")[1].split("\n## ")[0]
    assert "fallback:crontab" in canary_sec and "`canary1`" in canary_sec
    assert row_id("canary_role", "tasks", "-", "fallback:crontab") in n.row_ids
    again = notes_for(scan_root, pub)
    assert again.building_blocks == n.building_blocks and again.learned == n.learned


def test_openminion_cron_route_does_not_overlay(judged_live, scan_root, monkeypatch):
    _, pub, priv = judged_live
    probe_bundle(scan_root, priv, "pb", [live("tasks", "schedule", provider="prov-a")])
    _with_live_canary(monkeypatch, scan_root, "openminion_cron")
    matrix = notes_for(scan_root, pub).building_blocks.split("## Matrix")[1].split("## Roles in real jobs")[0]
    assert "**worked**" in matrix and "fallback" not in matrix

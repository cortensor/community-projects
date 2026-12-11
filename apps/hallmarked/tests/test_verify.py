import os

from conftest import build_bundle, force_status, review_with

from hallmarked.verify import verify_bundle, verify_deep


def stages(rep): return [f.stage for f in rep.failures]


def test_clean_bundle_verifies(closed_bundle):
    root, pub, _ = closed_bundle
    rep = verify_bundle(root, pub)
    assert rep.ok and rep.failures == [] and rep.signature == "pinned" and rep.rechecked == 1


def test_no_pinned_key_fails_by_default(closed_bundle):
    rep = verify_bundle(closed_bundle[0])
    assert not rep.ok and stages(rep) == ["signature"]
    assert verify_bundle(closed_bundle[0], allow_unpinned=True).signature == "self_attested"


def test_one_byte_change_in_review_is_named(closed_bundle):
    root, pub, _ = closed_bundle; p = root / "reviews/w1.attempt1.json"
    b = bytearray(p.read_bytes()); b[10] ^= 1; p.write_bytes(bytes(b))
    rep = verify_bundle(root, pub)
    assert not rep.ok and rep.failures[0].record == "reviews/w1.attempt1.json"


def test_swapped_reviews_detected(two_worker_bundle):
    root, pub, _ = two_worker_bundle
    a, b = root / "reviews/w1.attempt1.json", root / "reviews/w2.attempt1.json"
    ta, tb = a.read_bytes(), b.read_bytes(); a.write_bytes(tb); b.write_bytes(ta)
    assert not verify_bundle(root, pub).ok


def test_deleted_ledger_line_detected(closed_bundle):
    root, pub, _ = closed_bundle; p = root / "ledger.jsonl"
    lines = p.read_text().splitlines(); del lines[2]; p.write_text("\n".join(lines) + "\n")
    assert "ledger" in stages(verify_bundle(root, pub))


def test_edited_verdict_in_check_file_detected(closed_bundle):
    root, pub, _ = closed_bundle; p = root / "checks/w1.attempt1.json"
    p.write_text(p.read_text().replace('"upheld"', '"fabricated"'))
    assert not verify_bundle(root, pub).ok


def test_extra_file_detected(closed_bundle):
    root, pub, _ = closed_bundle; (root / "reviews/w9.attempt1.json").write_text("{}")
    assert "manifest" in stages(verify_bundle(root, pub))


def test_full_rewrite_resigned_with_other_key_fails_pinned(tmp_path, snap, rubric, closed_bundle):
    _, pub, _ = closed_bundle
    forged_root, _, _ = build_bundle(tmp_path / "forged", snap, rubric,
                                     review_json=review_with(claim="altered claim"))   # fresh key inside
    rep = verify_bundle(forged_root, pub)
    assert stages(rep) == ["signature"]


def test_consistent_but_wrong_check_fails_recheck(tmp_path, snap, rubric):
    # a bundle written honestly except that the stored check says "upheld" for an invented quote
    root, pub, _ = build_bundle(tmp_path / "b", snap, rubric,
                                review_json=review_with(quote="value = fetch_remote_total()"),
                                override_check=lambda rc: force_status(rc, "upheld"))
    rep = verify_bundle(root, pub)
    assert stages(rep) == ["recheck"] and rep.failures[0].record == "checks/w1.attempt1.json"


def test_unknown_checks_version_fails(tmp_path, snap, rubric):
    root, pub, _ = build_bundle(tmp_path / "b", snap, rubric, checks_version="99")
    assert "recheck" in stages(verify_bundle(root, pub))


def test_schema_invalid_review_bundle_verifies(tmp_path, snap, rubric):
    root, pub, _ = build_bundle(tmp_path / "b", snap, rubric, review_json="not json")
    assert verify_bundle(root, pub).ok


def test_deep_verify_matches_repo(closed_bundle, snap):
    assert verify_deep(closed_bundle[0], snap.repo_dir) == []


# -- extra robustness tests --------------------------------------------------

def test_unknown_checks_version_skips_rerun(tmp_path, snap, rubric):
    root, pub, _ = build_bundle(tmp_path / "b", snap, rubric, checks_version="99")
    rep = verify_bundle(root, pub)
    assert [(f.stage, f.record) for f in rep.failures] == [("recheck", "job.json")]
    assert rep.rechecked == 0


def test_unpinned_unsigned_bundle(tmp_path, snap, rubric, closed_bundle):
    from hallmarked.bundle import BundleWriter

    root = tmp_path / "unsigned"
    w = BundleWriter(root, {"id": "j", "checks_version": "1", "rubric": rubric.model_dump()})
    w.add_snapshot(snap)
    w.close()
    rep = verify_bundle(root, allow_unpinned=True)
    assert rep.ok and rep.signature == "unsigned" and rep.rechecked == 0
    rep = verify_bundle(root, closed_bundle[1])
    assert stages(rep) == ["signature"] and rep.signature == "pinned"


def test_bad_embedded_signature_fails_unpinned(closed_bundle):
    import json

    root, pub, _ = closed_bundle; m = root / "manifest.json"
    data = json.loads(m.read_text()); data["signature"] = "AAAA" + data["signature"][4:]
    m.write_text(json.dumps(data))
    rep = verify_bundle(root, allow_unpinned=True)
    assert stages(rep) == ["signature"]


def test_two_worker_bundle_verifies(two_worker_bundle):
    root, pub, _ = two_worker_bundle
    rep = verify_bundle(root, pub)
    assert rep.ok and rep.rechecked == 2


def test_missing_files_never_raise(closed_bundle):
    root, pub, _ = closed_bundle
    for name in ("manifest.json", "job.json", "ledger.jsonl"):
        (root / name).unlink()
        rep = verify_bundle(root, pub)
        assert not rep.ok
    assert {"manifest", "ledger", "signature", "recheck"} <= set(stages(rep))


def test_garbage_files_never_raise(closed_bundle):
    root, pub, _ = closed_bundle
    for name in ("manifest.json", "job.json", "ledger.jsonl", "snapshot/meta.json",
                 "reviews/w1.attempt1.json"):
        (root / name).write_bytes(b"\xff\xfe not json")
    rep = verify_bundle(root, pub)
    assert not rep.ok
    assert {"manifest", "ledger", "signature", "recheck"} <= set(stages(rep))


def test_check_without_review_and_review_without_check(closed_bundle):
    root, pub, _ = closed_bundle
    (root / "reviews/w1.attempt1.json").rename(root / "reviews/w5.attempt1.json")
    rep = verify_bundle(root, pub)
    rec = [(f.record) for f in rep.failures if f.stage == "recheck"]
    assert rec == ["checks/w1.attempt1.json", "checks/w5.attempt1.json"]


def test_symlink_in_bundle_is_manifest_failure(closed_bundle, tmp_path):
    root, pub, _ = closed_bundle
    outside = tmp_path / "outside.txt"; outside.write_text("secret\n")
    os.symlink(outside, root / "reviews" / "link.json")
    rep = verify_bundle(root, pub)
    assert any(f.stage == "manifest" and f.record == "reviews/link.json" for f in rep.failures)
    assert "secret" not in "".join(f.detail for f in rep.failures)


def test_deep_verify_detects_edited_stored_file(closed_bundle, snap):
    root = closed_bundle[0]
    p = root / "snapshot/files/a.py"
    p.write_text(p.read_text().replace("compute_total", "compute_totals"))
    fails = verify_deep(root, snap.repo_dir)
    assert [(f.stage, f.record) for f in fails] == [("deep", "snapshot/files/a.py")]


def test_deep_verify_detects_tree_ident_diff_changes(closed_bundle, snap):
    import gzip
    root = closed_bundle[0]
    (root / "snapshot/tree.txt").write_text("a.py\n")
    (root / "snapshot/identifiers.txt.gz").write_bytes(gzip.compress(b"x\n"))
    (root / "snapshot/pr.diff").write_text("diff\n")
    recs = [f.record for f in verify_deep(root, snap.repo_dir)]
    assert {"snapshot/tree.txt", "snapshot/identifiers.txt.gz", "snapshot/pr.diff"} <= set(recs)


def test_deep_verify_git_error_is_failure(closed_bundle, tmp_path):
    fails = verify_deep(closed_bundle[0], tmp_path / "no-such-repo")
    assert fails and all(f.stage == "deep" for f in fails)


def test_no_issues_with_findings_review_is_sealed_checked_and_verifies(tmp_path, snap, rubric):
    import json
    raw = json.dumps({"summary": "s", "no_issues_found": True, "findings": [
        {"file": "a.py", "line_start": 2, "line_end": 2, "quote": "value = compute_total()",
         "claim": "c", "severity": "nit"}]})
    root, pub, _ = build_bundle(tmp_path / "ni", snap, rubric, review_json=raw)
    rep = verify_bundle(root, pub)
    assert rep.ok, rep.failures
    chk = json.loads((root / "checks/w1.attempt1.json").read_text())
    assert chk["schema_valid"] is False and "no_issues_found" in chk["schema_error"]


def test_manifest_with_escaping_keys_fails_manifest_and_reads_nothing_outside(closed_bundle, tmp_path):
    import json
    root, pub, _ = closed_bundle
    outside = tmp_path / "x"; outside.write_text("secret")
    m = root / "manifest.json"; data = json.loads(m.read_text())
    data["files"]["../x"] = "0" * 64
    data["files"][str(outside)] = "0" * 64
    m.write_text(json.dumps(data))
    rep = verify_bundle(root, pub)
    assert "manifest" in stages(rep) and not rep.ok
    assert outside.read_text() == "secret"
    details = " ".join(f.detail for f in rep.failures if f.stage == "manifest")
    assert "../x" in " ".join(f.record for f in rep.failures)


def test_pinned_verify_fails_when_embedded_key_differs(closed_bundle):
    import base64
    import json
    from hallmarked.signing import generate_keypair
    root, pub, _ = closed_bundle
    m = root / "manifest.json"; data = json.loads(m.read_text())
    data["public_key"] = base64.b64encode(generate_keypair()[1]).decode("ascii")
    m.write_text(json.dumps(data))
    rep = verify_bundle(root, pub)
    assert stages(rep) == ["signature"]
    assert "embedded public_key differs" in rep.failures[0].detail

import base64
import json
import os
import stat

import pytest
from conftest import BASE, HEAD, finding

from hallmarked.bundle import BundleSnapshot, BundleWriter
from hallmarked.canon import canonical_json, sha256_file, sha256_hex
from hallmarked.checks import check_review
from hallmarked.ledger import check_chain, read_ledger
from hallmarked.models import ReviewCheck, parse_review
from hallmarked.signing import generate_keypair, load_key, sign, verify_signature, write_keypair
from hallmarked.snapshot import GitSnapshot, is_safe_path

JOB = {"id": "j", "checks_version": "1"}


def test_sign_and_verify_roundtrip():
    priv, pub = generate_keypair(); sig = sign(priv, b"m")
    assert verify_signature(pub, b"m", sig) and not verify_signature(pub, b"x", sig)
    assert not verify_signature(b"short", b"m", sig)


def test_keypair_files(tmp_path):
    key, pub = write_keypair(tmp_path)
    assert stat.S_IMODE(os.stat(key).st_mode) == 0o600
    assert len(load_key(key)) == 32 and len(load_key(pub)) == 32
    assert len(base64.b64decode(key.read_text().strip())) == 32
    assert verify_signature(load_key(pub), b"m", sign(load_key(key), b"m"))
    before = key.read_bytes()
    with pytest.raises(FileExistsError):
        write_keypair(tmp_path)
    assert key.read_bytes() == before


def test_bundle_layout(closed_bundle):
    root, _, _ = closed_bundle
    for rel in ["job.json", "ledger.jsonl", "snapshot/meta.json", "snapshot/pr.diff", "snapshot/tree.txt",
                "snapshot/identifiers.txt.gz", "snapshot/files/a.py",
                "reviews/w1.attempt1.json", "checks/w1.attempt1.json", "manifest.json"]:
        assert (root / rel).is_file(), rel


def test_manifest_lists_every_file_but_itself(closed_bundle):
    root, pub, _ = closed_bundle
    m = json.loads((root / "manifest.json").read_text())
    on_disk = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} - {"manifest.json"}
    assert set(m["files"]) == on_disk and m["signature"] and m["public_key"]
    for rel, digest in m["files"].items():
        assert sha256_file(root / rel) == digest
    recs = read_ledger(root / "ledger.jsonl")
    assert m["ledger_head"] == recs[-1]["hash"] and not check_chain(recs)
    assert m["root_hash"] == sha256_hex(canonical_json({"files": m["files"], "ledger_head": m["ledger_head"]}))
    assert base64.b64decode(m["public_key"]) == pub
    assert verify_signature(pub, m["root_hash"].encode(), base64.b64decode(m["signature"]))


def test_every_file_has_one_ledger_record(closed_bundle):
    root, _, _ = closed_bundle
    m = json.loads((root / "manifest.json").read_text())
    recs = read_ledger(root / "ledger.jsonl")
    by_path = {}
    for r in recs:
        if r["path"] is not None:
            assert r["path"] not in by_path
            by_path[r["path"]] = r
    assert set(by_path) == set(m["files"]) - {"ledger.jsonl"}
    for rel, r in by_path.items():
        assert r["sha256"] == m["files"][rel]
    assert recs[0]["kind"] == "job_opened" and by_path["job.json"] is recs[0] or recs[0]["path"] == "job.json"
    assert by_path["reviews/w1.attempt1.json"]["kind"] == "review_sealed"
    assert by_path["checks/w1.attempt1.json"]["kind"] == "check_recorded"
    assert by_path["snapshot/files/a.py"]["kind"] == "snapshot_file"


def test_review_is_sealed_before_check_in_ledger(closed_bundle):
    kinds = [r["kind"] for r in read_ledger(closed_bundle[0] / "ledger.jsonl")]
    assert kinds.index("review_sealed") < kinds.index("check_recorded")


def test_check_without_sealed_review_raises(tmp_path, snap, rubric):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1"}); w.add_snapshot(snap)
    with pytest.raises(ValueError):
        w.add_check("w1", 1, check_review("{}", snap, rubric), None, snap)


def test_bad_worker_name_raises(tmp_path, snap):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1"})
    with pytest.raises(ValueError): w.seal_review("../w", 1, "{}")


def test_job_requires_checks_version(tmp_path):
    with pytest.raises(ValueError):
        BundleWriter(tmp_path / "b", {"id": "j"})


def test_existing_root_is_refused(closed_bundle):
    with pytest.raises(FileExistsError):
        BundleWriter(closed_bundle[0], {"id": "j", "checks_version": "1"})


def test_writer_is_unusable_after_close(tmp_path, snap):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1"}); w.add_snapshot(snap); w.close()
    with pytest.raises(RuntimeError): w.seal_review("w1", 1, "{}")
    with pytest.raises(RuntimeError): w.close()
    with pytest.raises(RuntimeError): w.add_json("x.json", {}, "k")


def test_unsigned_close(tmp_path, snap):
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap); root_hash = w.close()
    m = json.loads((tmp_path / "b/manifest.json").read_text())
    assert m["signature"] is None and m["public_key"] is None and m["root_hash"] == root_hash


def test_identifiers_gz_is_deterministic(tmp_path, snap):
    a = BundleWriter(tmp_path / "a", {"id": "j", "checks_version": "1"}); a.add_snapshot(snap)
    b = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1"}); b.add_snapshot(snap)
    assert sha256_file(tmp_path / "a/snapshot/identifiers.txt.gz") == sha256_file(tmp_path / "b/snapshot/identifiers.txt.gz")


def test_bundle_snapshot_matches_git_snapshot(closed_bundle, snap):
    bs = BundleSnapshot(closed_bundle[0])
    assert (bs.base_sha, bs.head_sha, bs.diff, bs.tree(), bs.identifiers(), bs.changed()) == \
           (snap.base_sha, snap.head_sha, snap.diff, snap.tree(), snap.identifiers(), snap.changed())
    assert bs.read_lines("a.py") == snap.read_lines("a.py") and bs.read_lines("nope.py") is None
    assert bs.read_lines("../x") is None
    with pytest.raises(LookupError):
        bs.read_lines("keep.py")


def test_raw_review_stored_exactly(tmp_path, snap):
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap)
    raw = "line1\r\nline2\né"
    digest = w.seal_review("w1", 1, raw)
    data = (tmp_path / "b/reviews/w1.attempt1.json").read_bytes()
    assert data == raw.encode("utf-8") and digest == sha256_hex(data)


def test_schema_invalid_review_still_bundles(tmp_path, snap, rubric):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1"}); w.add_snapshot(snap)
    w.seal_review("w1", 1, "not json"); w.add_check("w1", 1, check_review("not json", snap, rubric), None, snap)
    assert len(w.close()) == 64


def _raw(*findings):
    return json.dumps({"summary": "s", "no_issues_found": False,
                       "findings": [f.model_dump(mode="json") for f in findings]})


def test_offline_recheck_equals_stored_check(tmp_path, make_repo, rubric):
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    good_patch = ("--- a/a.py\n+++ b/a.py\n@@ -1,3 +1,3 @@\n def f():\n"
                  "-    value = compute_total()\n+    value = compute_total() or 0\n     return value\n")
    bad_patch = "--- a/keep.py\n+++ b/keep.py\n@@ -1 +1 @@\n-NOPE = 1\n+KEEP = 2\n"
    findings = [
        finding(),
        finding(line_start=1, line_end=1),                                   # misplaced
        finding(file="keep.py", quote="KEEP = 1", line_start=1, line_end=1, symbols=[],
                outside_diff=True, suggested_patch=bad_patch),
        finding(file="crlf.txt", quote="second line", line_start=2, line_end=2, symbols=[], outside_diff=True),
        finding(file="blob.bin", quote="xx", symbols=[], line_start=1, line_end=1),
        finding(file="../../etc/passwd"), finding(file="missing.py"),
        finding(suggested_patch=good_patch),
    ]
    raw = _raw(*findings)
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1", "rubric": rubric.model_dump()})
    w.add_snapshot(snap); w.seal_review("w1", 1, raw)
    review, _ = parse_review(raw)
    stored = check_review(raw, snap, rubric)
    w.add_check("w1", 1, stored, review, snap)
    w.close()
    root = tmp_path / "b"
    bs = BundleSnapshot(root)
    again = check_review(raw, bs, rubric)
    assert again == stored == ReviewCheck.model_validate_json((root / "checks/w1.attempt1.json").read_bytes())
    assert bs.patch_applies(good_patch) is snap.patch_applies(good_patch) is True
    assert bs.patch_applies(bad_patch) is snap.patch_applies(bad_patch) is False
    assert not bs.patch_applies("--- a/../x\n+++ b/../x\n@@ -0,0 +1 @@\n+x\n")
    # each file stored once, only safe in-tree paths
    files = sorted(p.relative_to(root / "snapshot/files").as_posix()
                   for p in (root / "snapshot/files").rglob("*") if p.is_file())
    assert files == ["a.py", "blob.bin", "crlf.txt", "keep.py"]


def test_file_stored_once_across_attempts(tmp_path, snap, rubric):
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap)
    raw = _raw(finding())
    for attempt in (1, 2):
        w.seal_review("w1", attempt, raw)
        w.add_check("w1", attempt, check_review(raw, snap, rubric), parse_review(raw)[0], snap)
    w.close()
    recs = [r for r in read_ledger(tmp_path / "b/ledger.jsonl") if r["path"] == "snapshot/files/a.py"]
    assert len(recs) == 1


def test_add_json(tmp_path, snap):
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap)
    w.add_json("extra/x.json", {"k": 1}, "thing")
    with pytest.raises(ValueError): w.add_json("../x.json", {}, "thing")
    with pytest.raises(ValueError): w.add_json("manifest.json", {}, "thing")
    with pytest.raises(ValueError): w.add_json("extra/x.json", {}, "thing")
    w.close()
    rec = [r for r in read_ledger(tmp_path / "b/ledger.jsonl") if r["path"] == "extra/x.json"]
    assert len(rec) == 1 and rec[0]["kind"] == "record_added"
    assert json.loads((tmp_path / "b/extra/x.json").read_text()) == {"k": 1}


def test_patch_check_parity_crlf_and_garbage(tmp_path, make_repo, rubric):
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    lf_patch = "--- a/crlf.txt\n+++ b/crlf.txt\n@@ -1,2 +1,2 @@\n first line\n-second line\n+2nd line\n"
    raw = _raw(finding(file="crlf.txt", quote="second line", line_start=2, line_end=2,
                       symbols=[], outside_diff=True, suggested_patch=lf_patch))
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap); w.seal_review("w1", 1, raw)
    w.add_check("w1", 1, check_review(raw, snap, rubric), parse_review(raw)[0], snap); w.close()
    bs = BundleSnapshot(tmp_path / "b")
    assert snap.patch_applies(lf_patch) is bs.patch_applies(lf_patch) is True
    for junk in ("", "garbage\x00\xff", "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n+y\n"):
        assert snap.patch_applies(junk) is bs.patch_applies(junk) is False


def test_unsafe_tree_paths_do_not_corrupt_tree_txt(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, {**HEAD, "x\ny": "z\n"})
    snap = GitSnapshot(repo, base, head)
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap); w.close()
    assert not any(not is_safe_path(p) for p in BundleSnapshot(tmp_path / "b").tree())


def test_gitlink_finding_is_fabricated_and_recheck_reproduces(tmp_path, make_repo, rubric):
    import subprocess
    repo, base, head = make_repo(BASE, HEAD)
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    run("update-index", "--add", "--cacheinfo", f"160000,{head},sub")
    run("commit", "-q", "-m", "gitlink")
    snap = GitSnapshot(repo, base, run("rev-parse", "HEAD").stdout.decode().strip())
    raw = _raw(finding(file="sub", symbols=[]), finding())
    stored = check_review(raw, snap, rubric)
    assert stored.findings[0].status.value == "fabricated"
    assert stored.findings[0].outcomes[-1].name == "file_exists"
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap); w.seal_review("w1", 1, raw)
    w.add_check("w1", 1, stored, parse_review(raw)[0], snap); w.close()
    assert check_review(raw, BundleSnapshot(tmp_path / "b"), rubric) == stored


def test_valid_check_without_review_raises(tmp_path, snap, rubric):
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap)
    raw = _raw(finding()); w.seal_review("w1", 1, raw)
    with pytest.raises(ValueError):
        w.add_check("w1", 1, check_review(raw, snap, rubric), None, snap)


def test_bundle_snapshot_refuses_symlinked_directory_escape(closed_bundle, tmp_path):
    import shutil
    root, _, _ = closed_bundle
    outside = tmp_path / "outside"; outside.mkdir()
    (outside / "a.py").write_text("SECRET = 1\n")
    shutil.rmtree(root / "snapshot/files")
    (root / "snapshot/files").symlink_to(outside, target_is_directory=True)
    bs = BundleSnapshot(root)
    with pytest.raises(LookupError):
        bs.read_lines("a.py")
    patch = "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-SECRET = 1\n+SECRET = 2\n"
    assert bs.patch_applies(patch) is False


@pytest.mark.parametrize("rel", [
    "./x.json", "a//b.json", "a/./b.json", "a/b/", "", "/abs.json", "a\\b.json", "a/../b.json",
    "snapshot/x.json", "reviews/x.json", "checks/x.json", "job.json", "ledger.jsonl", "manifest.json",
])
def test_add_json_rejects_unnormalised_or_owned_paths(tmp_path, snap, rel):
    w = BundleWriter(tmp_path / "b", JOB); w.add_snapshot(snap)
    with pytest.raises(ValueError):
        w.add_json(rel, {}, "thing")


def test_nonunique_quote_bundle_verifies(tmp_path, make_repo, rubric):
    from conftest import build_bundle, review_with
    from hallmarked.verify import verify_bundle
    repo, base, head = make_repo({"d.py": "def first():\n    pass\n"},
                                 {"d.py": "def first():\n    x = 1\n    return None\n\n\ndef second():\n    y = 2\n    return None\n"})
    snap = GitSnapshot(repo, base, head)
    raw = review_with(file="d.py", quote="return None", symbols=[], line_start=1, line_end=1)
    assert check_review(raw, snap, rubric).findings[0].status.value == "unsupported"
    root, pub, _ = build_bundle(tmp_path / "nb", snap, rubric, review_json=raw)
    assert verify_bundle(root, pub).ok is True

import json
from pathlib import Path

from typer.testing import CliRunner

from conftest import BASE, HEAD, RUBRIC_DIR, review_with
from hallmarked.cli import app

runner = CliRunner()


def _keygen(tmp_path):
    r = runner.invoke(app, ["keygen", "--out", str(tmp_path / "keys")])
    assert r.exit_code == 0
    return tmp_path / "keys" / "hallmarked.key", tmp_path / "keys" / "hallmarked.pub"


def _check(tmp_path, repo, base, head, text=None, key=None, out=None, name="review.json"):
    review = tmp_path / name
    review.write_text(review_with() if text is None else text)
    out = out or tmp_path / "evidence" / "job1"
    args = ["check", "--repo", str(repo), "--base", base, "--head", head, "--review", str(review),
            "--rubric", str(RUBRIC_DIR), "--out", str(out)]
    if key is not None:
        args += ["--key", str(key)]
    return runner.invoke(app, args), out


def _signed(tmp_path, make_repo, text=None):
    repo, base, head = make_repo(BASE, HEAD)
    key, pub = _keygen(tmp_path)
    r, out = _check(tmp_path, repo, base, head, text=text, key=key)
    return r, out, pub, (repo, base, head)


def test_keygen_check_verify_roundtrip(tmp_path, make_repo):
    r, out, pub, _ = _signed(tmp_path, make_repo)
    assert r.exit_code == 0 and "upheld" in r.stdout
    job = json.loads((out / "job.json").read_text())
    assert job["id"] == "job1" and job["checks_version"] == "1"
    assert job["target"]["base"] and job["rubric_hash"]
    v = runner.invoke(app, ["verify", str(out), "--public-key", str(pub)])
    assert v.exit_code == 0 and "OK" in v.stdout


def test_check_exit_code_1_on_fabricated(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    r, out = _check(tmp_path, repo, base, head, text=review_with(quote="value = fetch_remote_total()"))
    assert r.exit_code == 1
    assert "fabricated" in r.stdout and "quote_matches" in r.stdout
    assert (out / "manifest.json").exists()


def test_check_prints_corrected_lines_for_misplaced(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    r, _ = _check(tmp_path, repo, base, head, text=review_with(line_start=3, line_end=3))
    assert r.exit_code == 0 and "misplaced" in r.stdout and "2-2 (stated 3-3)" in r.stdout


def test_check_schema_invalid_review_closes_bundle(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    r, out = _check(tmp_path, repo, base, head, text="not json at all")
    assert r.exit_code == 1 and "schema" in r.stdout.lower()
    v = runner.invoke(app, ["verify", str(out), "--allow-unpinned"])
    assert v.exit_code == 0


def test_check_non_utf8_review_exit_2(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    review = tmp_path / "bad.json"
    review.write_bytes(b"\xff\xfe\x00{")
    out = tmp_path / "ev" / "j"
    r = runner.invoke(app, ["check", "--repo", str(repo), "--base", base, "--head", head,
                            "--review", str(review), "--rubric", str(RUBRIC_DIR), "--out", str(out)])
    assert r.exit_code == 2 and "UTF-8" in r.output
    assert not out.exists()


def test_check_bad_rev_and_existing_out_exit_2(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    r, _ = _check(tmp_path, repo, "nonexistent-rev", head)
    assert r.exit_code == 2 and not isinstance(r.exception, (KeyError, AttributeError))
    r, out = _check(tmp_path, repo, base, head, out=tmp_path / "e1")
    assert r.exit_code == 0
    r, _ = _check(tmp_path, repo, base, head, out=out)
    assert r.exit_code == 2 and "exists" in r.output


def test_verify_fails_and_names_record_after_tamper(tmp_path, make_repo):
    r, out, pub, _ = _signed(tmp_path, make_repo)
    target = out / "reviews" / "w1.attempt1.json"
    data = bytearray(target.read_bytes())
    data[10] ^= 0x01
    target.write_bytes(bytes(data))
    v = runner.invoke(app, ["verify", str(out), "--public-key", str(pub)])
    assert v.exit_code == 1 and "reviews/w1.attempt1.json" in v.stdout


def test_verify_without_key_fails_unless_allowed(tmp_path, make_repo):
    r, out, pub, _ = _signed(tmp_path, make_repo)
    assert runner.invoke(app, ["verify", str(out)]).exit_code == 1
    ok = runner.invoke(app, ["verify", str(out), "--allow-unpinned"])
    assert ok.exit_code == 0 and "OK" in ok.stdout


def test_verify_json_output(tmp_path, make_repo):
    r, out, pub, _ = _signed(tmp_path, make_repo)
    v = runner.invoke(app, ["verify", str(out), "--public-key", str(pub), "--json"])
    data = json.loads(v.stdout)
    assert v.exit_code == 0 and data["ok"] is True and data["signature"] == "pinned"


def test_deep_requires_repo(tmp_path, make_repo):
    r, out, pub, _ = _signed(tmp_path, make_repo)
    v = runner.invoke(app, ["verify", str(out), "--allow-unpinned", "--deep"])
    assert v.exit_code == 2


def test_deep_with_repo_ok_and_detects_mismatch(tmp_path, make_repo):
    r, out, pub, (repo, base, head) = _signed(tmp_path, make_repo)
    v = runner.invoke(app, ["verify", str(out), "--public-key", str(pub), "--deep", "--repo", str(repo)])
    assert v.exit_code == 0 and "OK" in v.stdout
    empty = tmp_path / "empty"
    empty.mkdir()
    v = runner.invoke(app, ["verify", str(out), "--public-key", str(pub), "--deep", "--repo", str(empty), "--json"])
    data = json.loads(v.stdout)
    assert v.exit_code == 1 and data["ok"] is False and any(f["stage"] == "deep" for f in data["failures"])


def test_verify_unreadable_public_key_exit_2(tmp_path, make_repo):
    r, out, pub, _ = _signed(tmp_path, make_repo)
    v = runner.invoke(app, ["verify", str(out), "--public-key", str(tmp_path / "missing.pub")])
    assert v.exit_code == 2


def test_keygen_does_not_overwrite(tmp_path):
    _keygen(tmp_path)
    r = runner.invoke(app, ["keygen", "--out", str(tmp_path / "keys")])
    assert r.exit_code == 2


def test_help_works():
    assert runner.invoke(app, ["--help"]).exit_code == 0
    for cmd in ("keygen", "check", "verify"):
        assert runner.invoke(app, [cmd, "--help"]).exit_code == 0


def test_check_malformed_key_exit_2_and_no_bundle(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    bad = tmp_path / "bad.key"
    bad.write_text("not a key\n")
    r, out = _check(tmp_path, repo, base, head, key=bad)
    assert r.exit_code == 2 and not out.exists()

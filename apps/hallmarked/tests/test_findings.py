import json

import pytest

from hallmarked.findings import FindingsLog, note_workaround, scrub

FIELDS = {"ts", "block", "operation", "provider", "model", "openminion_version",
          "outcome", "exception_type", "message", "duration_ms", "tokens",
          "run_id", "workaround"}


def lines(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


def test_ok_call_writes_one_line_with_all_fields(tmp_path):
    path = tmp_path / "deep" / "findings.jsonl"
    log = FindingsLog(path)
    with log.call("review", "run_turn", "echo", "echo-1"):
        pass
    (rec,) = lines(path)
    assert set(rec) == FIELDS
    assert rec["outcome"] == "ok" and rec["exception_type"] is None
    assert (rec["block"], rec["operation"], rec["provider"], rec["model"]) == (
        "review", "run_turn", "echo", "echo-1")
    assert isinstance(rec["duration_ms"], int) and rec["ts"].endswith("+00:00")
    assert rec["tokens"] is None and rec["run_id"] is None and rec["workaround"] is None


def test_exception_is_recorded_scrubbed_and_reraised(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_API_KEY", "abc123secretvalue")
    log = FindingsLog(tmp_path / "f.jsonl")
    err = RuntimeError("boom abc123secretvalue sk-proj-AbCdEf1234567890")
    with pytest.raises(RuntimeError) as info:
        with log.call("b", "op", "p", "m"):
            raise err
    assert info.value is err
    (rec,) = lines(tmp_path / "f.jsonl")
    assert rec["outcome"] == "error" and rec["exception_type"] == "RuntimeError"
    assert "abc123secretvalue" not in rec["message"] and "sk-proj-" not in rec["message"]


def test_key_shaped_secret_in_caller_message_is_masked(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl")
    with log.call("b", "op", "p", "m") as rec:
        rec["message"] = "Authorization: Bearer xyz.abc"
    (out,) = lines(tmp_path / "f.jsonl")
    assert "xyz.abc" not in out["message"]


def test_run_id_tokens_and_workaround_appear(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl")
    with log.call("b", "op", "p", "m") as rec:
        rec["run_id"] = "r-1"
        rec["tokens"] = {"in": 3, "out": 4}
        note_workaround(rec, "strip console prefix")
    with log.call("b", "op2", "p", "m"):
        pass
    first, second = lines(tmp_path / "f.jsonl")
    assert first["run_id"] == "r-1" and first["tokens"] == {"in": 3, "out": 4}
    assert first["workaround"] == "strip console prefix" and second["workaround"] is None


def test_scrub_plain_text_unchanged():
    assert scrub("hello") == "hello"


def test_log_failure_does_not_mask_real_exception(tmp_path, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    log = FindingsLog(blocker / "sub" / "f.jsonl")
    with pytest.raises(RuntimeError, match="real"):
        with log.call("b", "op", "p", "m"):
            raise RuntimeError("real")
    assert "findings" in capsys.readouterr().err.lower()


def test_log_failure_does_not_fail_ok_call(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    log = FindingsLog(blocker / "sub" / "f.jsonl")
    with log.call("b", "op", "p", "m") as rec:
        rec["tokens"] = {"in": 1}


def test_unserialisable_tokens_do_not_fail_call(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl")
    with log.call("b", "op", "p", "m") as rec:
        rec["tokens"] = {1, 2}
        rec["run_id"] = float("nan")


def test_every_string_leaf_is_scrubbed(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_API_KEY", "abc123secretvalue")
    log = FindingsLog(tmp_path / "f.jsonl")
    with log.call("b", "op", "p", "m") as rec:
        rec["tokens"] = {"note": ["x abc123secretvalue"]}
        rec["workaround"] = "Bearer xyz.abc"
        rec["run_id"] = "sk-proj-AbCdEf1234567890"
    text = (tmp_path / "f.jsonl").read_text()
    for s in ("abc123secretvalue", "xyz.abc", "sk-proj-"):
        assert s not in text


def test_config_secrets_masked_in_every_leaf(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl", secrets=["cfg-key-1", "ab"])
    with log.call("b", "op", "p", "m") as rec:
        rec["tokens"] = ["see cfg-key-1"]
        rec["message"] = "ab cfg-key-1"
    text = (tmp_path / "f.jsonl").read_text()
    assert "cfg-key-1" not in text and "ab " not in text


def test_overlapping_secrets_fully_masked():
    assert scrub("abcdefghij", secrets=["abcdef", "abcdefghij"]) == "***"


def test_env_key_and_password_suffixes(monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", "hunter2hunter2")
    monkeypatch.setenv("SOME_KEY", "keyvalue123")
    assert scrub("hunter2hunter2 keyvalue123") == "*** ***"
    monkeypatch.setenv("SHORT_KEY", "abc")
    assert scrub("abc") == "abc"


def test_error_line_has_full_field_set(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl")
    with pytest.raises(ValueError):
        with log.call("b", "op", "p", "m"):
            raise ValueError("x")
    (rec,) = lines(tmp_path / "f.jsonl")
    assert set(rec) == FIELDS and rec["message"] == "x"


def test_openminion_version_matches_installed(tmp_path):
    from importlib import metadata
    try:
        expected = metadata.version("openminion")
    except metadata.PackageNotFoundError:
        expected = None
    log = FindingsLog(tmp_path / "f.jsonl")
    with log.call("b", "op", "p", "m"):
        pass
    assert lines(tmp_path / "f.jsonl")[0]["openminion_version"] == expected


def test_secret_in_set_is_masked(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl", secrets=["cfg-key-1"])
    with log.call("b", "op", "p", "m") as rec:
        rec["tokens"] = {"zzz", "cfg-key-1 here"}
    (out,) = lines(tmp_path / "f.jsonl")
    assert out["tokens"] == ["***  here".replace("***  ", "*** "), "zzz"]


def test_secret_in_non_json_object_is_masked(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl", secrets=["cfg-key-1"])
    with log.call("b", "op", "p", "m") as rec:
        rec["run_id"] = ValueError("bad cfg-key-1")
    assert "cfg-key-1" not in (tmp_path / "f.jsonl").read_text()


def test_cycle_does_not_break_logging(tmp_path):
    log = FindingsLog(tmp_path / "f.jsonl")
    loop: list = ["a"]
    loop.append(loop)
    with log.call("b", "op", "p", "m") as rec:
        rec["tokens"] = loop
    (out,) = lines(tmp_path / "f.jsonl")
    assert out["tokens"] == ["a", "<cycle>"]


def test_warning_print_failure_is_swallowed(tmp_path, monkeypatch):
    class Dead:
        def write(self, _):
            raise OSError("closed")
        def flush(self):
            raise OSError("closed")
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setattr("sys.stderr", Dead())
    log = FindingsLog(blocker / "sub" / "f.jsonl")
    with pytest.raises(RuntimeError, match="real"):
        with log.call("b", "op", "p", "m"):
            raise RuntimeError("real")

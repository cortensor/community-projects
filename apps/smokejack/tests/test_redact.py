from pathlib import Path

from smokejack.redact import Redactor


def test_keys_and_tokens_are_removed():
    r = Redactor()
    fake_sk = "sk-or-v1-" + "abcdefghijklmnop1234567890"
    fake_gh = "gh" + "p_" + "abcdefghijklmnopqrstuvwxyz0123"
    text = (f"key {fake_sk} and {fake_gh} "
            "Authorization: Bearer abcdefghijklmnop1234 api_key=supersecretvalue")
    out = r(text)
    for leaked in ("sk-or-v1", "ghp_abc", "abcdefghijklmnop1234", "supersecretvalue"):
        assert leaked not in out


def test_env_secret_values_are_removed(monkeypatch):
    monkeypatch.setenv("SOME_SERVICE_TOKEN", "plainvalue-without-prefix-99")
    assert "plainvalue" not in Redactor()("got plainvalue-without-prefix-99 back")


def test_home_path_becomes_tilde(monkeypatch):
    home = str(Path.home())
    out = Redactor()(f"File \"{home}/proj/x.py\", line 3 and /home/someoneelse/y.py")
    assert home not in out and "~/proj/x.py" in out and "someoneelse" not in out


def test_path_aliases_and_temp_homes():
    r = Redactor(path_aliases={"/srv/target repo": "<repo>"})
    assert r("at /srv/target repo/examples/a.py") == "at <repo>/examples/a.py"
    assert "<tmp-home>" in r("OPENMINION_HOME=/tmp/smokejack-step-ab12cd/home/.openminion")
    assert "ab12cd" not in r("/var/tmp/smokejack-diag-ab12cd")


def test_hostnames_ips_and_emails(monkeypatch):
    r = Redactor(extra_hostnames=["build-box-7"])
    out = r("host build-box-7 at 203.0.113.9 and 2001:db8:0:0:0:0:0:1 mail dev@example.com loopback 127.0.0.1")
    assert "build-box-7" not in out and "203.0.113.9" not in out and "dev@example.com" not in out
    assert "2001:db8" not in out
    assert "127.0.0.1" in out


def test_version_numbers_survive():
    assert Redactor()("openminion 0.1.4 on Python 3.12.3") == "openminion 0.1.4 on Python 3.12.3"


def test_redact_obj_walks_structures():
    r = Redactor(extra_secrets=["hunter2hunter2"])
    obj = {"a": ["x hunter2hunter2", {"b": "ok"}], "n": 3}
    assert r.redact_obj(obj) == {"a": ["x <redacted-secret>", {"b": "ok"}], "n": 3}

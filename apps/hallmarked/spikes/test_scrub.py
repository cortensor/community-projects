from scrub import scrub


def test_masks_values_of_set_secret_env_vars(monkeypatch):
    monkeypatch.setenv("DEMO_API_KEY", "abc123secretvalue")
    out = scrub("key=abc123secretvalue")
    assert "***" in out and "abc123secretvalue" not in out


def test_masks_bearer_tokens():
    assert "xyz.abc" not in scrub("Authorization: Bearer xyz.abc")


def test_masks_sk_shaped_keys():
    assert "sk-proj-AbCdEf1234567890" not in scrub("using sk-proj-AbCdEf1234567890 now")


def test_plain_text_unchanged():
    assert scrub("hello world, nothing secret") == "hello world, nothing secret"

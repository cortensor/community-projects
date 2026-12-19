from dryundo.providers import detect_mode


def test_no_keys_means_replay():
    mode = detect_mode({})
    assert mode["mode"] == "replay"
    assert mode["live_ready"] is False


def test_force_replay_wins_over_a_key():
    mode = detect_mode({"DRYUNDO_FORCE_REPLAY": "1", "GROQ_API_KEY": "present"})
    assert mode["mode"] == "replay"


def test_groq_key_selects_live_without_putting_the_key_in_the_mode():
    mode = detect_mode({"GROQ_API_KEY": "present"})
    assert mode["mode"] == "live"
    assert mode["provider"] == "groq"
    assert mode["key_env"] == "GROQ_API_KEY"
    assert "present" not in str(mode)
    assert mode["model"] == "openai/gpt-oss-20b"

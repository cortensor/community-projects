from hallmarked.jobkind import counts_for_reputation, is_canary_job

LIVE = {"workers": [{"id": "w1", "provider": "a", "model": "m"}, {"id": "w2", "provider": "b", "model": "n"}],
        "judges": [{"id": "j1", "provider": "a", "model": "o"}, {"id": "j2", "provider": "b", "model": "p"}]}


def test_canary_jobs_are_recognised_and_never_count():
    for kind in ("worker", "clean", "judge"):
        job = {"canary": kind, "offline": False, "roster": LIVE}
        assert is_canary_job(job) and not counts_for_reputation(job)


def test_offline_jobs_never_count_and_real_jobs_do():
    assert not counts_for_reputation({"offline": True, "roster": LIVE})
    assert not is_canary_job({"offline": True})
    assert counts_for_reputation({"offline": False, "roster": LIVE})
    assert not is_canary_job({"offline": False})


def test_missing_offline_key_is_not_trusted_as_real():
    assert counts_for_reputation({"offline": False, "id": "x", "roster": LIVE})
    assert not counts_for_reputation({"canary": None, "roster": LIVE})  # key present at all means canary


def test_missing_or_malformed_roster_never_counts():
    assert not counts_for_reputation({"offline": False})
    assert not counts_for_reputation({"offline": False, "roster": {"workers": "x"}})

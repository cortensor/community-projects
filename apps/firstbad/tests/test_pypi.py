from firstbad.pypi import Release, releases_from_json, select_range


def f(time, yanked=False, rp=None):
    return {"upload_time_iso_8601": time, "yanked": yanked, "requires_python": rp}


DATA = {
    "releases": {
        "1.10.0": [f("2024-03-01")],
        "1.2.0": [f("2024-01-01")],
        "1.9.0": [f("2024-02-01", rp=">=3.8")],
        "2.0.0rc1": [f("2024-04-01")],
        "1.9.1": [f("2024-02-02", yanked=True)],
        "1.0.0": [],
        "not-a-version": [f("2020-01-01")],
    }
}


def test_sorted_by_version_not_string():
    assert [r.version for r in releases_from_json(DATA)] == ["1.2.0", "1.9.0", "1.10.0"]


def test_pre_and_yanked_on_request():
    got = [r.version for r in releases_from_json(DATA, include_pre=True, include_yanked=True)]
    assert got == ["1.2.0", "1.9.0", "1.9.1", "1.10.0", "2.0.0rc1"]


def test_select_range():
    rel = releases_from_json(DATA)
    assert [r.version for r in select_range(rel, "1.9", "1.10.0")] == ["1.9.0", "1.10.0"]


def test_python_requirement():
    assert Release("1", "", ">=3.8", False).python_ok((3, 11, 0))
    assert not Release("1", "", "<3.0", False).python_ok((3, 11, 0))
    assert Release("1", "", "not a spec", False).python_ok((3, 11, 0))

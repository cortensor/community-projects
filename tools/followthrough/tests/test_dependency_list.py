"""The published dependency list names exactly the run-time packages in uv.lock."""

import importlib.util
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("dependency_list", ROOT / "scripts" / "dependency_list.py")
dependency_list = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dependency_list)


def test_the_list_and_both_readmes_match_the_lock_file():
    locked = dependency_list.runtime_packages(tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8")))
    text = dependency_list.DOC.read_text(encoding="utf-8")
    assert dict(re.findall(r"^\| `([^`]+)` \| (\S+) \|", text, re.M)) == locked
    assert "pytest" not in locked and "openminion" in locked
    for name, phrase in (("docs/DEPENDENCIES.md", "{} packages are locked for run time"), ("README.md", "{} Python packages"),
                         ("README.ms.md", "{} pakej Python")):
        assert phrase.format(len(locked)) in (ROOT / name).read_text(encoding="utf-8"), name


def test_extras_are_followed_and_development_packages_are_not():
    lock = {"package": [
        {"name": "followthrough", "version": "1", "dependencies": [{"name": "a", "extra": ["x"]}],
         "dev-dependencies": {"dev": [{"name": "only-dev"}]}},
        {"name": "a", "version": "2", "dependencies": [{"name": "b"}], "optional-dependencies": {"x": [{"name": "c"}], "y": [{"name": "d"}]}},
        *({"name": n, "version": "3"} for n in ("b", "c", "d", "only-dev"))]}
    assert dependency_list.runtime_packages(lock) == {"a": "2", "b": "3", "c": "3"}

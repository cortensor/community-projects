from pathlib import Path

from changewatch.gittools import collect_change_facts, file_diff, is_test_path


def test_is_test_path() -> None:
    assert is_test_path("tests/test_cart.py")
    assert is_test_path("src/cart_test.py")
    assert is_test_path("pkg/foo.test.ts")
    assert is_test_path("conftest.py")  # pytest loads a root conftest too
    assert is_test_path("tests/conftest.py")
    assert not is_test_path("src/pricing.py")
    assert not is_test_path("docs/notes.md")


def test_collect_facts_v1_v2(fixture_repo: Path) -> None:
    facts = collect_change_facts(str(fixture_repo), "v1..v2")
    assert facts.repo_name == "fixture-shop"
    assert len(facts.commits) == 1
    assert facts.commits[0].subject == "round prices per line"
    paths = {f.path: f for f in facts.files}
    assert set(paths) == {"src/pricing.py", "docs/notes.md"}
    assert paths["src/pricing.py"].status == "M"
    assert paths["src/pricing.py"].is_test is False
    assert paths["docs/notes.md"].status == "A"


def test_collect_facts_v2_v3_has_test(fixture_repo: Path) -> None:
    facts = collect_change_facts(str(fixture_repo), "v2..v3")
    test_files = [f.path for f in facts.files if f.is_test]
    assert test_files == ["tests/test_pricing.py"]


def test_file_diff_is_capped_and_real(fixture_repo: Path) -> None:
    diff = file_diff(str(fixture_repo), "v1..v2", "src/pricing.py")
    assert "round(price * qty)" in diff
    assert diff.startswith("diff --git")

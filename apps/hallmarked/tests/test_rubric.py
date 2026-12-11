import shutil
from pathlib import Path

from hallmarked.rubric import load_rubric, rubric_hash


def test_load_code_review_rubric():
    r = load_rubric(Path("rubrics/code-review"))
    assert r.name == "code-review" and r.checks.min_quote_chars == 8 and r.accept.max_fabricated == 0
    assert len(r.judge_questions) == 3


def test_rubric_hash_changes_with_content(tmp_path):
    shutil.copytree("rubrics/code-review", tmp_path / "r"); h1 = rubric_hash(tmp_path / "r")
    (tmp_path / "r" / "SKILL.md").write_text("changed"); assert rubric_hash(tmp_path / "r") != h1

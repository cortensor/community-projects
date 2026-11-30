from pathlib import Path

from changewatch.clustering import cluster_files, cluster_key
from changewatch.gittools import collect_change_facts


def test_cluster_key() -> None:
    assert cluster_key("a.py") == "(root)"
    assert cluster_key("src/a.py") == "src"
    assert cluster_key("src/pkg/a.py") == "src/pkg"
    assert cluster_key("src/pkg/sub/a.py") == "src/pkg"


def test_cluster_files_groups_and_bounds(fixture_repo: Path) -> None:
    facts = collect_change_facts(str(fixture_repo), "v1..v3")
    clusters = cluster_files(facts)
    names = {c.name for c in clusters}
    assert "src" in names
    all_files = sorted(p for c in clusters for p in c.files)
    assert all_files == sorted(f.path for f in facts.files)
    for cluster in clusters:
        assert cluster.diff  # every cluster carries its diff evidence
        assert "diff --git" in cluster.diff

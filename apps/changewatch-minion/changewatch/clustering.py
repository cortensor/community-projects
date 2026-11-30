"""Deterministic clustering of changed files.

Files are grouped by their first two directory components (or the top-level
directory for shallow paths). Clustering is pure and reproducible: the same
range always yields the same clusters, so a reviewer subagent's brief never
depends on model whim.
"""

from __future__ import annotations

from pathlib import Path

from .gittools import MAX_DIFF_CHARS_PER_CLUSTER, file_diff
from .models import ChangeFacts, FileCluster

MAX_CLUSTERS = 4


def cluster_key(path: str) -> str:
    parts = Path(path).parts
    if len(parts) <= 1:
        return "(root)"
    if len(parts) == 2:
        return parts[0]
    return "/".join(parts[:2])


def cluster_files(facts: ChangeFacts) -> list[FileCluster]:
    groups: dict[str, list[str]] = {}
    for f in facts.files:
        groups.setdefault(cluster_key(f.path), []).append(f.path)

    # Largest clusters first; merge the tail into "other" past the cap so a
    # wide-ranging change still gets bounded, complete coverage.
    ordered = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    kept = ordered[:MAX_CLUSTERS]
    overflow = [p for _, paths in ordered[MAX_CLUSTERS:] for p in paths]
    clusters = [
        FileCluster(name=name, files=sorted(paths)) for name, paths in kept
    ]
    if overflow:
        clusters.append(FileCluster(name="(other)", files=sorted(overflow)))

    for cluster in clusters:
        diff_parts: list[str] = []
        budget = MAX_DIFF_CHARS_PER_CLUSTER
        for path in cluster.files:
            if budget <= 0:
                diff_parts.append(f"--- {path}: diff omitted (cluster cap)\n")
                continue
            diff = file_diff(facts.repo, facts.range, path)
            diff_parts.append(diff)
            budget -= len(diff)
        cluster.diff = "\n".join(diff_parts)
    return clusters

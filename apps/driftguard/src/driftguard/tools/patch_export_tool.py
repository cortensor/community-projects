"""Policy-gated OpenMinion @tool for writing non-destructive .diff patch bundles."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openminion import tool

from driftguard.tools.path_sandbox import SandboxViolationError, resolve_repo_path


def _safe_bundle_stem(target_rel_path: str, unified_diff: str) -> str:
    slug = target_rel_path.replace("/", "_").replace("\\", "_").replace(".", "_")
    digest = hashlib.sha256(f"{target_rel_path}\n{unified_diff}".encode("utf-8")).hexdigest()[:8]
    return f"{slug}_{digest}"


@tool(min_scope="WRITE_SAFE", idempotent=False)
def write_patch_bundle(
    repo_path: str,
    target_rel_path: str,
    unified_diff: str,
    rationale: str,
) -> str:
    """Write a proposed unified diff under .driftguard/patches/ without editing target files."""
    root = Path(repo_path).resolve()
    try:
        resolve_repo_path(root, target_rel_path)
    except SandboxViolationError as exc:
        return json.dumps({"written": False, "error": str(exc)})

    patches_dir = (root / ".driftguard" / "patches").resolve()
    if not patches_dir.is_relative_to(root):
        return json.dumps({"written": False, "error": "Invalid patches directory."})

    patches_dir.mkdir(parents=True, exist_ok=True)
    stem = _safe_bundle_stem(target_rel_path, unified_diff)
    diff_path = patches_dir / f"{stem}.diff"
    meta_path = patches_dir / f"{stem}.json"

    diff_path.write_text(unified_diff, encoding="utf-8")
    meta_path.write_text(
        json.dumps(
            {
                "target_rel_path": target_rel_path,
                "diff_file": diff_path.relative_to(root).as_posix(),
                "rationale": rationale,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return json.dumps(
        {
            "written": True,
            "diff_file": diff_path.relative_to(root).as_posix(),
            "meta_file": meta_path.relative_to(root).as_posix(),
        },
        indent=2,
    )

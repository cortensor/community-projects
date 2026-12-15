"""Config file IO: load, diff, validate, and atomically write agents.json."""

from __future__ import annotations

import difflib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion.base.config.core import OpenMinionConfig


class ConfigValidationError(ValueError):
    """Raised when a candidate config is rejected by OpenMinion's parser."""


def load_json_config(path: str | Path) -> dict[str, Any]:
    config_path = Path(path)
    if not config_path.exists():
        return {}
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ConfigValidationError(f"{config_path} must contain a JSON object")
    return payload


def render_json(config: dict[str, Any]) -> str:
    return json.dumps(config, indent=2, sort_keys=True) + "\n"


def unified_diff(old: dict[str, Any], new: dict[str, Any], *, context: int = 3) -> str:
    """Human-readable unified diff between two config payloads."""
    old_lines = render_json(old).splitlines(keepends=True)
    new_lines = render_json(new).splitlines(keepends=True)
    diff = difflib.unified_diff(
        old_lines,
        new_lines,
        fromfile="agents.json (current)",
        tofile="agents.json (hardened)",
        n=context,
    )
    return "".join(diff)


def validate_with_openminion(candidate: dict[str, Any]) -> OpenMinionConfig:
    """Run the candidate through OpenMinion's real config parser.

    Any parser rejection (wildcards in rule names, invalid modes, bad types)
    surfaces here before anything touches disk.
    """
    try:
        return OpenMinionConfig.from_dict(candidate)
    except Exception as exc:  # openminion raises ConfigError (a ValueError)
        raise ConfigValidationError(f"OpenMinion rejected the candidate config: {exc}") from exc


def write_config_atomic(
    path: str | Path,
    config: dict[str, Any],
    *,
    backup: bool = True,
) -> Path:
    """Write config atomically (temp file + rename), keeping a timestamped backup."""
    config_path = Path(path)
    config_path.parent.mkdir(parents=True, exist_ok=True)

    backup_path: Path | None = None
    if backup and config_path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = config_path.with_suffix(f".backup-{stamp}.json")
        shutil.copy2(config_path, backup_path)

    fd, tmp_name = tempfile.mkstemp(
        dir=str(config_path.parent), prefix=".agents-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(render_json(config))
        os.replace(tmp_name, config_path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return backup_path or config_path

"""pinbump command line."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from openminion import ProviderError

from . import releases
from .agent import apply_pin, triage
from .report import render
from .scan import scan_project

DEFAULT_CONFIG = Path(".om/.openminion/agents.json")


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Load KEY=VALUE lines from ./.env without overriding the real environment."""

    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def _config(arg: str | None) -> str | None:
    for value in (arg, os.environ.get("PINBUMP_CONFIG")):
        if value:
            return str(Path(value).resolve())
    return str(DEFAULT_CONFIG.resolve()) if DEFAULT_CONFIG.exists() else None


def _model_label(config_path: str | None) -> str:
    if not config_path:
        return "default OpenMinion config"
    try:
        data = json.loads(Path(config_path).read_text())
        agent = data["agents"][data.get("default_agent") or next(iter(data["agents"]))]
        for conn in agent.get("model_connections", {}).values():
            if conn.get("default"):
                return f"{conn['provider']}/{conn['models'][0]}"
    except (OSError, KeyError, StopIteration, IndexError, json.JSONDecodeError):
        pass
    return Path(config_path).name


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def _ask(tool_name: str, args: dict, approval_id: str) -> bool:
    print(f"\nApproval needed: {tool_name} {json.dumps(args)}")
    try:
        return input("Allow this write? [y/N] ").strip().lower() in {"y", "yes"}
    except EOFError:
        return False


PRESETS = {
    "groq": "llama-3.3-70b-versatile",
    "ollama": "qwen2.5:7b",
    "openai": "gpt-4.1-mini",
    "openrouter": "openai/gpt-4.1-mini",
    "cortensor-portal": "oss-20b",
}


def setup(argv: list[str]) -> int:
    """Write ./.om/.openminion/agents.json through `openminion setup`, with ./.env loaded."""

    p = argparse.ArgumentParser(prog="pinbump setup")
    p.add_argument("provider", choices=sorted(PRESETS))
    p.add_argument("--model")
    a = p.parse_args(argv)
    _load_dotenv()
    import subprocess

    cmd = [
        sys.executable, "-m", "openminion.cli.main", "--home-root", ".om", "setup",
        "--provider", a.provider, "--model", a.model or PRESETS[a.provider], "--no-chat", "--check-provider",
    ]
    print("running:", " ".join(cmd[2:]))
    return subprocess.call(cmd)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["setup"]:
        return setup(argv[1:])
    p = argparse.ArgumentParser(prog="pinbump", description="Upgrade advisor for projects that depend on OpenMinion.")
    p.add_argument("project", help="path to the project to check")
    p.add_argument("--from", dest="old", help="current version (default: read from the project's pin)")
    p.add_argument("--to", dest="new", help="target version (default: latest on PyPI)")
    p.add_argument("--plan", action="store_true", help="list matching changelog entries only; no model calls")
    p.add_argument("--limit", type=int, default=0, help="analyse at most N entries (newest first)")
    p.add_argument("--no-review", action="store_true", help="skip the skeptic subagent")
    p.add_argument("--apply", action="store_true", help="after the report, ask the agent to bump the pin (needs your approval)")
    p.add_argument("--yes", action="store_true", help="auto-approve the pin write (for CI)")
    p.add_argument("--config", help="OpenMinion agents.json (default: $PINBUMP_CONFIG or ./.om/.openminion/agents.json)")
    p.add_argument("--out", default="UPGRADE_REPORT.md", help="report path, relative to the project")
    p.add_argument("--cache", default=".pinbump-cache", help="cache dir for PyPI and CHANGELOG downloads")
    a = p.parse_args(argv)
    _load_dotenv()

    scan = scan_project(a.project)
    cache = Path(a.cache)
    dates = releases.release_dates(cache)
    old = a.old or scan.pinned_version
    if not old:
        print("No openminion pin found. Pass --from VERSION.", file=sys.stderr)
        return 2
    new = a.new or releases.latest_version(dates)
    for v in (old, new):
        if v not in dates:
            print(f"Unknown openminion version {v!r} on PyPI.", file=sys.stderr)
            return 2
    print(f"{scan.root.name}: openminion {old} ({dates[old]}) -> {new} ({dates[new]}); {len(scan.usages)} usage sites")
    between = releases.bullets_between(releases.changelog(cache), dates[old], dates[new])
    candidates = releases.match_candidates(between, scan.symbols())
    candidates.sort(key=lambda c: c.bullet.date, reverse=True)
    if a.limit:
        candidates = candidates[: a.limit]
    print(f"{len(between)} changelog entries in range, {len(candidates)} name something this project uses")

    config = _config(a.config)
    out_path = scan.root / a.out
    if a.plan or not candidates:
        out_path.write_text(render(scan, old, new, between, candidates, None))
        print(f"wrote {_rel(out_path)}")
        return 0

    label = _model_label(config)
    print(f"model: {label}")
    if config and not Path(config).is_file():
        print(f"OpenMinion config not found: {config}. Run: pinbump setup groq", file=sys.stderr)
        return 2
    try:
        findings = triage(scan, candidates, old, new, config_path=config, review=not a.no_review)
    except ProviderError as exc:
        print(f"provider failed: {getattr(exc, 'code', '')}: {getattr(exc, 'message', exc)}", file=sys.stderr)
        print("Check the model with: openminion --home-root ./.om doctor --check-turn", file=sys.stderr)
        return 1

    bump = None
    if a.apply and scan.pins:
        decide = (lambda *_: True) if a.yes else _ask
        bump = apply_pin(scan, scan.pins[0], new, config_path=config, decide=decide)
        print(f"pin write: approved={bump.approved} written={bump.written}")

    out_path.write_text(render(scan, old, new, between, candidates, findings, bump, label))
    counts = {s: sum(f.severity == s for f in findings) for s in ("breaking", "behavior", "unclassified", "none")}
    print(f"wrote {_rel(out_path)}  " + "  ".join(f"{k}={v}" for k, v in counts.items()))
    return 3 if counts["breaking"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

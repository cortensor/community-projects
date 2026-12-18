"""T7: repository scan for secret shapes and personal directory prefixes."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_secrets.py"
OWN_FILES = {
    "scripts/check_secrets.py",
    "tests/test_secrets_scan_repo.py",
}
HIT_LINE = re.compile(r"^.+:\d+:[a-z0-9_]+$")


def run_scan(root: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(SCRIPT)]
    if root is not None:
        command.append(str(root))
    return subprocess.run(
        command,
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def parse_hits(stdout: str) -> list[str]:
    lines = [line for line in stdout.splitlines() if line]
    assert all(HIT_LINE.fullmatch(line) for line in lines), stdout
    return lines


def git(root: Path, *args: str) -> None:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout or f"git {args[0]} failed")


def init_repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "t7@example.com")
    git(root, "config", "user.name", "T7")
    git(root, "config", "commit.gpgsign", "false")


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_fixture_repo_reports_patterns_and_allowlist(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    init_repo(root)
    write(
        root,
        "policies/secret_patterns.json",
        (REPO / "policies" / "secret_patterns.json").read_text(encoding="utf-8"),
    )
    bad_aws = "AKIA" + ("B" * 16)
    samples = {
        "samples/aws.txt": f"AKIAIOSFODNN7EXAMPLE {bad_aws}\n",
        "samples/github_pat.txt": "ghp_" + ("a" * 36) + "\n",
        "samples/github_fine_grained_pat.txt": "github_pat_" + ("a" * 82) + "\n",
        "samples/private_key_header.txt": "-----BEGIN " + "RSA PRIVATE KEY-----\n",
        "samples/openai_api_key.txt": "sk-" + ("a" * 20) + "\n",
        "samples/slack_token.txt": "xox" + "b-token\n",
        "samples/google_api_key.txt": "AIza" + ("A" * 35) + "\n",
        "samples/personal_home.txt": "/" + "home" + "/me\n",
        "samples/personal_users.txt": "/" + "Users" + "/me\n",
        "samples/personal_workspace.txt": "/" + "workspace" + "/proj\n",
        "samples/two.txt": "xox" + "b-1 " + "/" + "workspace" + "/x\n",
        "samples/aws_doc_example.txt": "AKIAIOSFODNN7EXAMPLE\n",
        "samples/dummy.txt": "OPENAI_COMPATIBLE_API_KEY=mock-not-a-real-key\n",
        "samples/prose.txt": "no secrets here\n",
        "samples/mixed.txt": "AKIAIOSFODNN7EXAMPLE mock-not-a-real-key " + "/" + "Users" + "/keep\n",
    }
    for rel, text in samples.items():
        write(root, rel, text)
    git(root, "add", "-A")
    write(root, "samples/untracked.txt", "AKIA" + ("C" * 16) + "\n")

    proc = run_scan(root)
    assert proc.returncode == 1, proc.stderr
    assert parse_hits(proc.stdout) == [
        "samples/aws.txt:1:aws_access_key_id",
        "samples/github_fine_grained_pat.txt:1:github_fine_grained_pat",
        "samples/github_pat.txt:1:github_pat",
        "samples/google_api_key.txt:1:google_api_key",
        "samples/mixed.txt:1:personal_users",
        "samples/openai_api_key.txt:1:openai_api_key",
        "samples/personal_home.txt:1:personal_home",
        "samples/personal_users.txt:1:personal_users",
        "samples/personal_workspace.txt:1:personal_workspace",
        "samples/private_key_header.txt:1:private_key_header",
        "samples/slack_token.txt:1:slack_token",
        "samples/two.txt:1:personal_workspace",
        "samples/two.txt:1:slack_token",
    ]


def test_regex_source_line_skips_embedded_match(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    init_repo(root)
    bad = "AKIA" + ("D" * 16)
    write(
        root,
        "policies/secret_patterns.json",
        json.dumps([{"pattern_id": "aws_access_key_id", "regex": r"\bAKIA[0-9A-Z]{16}\b|" + bad}]) + "\n",
    )
    write(root, "elsewhere.txt", bad + "\n")
    git(root, "add", "-A")

    proc = run_scan(root)
    assert proc.returncode == 1, proc.stderr
    assert parse_hits(proc.stdout) == ["elsewhere.txt:1:aws_access_key_id"]


def test_dummy_value_match_is_allowlisted(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    init_repo(root)
    write(
        root,
        "policies/secret_patterns.json",
        json.dumps([
            {"pattern_id": "aws_access_key_id", "regex": "mock-not-a-real-key|mock-is-a-real-key"},
        ]) + "\n",
    )
    write(root, "tokens.txt", "mock-not-a-real-key\nmock-is-a-real-key\n")
    git(root, "add", "-A")

    proc = run_scan(root)
    assert proc.returncode == 1, proc.stderr
    assert parse_hits(proc.stdout) == ["tokens.txt:2:aws_access_key_id"]


def test_gitleaks_on_path_is_not_executed(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    init_repo(root)
    write(
        root,
        "policies/secret_patterns.json",
        (REPO / "policies" / "secret_patterns.json").read_text(encoding="utf-8"),
    )
    write(root, "ok.txt", "AKIAIOSFODNN7EXAMPLE\nmock-not-a-real-key\n")
    git(root, "add", "-A")

    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "gitleaks"
    fake.write_text("#!/bin/sh\necho CALLED\nexit 3\n", encoding="utf-8")
    fake.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")

    proc = run_scan(root, env=env)
    assert proc.returncode == 0, proc.stderr
    assert parse_hits(proc.stdout) == []
    assert "CALLED" not in proc.stdout + proc.stderr
    assert "gitleaks: found on PATH; not used" in proc.stderr


def test_missing_patterns_and_extra_args_exit_2(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    init_repo(root)
    write(root, "readme.txt", "hello\n")
    git(root, "add", "-A")
    missing = run_scan(root)
    assert missing.returncode == 2
    assert missing.stdout == ""

    usage = subprocess.run(
        [sys.executable, str(SCRIPT), "one", "two"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert usage.returncode == 2
    assert usage.stdout == ""


def test_repo_has_no_secret_or_personal_path_hits() -> None:
    """Run the scanner on this repo.

    Any hit fails the test.
    """
    proc = run_scan()
    hits = parse_hits(proc.stdout)
    assert proc.returncode == (1 if hits else 0), proc.stderr
    if not hits:
        return
    raise AssertionError("secret or personal path hits:\n" + "\n".join(hits))

import os
import subprocess
from pathlib import Path

import pytest

from hallmarked.models import Finding
from hallmarked.rubric import load_rubric
from hallmarked.snapshot import GitSnapshot

BASE = {"a.py": "def f():\n    return 1\n", "keep.py": "KEEP = 1\n"}
HEAD = {"a.py": "def f():\n    value = compute_total()\n    return value\n",
        "crlf.txt": b"first line\r\nsecond line\r\n", "blob.bin": b"\xff\xfe\x00\x01"}
RUBRIC_DIR = Path(__file__).resolve().parent.parent / "rubrics" / "code-review"

# Isolate fixture repos from the developer's global/system git config
# (core.autocrlf, init.defaultBranch, commit signing, hooks templates ...).
_ISOLATED_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_ISOLATED_ENV, capture_output=True, check=True,
    )
    return done.stdout.decode("utf-8", errors="replace").strip()


def _write(repo: Path, files: dict) -> None:
    for name, content in files.items():
        target = repo / name
        if content is None:
            target.unlink()
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8") if isinstance(content, str) else content
        target.write_bytes(data)  # binary mode: bytes land exactly as given


@pytest.fixture
def make_repo(tmp_path):
    def build(files_base, files_head):
        repo = tmp_path / "repo"
        repo.mkdir()
        _git(repo, "init", "-q")
        for key, value in (
            ("user.name", "Test"), ("user.email", "test@example.invalid"),
            ("commit.gpgsign", "false"), ("core.autocrlf", "false"),
        ):
            _git(repo, "config", key, value)
        _write(repo, files_base)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "base")
        base = _git(repo, "rev-parse", "HEAD")
        _write(repo, files_head)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "head")
        head = _git(repo, "rev-parse", "HEAD")
        return repo, base, head

    return build


def finding(**overrides) -> Finding:
    data = dict(file="a.py", line_start=2, line_end=2, quote="value = compute_total()",
                claim="total is computed without validation", severity="major",
                severity_reason="r", symbols=["compute_total"])
    data.update(overrides)
    return Finding(**data)


@pytest.fixture
def snap(make_repo):
    return GitSnapshot(*make_repo(BASE, HEAD))


@pytest.fixture
def rubric():
    return load_rubric(RUBRIC_DIR)


def review_with(**finding_overrides) -> str:
    """A one-finding review JSON built from finding(**overrides)."""
    import json as _json

    return _json.dumps({"summary": "s", "no_issues_found": False,
                        "findings": [finding(**finding_overrides).model_dump(mode="json")]})


def force_status(rc, status):
    """A copy of a ReviewCheck with every finding forced to `status` and counts made consistent."""
    from hallmarked.models import FindingStatus

    st = FindingStatus(status)
    findings = [fc.model_copy(update={"status": st}) for fc in rc.findings]
    n = len(findings)
    passed = n if st in (FindingStatus.upheld, FindingStatus.misplaced) else 0
    return rc.model_copy(update={
        "findings": findings,
        "fabricated": n if st is FindingStatus.fabricated else 0,
        "unsupported": n if st is FindingStatus.unsupported else 0,
        "passed": passed,
        "mechanically_acceptable": rc.schema_valid and passed >= 1 and st is not FindingStatus.fabricated,
    })


def build_bundle(root, snap, rubric, review_json=None, override_check=None, checks_version="1",
                 workers=("w1",)):
    """Write and close a signed bundle with a fresh key pair; returns (root, public_raw, private_raw)."""
    from hallmarked.bundle import BundleWriter
    from hallmarked.checks import check_review
    from hallmarked.models import parse_review
    from hallmarked.signing import generate_keypair

    private_raw, public_raw = generate_keypair()
    job = {"id": "j", "checks_version": checks_version, "rubric": rubric.model_dump()}
    w = BundleWriter(Path(root), job)
    w.add_snapshot(snap)
    for i, worker in enumerate(workers):
        if i == 0:
            raw = review_with() if review_json is None else review_json
        else:
            raw = review_with(claim=f"total is computed without validation ({worker})")
        w.seal_review(worker, 1, raw)
        review, _ = parse_review(raw)
        rc = check_review(raw, snap, rubric)
        if override_check is not None:
            rc = override_check(rc)
        w.add_check(worker, 1, rc, review, snap)
    w.close(private_raw)
    return Path(root), public_raw, private_raw


@pytest.fixture
def closed_bundle(tmp_path, snap, rubric):
    return build_bundle(tmp_path / "bundle", snap, rubric)


@pytest.fixture
def two_worker_bundle(tmp_path, snap, rubric):
    return build_bundle(tmp_path / "bundle2", snap, rubric, workers=("w1", "w2"))


def pytest_collection_modifyitems(config, items):
    """Tests marked `slow` start real OpenMinion processes; they run only with HALLMARKED_SLOW=1.
    CI always sets it, so every push runs the whole suite."""
    if os.environ.get("HALLMARKED_SLOW") == "1":
        return
    skip = pytest.mark.skip(reason="slow process test; set HALLMARKED_SLOW=1 to run")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)

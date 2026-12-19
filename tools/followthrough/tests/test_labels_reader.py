"""The key-free live run (ADR 0028): the wheel carries config/ and locales/, `--reader labels` reads no
message and needs no model key, and a missing token or a used-up rate limit ends with a plain sentence."""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from followthrough import cli, config, coverage, sweep
from followthrough.github import RateLimited, rate_limit_message

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = json.loads((ROOT / "fixtures" / "sandbox-repo.json").read_text(encoding="utf-8"))
PACKED = "followthrough/_data/"


def _force_include() -> dict[str, str]:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]


def test_the_wheel_packs_config_locales_and_the_sample_where_config_py_looks() -> None:
    packed = _force_include()
    assert all(target == PACKED + source for source, target in packed.items())
    assert {"config", "locales"} <= set(packed)
    policy = config.load("policy")
    for sample in (policy["sweep"]["fixture"], policy["sweep"]["fixture_states"]):
        assert sample in packed
    assert all((ROOT / source).exists() for source in packed)


def _installed_copy(site: Path) -> None:
    """The layout the wheel installs: the package, with config/, locales/ and the sample under _data/."""
    shutil.copytree(ROOT / "src" / "followthrough", site / "followthrough",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for source, target in _force_include().items():
        dest = site / target
        dest.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if (ROOT / source).is_dir() else shutil.copy)(ROOT / source, dest)


def test_an_installed_copy_sweeps_the_sample_from_an_empty_folder(tmp_path: Path) -> None:
    site, work = tmp_path / "site", tmp_path / "work"
    _installed_copy(site)
    work.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "ANTHROPIC_", "OPENMINION"))}
    env["PYTHONPATH"] = str(site)
    code = "from followthrough.cli import main; raise SystemExit(main(['sweep', '--fixture', '--format', 'json']))"
    done = subprocess.run([sys.executable, "-c", code], cwd=work, env=env, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0, done.stderr[-800:]
    assert json.loads(done.stdout)["threads"] == len(SNAPSHOT["threads"])
    assert list((work / "out").glob("*/digest.json")), "output goes to the folder the command runs in"
    assert not (site / "out").exists()


def test_roots_checkout_then_current_folder_then_packed_data(tmp_path: Path) -> None:
    checkout, cwd, packed = tmp_path / "repo", tmp_path / "cwd", tmp_path / "packed"
    for folder in (checkout, cwd):
        (folder / "config").mkdir(parents=True)
        (folder / "config" / "policy.toml").write_text("", encoding="utf-8")
    (checkout / "locales").mkdir()
    (checkout / "locales" / "en.toml").write_text("", encoding="utf-8")
    assert config._roots(checkout, cwd, packed) == (checkout, checkout / "config", checkout / "locales")
    site = tmp_path / "site-packages"
    assert config._roots(site, cwd, packed) == (cwd, cwd / "config", packed / "locales")
    assert config._roots(site, tmp_path / "empty", packed) == (tmp_path / "empty", packed / "config",
                                                               packed / "locales")


def test_labels_reader_sweeps_the_fixture_without_a_model_key(monkeypatch, tmp_path, capsys) -> None:
    monkeypatch.delenv(config.load("models")["key_env"], raising=False)
    argv = ["sweep", "--fixture", "--reader", "labels", "--format", "json", "--out", str(tmp_path)]
    assert cli.main(argv) == cli.EXIT_OK
    built = json.loads(capsys.readouterr().out)
    assert built["reader"] == "labels"
    decided = {i["number"] for i in built["items"] if i["reason"] != "not_read"}
    policy = config.load("policy")
    mapped = {t["number"] for t in SNAPSHOT["threads"] if set(t["labels"]) & set(policy["labels"]["waiting_on"])}
    assert decided == mapped
    assert built["not_read"] == len(SNAPSHOT["threads"]) - len(mapped)
    assert built["read_failed"] == 0
    markdown = (next(tmp_path.glob("*/digest.md"))).read_text(encoding="utf-8")
    assert "No message was read" in markdown
    assert " threads read" not in markdown  # the labels reader reads no message (review of 1cffb43)
    page = (next(tmp_path.glob("*/digest.html"))).read_text(encoding="utf-8")
    left = [i["number"] for i in built["items"] if i["reason"] == "not_read"]
    assert left
    for text in (markdown, page):
        assert config.t("digest.not_read_list", "en", numbers=", ".join(f"#{n}" for n in left)) in text
    metrics = json.loads(next(tmp_path.glob("*/metrics.json")).read_text(encoding="utf-8"))
    assert metrics["coverage"]["parts"]["not_read"] == built["not_read"]


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_labels_header_never_says_the_threads_were_read(lang, tmp_path) -> None:
    """Review of 1cffb43: a labels sweep with nothing left said "443 open threads read" above "No message was read"."""
    from followthrough import digest, page

    built = {"schema": 1, "repo": "o/r", "as_of": "2026-12-17T09:00:00Z", "mode": "live", "reader": "labels",
             "threads": 3, "counts": {}, "folded_prs": 0, "guard_rejected": 0, "read_failed": 0, "not_read": 0,
             "stopped": None, "items": []}
    read = config.t("digest.as_of", lang, as_of=built["as_of"], threads=3)
    labels = config.t("digest.as_of_labels", lang, as_of=built["as_of"], threads=3)
    markdown = digest.render_md(built, lang, [])
    assert read not in markdown and labels in markdown
    html = page.render(built, None, lang, [])
    assert config.t("page.as_of", lang, as_of="", threads=3).split("·")[1].strip() not in html
    assert config.t("page.as_of_labels", lang, as_of="", threads=3).split("·")[1].strip() in html
    assert config.t("digest.not_read_list", lang, numbers="").split(":")[0] not in markdown  # nothing left, no list


class _FakeGitHub:
    """GET-only client stand-in: returns the snapshot without labels, or runs out of rate limit."""

    raise_limit = False

    def __init__(self, *args, **kwargs):
        self.requests = [("GET", "/repos/o/r/issues", 200)]
        self.cache_path = Path("state/cache/etag.json")

    def snapshot(self, owner, repo, now, numbers=None):
        if self.raise_limit:
            raise RateLimited(rate_limit_message("1797500000", datetime(2026, 12, 17, 9, 0, tzinfo=UTC)))
        snap = dict(copy.deepcopy(SNAPSHOT), repo=f"{owner}/{repo}")
        for thread in snap["threads"]:
            thread["labels"] = []
        return snap

    def write_snapshot(self, snap, now):
        return None

    def save_cache(self):
        return None

    def timeline(self, owner, repo, number):
        return []

    def each(self, read, items):
        return [read(item) for item in items]


@pytest.fixture
def live(monkeypatch):
    import followthrough.github as gh

    monkeypatch.setattr(gh, "GitHub", _FakeGitHub)
    monkeypatch.delenv(config.load("models")["key_env"], raising=False)
    monkeypatch.setenv(config.load("policy")["github"]["token_env"], "test-token-not-real")
    return monkeypatch


def test_live_labels_sweep_needs_no_key_and_says_the_rules_are_for_another_repo(live, tmp_path, capsys) -> None:
    argv = ["sweep", "--live", "--repo", "o/r", "--reader", "labels", "--now", SNAPSHOT["fixture"]["now"],
            "--format", "json", "--out", str(tmp_path)]
    assert cli.main(argv) == cli.EXIT_OK
    out = capsys.readouterr()
    built = json.loads(out.out)
    assert (built["mode"], built["reader"]) == ("live", "labels")
    assert "[labels.waiting_on]" in out.err and config.load("policy")["labels"]["written_for"] in out.err


def test_live_sweep_without_a_token_says_which_variable_to_set(monkeypatch, capsys) -> None:
    env = config.load("policy")["github"]["token_env"]
    monkeypatch.delenv(env, raising=False)
    assert cli.main(["sweep", "--live", "--repo", "o/r", "--reader", "labels"]) == cli.EXIT_USAGE
    err = capsys.readouterr().err
    assert f"{env}=$(gh auth token)" in err and "Traceback" not in err


def test_used_up_rate_limit_says_when_it_resets(live, capsys) -> None:
    live.setattr(_FakeGitHub, "raise_limit", True)
    assert cli.main(["sweep", "--live", "--repo", "o/r", "--reader", "labels"]) == cli.EXIT_FAILED
    err = capsys.readouterr().err
    assert "resets at 09:33 UTC, in 34 minutes" in err and "cached" in err


def test_rate_limit_message_counts_whole_minutes_up() -> None:
    now = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
    reset = str(int(now.timestamp()) + 301)
    assert rate_limit_message(reset, now).endswith("resets at 09:05 UTC, in 6 minutes.")
    assert "?" in rate_limit_message(None, now)


def test_labels_reader_counts_every_thread_once() -> None:
    report = sweep.read_with_labels(SNAPSHOT)
    rows = [(o, None) for o in report.outcomes]
    assert coverage.coverage(rows)["parts"]["not_read"] == len(SNAPSHOT["threads"])

"""Command line interface: keygen, check, review, triage, canary, probe, verify, post, report, notes, mcp serve."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import typer

from hallmarked.bundle import BundleWriter
from hallmarked.canary import CANARY_KINDS, plan_schedule, run_canary
from hallmarked.checks import CHECKS_VERSION, check_review
from hallmarked.github import fetch_pr, parse_target
from hallmarked.judging import HUMAN_DECISIONS
from hallmarked.lessons import build as build_lessons, memory_providers as probed_memory_providers
from hallmarked.canon import canonical_json
from hallmarked.models import FindingStatus, parse_review
from hallmarked import post as post_mod
from hallmarked.orchestrator import Budgets, run_job
from hallmarked.reputation import format_report, reputation, scan_bundles
from hallmarked.roster import check_roster, load_roster
from hallmarked.rubric import load_rubric, rubric_hash
from hallmarked.signing import load_key, sign, write_keypair
from hallmarked.snapshot import GitSnapshot
from hallmarked.triage import TriageSnapshot, fetch_triage_snapshot, parse_issue_target
from hallmarked.worker import prepare_home
from hallmarked.verify import verify_bundle, verify_deep

app = typer.Typer(
    name="hallmarked",
    no_args_is_help=True,
    add_completion=False,
    help="Check a code review against a git repo, write a signed evidence bundle, verify it offline.",
)


def _die(message: str, code: int = 2) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code)


def _one_line(text: str) -> str:
    return " ".join(text.split())


@app.command()
def keygen(
    out: Path = typer.Option(Path("keys"), "--out", help="Folder for the key pair (created if missing)."),
    name: str = typer.Option("hallmarked", "--name", help="File name stem: <name>.key and <name>.pub."),
) -> None:
    """Create an Ed25519 key pair. Never overwrites existing files."""
    try:
        key_path, pub_path = write_keypair(out, name)
    except FileExistsError as e:
        raise _die(f"refusing to overwrite existing file: {e}")
    except OSError as e:
        raise _die(f"cannot write keys: {e}")
    typer.echo(f"private key: {key_path}  (keep secret, never commit)")
    typer.echo(f"public key:  {pub_path}")


@app.command()
def check(
    repo: Path = typer.Option(..., "--repo", help="Path to a local git repository."),
    base: str = typer.Option(..., "--base", help="Base revision (the merge base with --head is used)."),
    head: str = typer.Option(..., "--head", help="Head revision."),
    review: Path = typer.Option(..., "--review", help="File holding the review JSON."),
    rubric: Path = typer.Option(Path("rubrics/code-review"), "--rubric", help="Rubric folder."),
    worker: str = typer.Option("w1", "--worker", help="Worker name recorded in the bundle."),
    out: Path = typer.Option(..., "--out", help="New bundle folder; its name becomes the job id."),
    key: Optional[Path] = typer.Option(None, "--key", help="Private key file; signs the bundle."),
) -> None:
    """Check a review against the repo and write an evidence bundle."""
    try:
        raw = review.read_bytes().decode("utf-8")
    except OSError as e:
        raise _die(f"cannot read review file: {e}")
    except UnicodeDecodeError as e:
        raise _die(f"review file {review} is not valid UTF-8: {e}")
    try:
        rub = load_rubric(rubric)
        rub_hash = rubric_hash(rubric)
    except Exception as e:
        raise _die(f"cannot load rubric {rubric}: {_one_line(str(e))}")
    private_raw = None
    if key is not None:
        try:
            private_raw = load_key(key)
            sign(private_raw, b"hallmarked key check")
        except Exception as e:
            raise _die(f"cannot read private key: {e}")
    if out.exists():
        raise _die(f"output folder already exists: {out}")
    try:
        snap = GitSnapshot(repo, base, head)
    except Exception as e:
        raise _die(f"cannot snapshot {repo} ({base}..{head}): {_one_line(str(e))}")

    job = {"id": out.resolve().name, "checks_version": CHECKS_VERSION, "rubric": rub.model_dump(),
           "rubric_hash": rub_hash, "target": {"repo": str(repo), "base": base, "head": head}}
    try:
        writer = BundleWriter(out, job)
        parsed, _ = parse_review(raw)
        writer.add_snapshot(snap)
        writer.seal_review(worker, 1, raw)
        result = check_review(raw, snap, rub)
        writer.add_check(worker, 1, result, parsed, snap)
        root_hash = writer.close(private_raw)
    except OSError as e:
        raise _die(f"cannot write bundle {out}: {e}")

    if not result.schema_valid:
        typer.echo(f"schema invalid: {_one_line(result.schema_error or '')}")
    for fc in result.findings:
        f = parsed.findings[fc.index]
        if fc.corrected_line_start is not None:
            lines = f"{fc.corrected_line_start}-{fc.corrected_line_end}"
            if (fc.corrected_line_start, fc.corrected_line_end) != (f.line_start, f.line_end):
                lines += f" (stated {f.line_start}-{f.line_end})"
        else:
            lines = f"{f.line_start}-{f.line_end}"
        typer.echo(f"finding {fc.index}  {fc.status.value}  {f.file}  {lines}")
        if fc.status is not FindingStatus.upheld:
            for o in fc.outcomes:
                if not o.passed:
                    typer.echo(f"    {o.name}: {_one_line(o.detail)}")
    typer.echo(f"passed {result.passed}  fabricated {result.fabricated}  unsupported {result.unsupported}  "
               f"acceptable {'yes' if result.mechanically_acceptable else 'no'}")
    typer.echo(f"bundle: {out}")
    typer.echo(f"root hash: {root_hash}")
    raise typer.Exit(0 if result.mechanically_acceptable else 1)


_REVIEW_EXIT = {"accepted": 0, "rejected": 1, "blocked": 3, "budget_exceeded": 4, "disputed": 5}


def _parse_message_files(values: list[str], worker_ids: set[str]) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for item in values:
        name, sep, path = item.partition("=")
        if not sep or not name or not path:
            raise _die(f"--message-file expects WORKER=PATH, got {item!r}")
        if name not in worker_ids:
            raise _die(f"--message-file names unknown worker {name!r}")
        if name in out:
            raise _die(f"--message-file given twice for worker {name!r} (attempt 1 only)")
        if not Path(path).is_file():
            raise _die(f"--message-file {path}: not a readable file")
        out[name] = [Path(path)]
    return out


_JUDGE_CALL_NAME = re.compile(r"^[^.=\s]+\.[^.=\s]+\.attempt[0-9]+(\.second)?\.chunk[0-9]+$")


def _parse_judge_message_files(values: list[str]) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for item in values:
        name, sep, path = item.partition("=")
        if not sep or not name or not path:
            raise _die(f"--judge-message-file expects NAME=PATH, got {item!r}")
        if not _JUDGE_CALL_NAME.match(name):
            raise _die(f"--judge-message-file name {name!r} is not a judge call name "
                       "(JUDGE.WRITER.attemptN[.second].chunkK, e.g. j1.w1.attempt1.chunk0)")
        if name in out:
            raise _die(f"--judge-message-file given twice for {name!r}")
        if not Path(path).is_file():
            raise _die(f"--judge-message-file {path}: not a readable file")
        out[name] = [Path(path)]
    return out


def _vote_text(judge: str, vote: str | None) -> str:
    return f"{judge}:{vote if vote else 'failed'}"


def _finding_line(f: dict, labels: str) -> str:
    votes = [_vote_text(j, v) for j, v in zip(f.get("judges") or [], f.get("votes") or [])]
    second = f.get("second_opinion")
    if isinstance(second, dict) and second.get("judge"):
        votes.append(_vote_text(second["judge"], second.get("vote")))
    return f"{f['writer']}#{f['index']} {f['outcome']} votes={','.join(votes) if votes else '-'}{labels}"


def human_decider(read: Callable[[str], str] = input, write: Callable[[str], None] = typer.echo
                  ) -> Callable[[dict], str | None]:
    """The interactive human gate: shows one disputed finding, accepts exactly uphold, reject
    or skip (anything else asks again; end of input is skip). Returns the decision or None."""
    def decide(info: dict) -> str | None:
        f = info["finding"]
        write("")
        write(f"disputed finding {info['writer']}#{info['index']} (attempt {info['attempt']}), "
              f"severity {f['severity']}")
        write(f"  file:   {f['file']}:{f['line_start']}-{f['line_end']}")
        write(f"  quote:  {_one_line(f['quote'])}")
        write(f"  claim:  {_one_line(f['claim'])}")
        write(f"  severity reason: {_one_line(f.get('severity_reason') or '')}")
        votes = [_vote_text(j, v) for j, v in zip(info["judges"], info["votes"])]
        second = info.get("second_opinion")
        if second:
            votes.append(_vote_text(second["judge"], second["vote"]) + " (second opinion)")
        write(f"  votes:  {', '.join(votes) if votes else 'none (no eligible judge pair)'}")
        write(f"  why disputed: {info['reason']}")
        while True:
            try:
                answer = read("decision [uphold/reject/skip]: ")
            except EOFError:
                return None
            answer = answer.strip()
            if answer in HUMAN_DECISIONS:
                return answer
            if answer == "skip":
                return None
            write("type exactly uphold, reject or skip")
    return decide


def _has_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _run_and_report(out: Path, snap, ros, rubric: Path, budgets: Budgets, *, allow_echo: bool,
                    private_raw: bytes | None, messages: dict[str, list[Path]], target: dict,
                    interactive: bool, lessons_text: dict[str, str] | None = None,
                    memory_providers: frozenset[str] = frozenset()) -> None:
    """Run the job and print its reviews, judged findings and status; exits with _REVIEW_EXIT
    (shared by review and triage)."""
    try:
        result = run_job(out, snap, ros, rubric, budgets, allow_echo=allow_echo,
                         private_key=private_raw, message_files=messages, target=target,
                         decide_fn=human_decider() if interactive else None,
                         lessons=lessons_text, memory_providers=memory_providers)
    except KeyboardInterrupt:  # Ctrl-C (e.g. at the --interactive prompt): abort, the bundle stays unclosed
        typer.echo(f"interrupted; bundle at {out / 'bundle'} is incomplete", err=True)
        raise typer.Exit(130)
    except Exception as e:  # noqa: BLE001 - the bundle is left unclosed; report it, never a traceback
        where = (f"bundle at {out / 'bundle'} is incomplete and will not verify"
                 if (out / "bundle" / "job.json").exists() else "job failed before the bundle was created")
        raise _die(f"job failed: {type(e).__name__}: {_one_line(str(e))} ({where})")

    try:
        meta = json.loads((result.bundle_root / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    labels = "".join(f" [{k}]" for k in ("offline", "reduced") if isinstance(meta, dict) and meta.get(k) is True)

    for r in result.reviews:
        if r.error:
            state = "error"
        elif not r.schema_valid:
            state = "schema_invalid"
        else:
            state = "acceptable" if r.mechanically_acceptable else "not_acceptable"
        line = f"{r.worker} {r.attempt} {state}  passed {r.passed}  fabricated {r.fabricated}  unsupported {r.unsupported}"
        if r.error:
            line += f"  ({_one_line(r.error)[:200]})"
        typer.echo(line + labels)
    try:
        judging = json.loads((result.bundle_root / "judging.json").read_text(encoding="utf-8"))
        judged = judging["findings"] if isinstance(judging, dict) else []
    except (OSError, ValueError, KeyError):
        judged = []
    for f in judged:
        typer.echo(_finding_line(f, labels))
    if (result.bundle_root / "final_review.md").is_file():
        typer.echo(f"final review: {result.bundle_root / 'final_review.md'}")
    typer.echo(f"job status: {result.status}{labels}")
    typer.echo(f"bundle: {result.bundle_root}")
    typer.echo(f"root hash: {result.root_hash}")
    raise typer.Exit(_REVIEW_EXIT[result.status])


@app.command()
def review(
    pr: Optional[str] = typer.Option(None, "--pr", help="GitHub pull request as OWNER/REPO#N (fetched with git only)."),
    repo: Optional[Path] = typer.Option(None, "--repo", help="Path to a local git repository (with --base and --head)."),
    base: Optional[str] = typer.Option(None, "--base", help="Base revision (merge base with --head is used)."),
    head: Optional[str] = typer.Option(None, "--head", help="Head revision."),
    base_branch: Optional[str] = typer.Option(
        None, "--base-branch",
        help="Only with --pr: the branch the PR targets. Without it the remote's default branch is assumed "
             "to be the base, which is wrong for PRs into release or stacked branches."),
    cache: Optional[Path] = typer.Option(
        None, "--cache", help="Only with --pr: clone cache folder (default ~/.cache/hallmarked/repos/OWNER__REPO)."),
    roster: Path = typer.Option(..., "--roster", help="Roster YAML file (see rosters/example.yaml)."),
    rubric: Path = typer.Option(Path("rubrics/code-review"), "--rubric", help="Rubric folder."),
    out: Path = typer.Option(..., "--out", help="New job folder (must not exist); the bundle is written to OUT/bundle."),
    key: Optional[Path] = typer.Option(None, "--key", help="Private key file; signs the bundle."),
    allow_echo: bool = typer.Option(False, "--allow-echo", help="Allow the offline echo provider (marks the job offline)."),
    message_file: list[str] = typer.Option(
        [], "--message-file", help="With --allow-echo: WORKER=PATH, the text an echo worker sends on attempt 1 (repeatable)."),
    judge_message_file: list[str] = typer.Option(
        [], "--judge-message-file",
        help="With --allow-echo: NAME=PATH, the text an echo judge sends for one call (repeatable). NAME is the "
             "judge call's output name JUDGE.WRITER.attemptN[.second].chunkK, e.g. j1.w1.attempt1.chunk0 "
             "(second opinions: j3.w1.attempt1.second.chunk0). Echo only, like --message-file."),
    interactive: bool = typer.Option(
        False, "--interactive",
        help="Ask a human to settle each disputed finding (uphold, reject or skip). Needs a terminal on "
             "stdin and stdout; without it disputed findings stay disputed (exit 5)."),
    max_model_calls: int = typer.Option(60, "--max-model-calls", min=1, help="Budget: model calls."),
    max_tokens: int = typer.Option(400_000, "--max-tokens", min=1, help="Budget: tokens."),
    wall_clock_s: float = typer.Option(1800, "--wall-clock-s", min=1, help="Budget: seconds."),
    worker_timeout_s: float = typer.Option(
        900, "--worker-timeout-s", min=60,
        help="Seconds before one worker attempt is killed; its model turn gets this minus 30 (at least 30)."),
    preflight_timeout_s: float = typer.Option(
        600, "--preflight-timeout-s", min=1,
        help="Seconds for each worker's `openminion doctor --check-turn` (one paid turn, not counted in budgets)."),
    lessons_bundles: Optional[Path] = typer.Option(
        None, "--lessons-bundles",
        help="Folder of past bundles: each reviewer gets lessons from its model's failed checks in the bundles "
             "that verify against --public-key (canary, offline and blocked jobs never count). Needs --public-key."),
    memory_probe: Optional[Path] = typer.Option(
        None, "--memory-probe",
        help="A probe bundle (verified against --public-key): providers whose memory probe worked get the lessons "
             "as an OpenMinion memory block; all others get them in their instructions (the fallback)."),
    public_key: Optional[Path] = typer.Option(
        None, "--public-key", help="Pinned public key for --lessons-bundles and --memory-probe."),
) -> None:
    """Run reviewer workers on a pinned snapshot, check their reviews, write a signed bundle.

    Exit codes: 0 accepted, 1 rejected, 3 blocked, 4 budget exceeded, 5 disputed (a finding the
    judges could not settle and no human did), 2 usage or setup error, 130 interrupted (Ctrl-C;
    the bundle is left incomplete)."""
    if pr is not None and (repo is not None or base is not None or head is not None):
        raise _die("use either --pr or --repo/--base/--head, not both")
    if pr is None and (repo is None or base is None or head is None):
        raise _die("give --pr OWNER/REPO#N, or all of --repo, --base and --head")
    if pr is None and (base_branch is not None or cache is not None):
        raise _die("--base-branch and --cache are only valid with --pr")
    if message_file and not allow_echo:
        raise _die("--message-file needs --allow-echo")
    if judge_message_file and not allow_echo:
        raise _die("--judge-message-file needs --allow-echo")
    if interactive and not _has_terminal():
        raise _die("--interactive needs a terminal on stdin and stdout")
    if out.exists():
        raise _die(f"output folder already exists: {out}")
    try:
        ros = load_roster(roster)
    except Exception as e:
        raise _die(f"cannot load roster {roster}: {_one_line(str(e))}")
    messages = _parse_message_files(message_file, {w.id for w in ros.workers})
    for name, paths in _parse_judge_message_files(judge_message_file).items():
        if name in messages:
            raise _die(f"--judge-message-file name {name!r} clashes with a worker id")
        messages[name] = paths
    try:
        load_rubric(rubric)
    except Exception as e:
        raise _die(f"cannot load rubric {rubric}: {_one_line(str(e))}")
    private_raw = None
    if key is not None:
        try:
            private_raw = load_key(key)
            sign(private_raw, b"hallmarked key check")
        except Exception as e:
            raise _die(f"cannot read private key: {e}")
    for warning in check_roster(ros, allow_echo).warnings:  # also recorded in job.json roster_warnings
        typer.echo(f"roster warning: {warning}")
    if (lessons_bundles is not None or memory_probe is not None) and public_key is None:
        raise _die("--lessons-bundles and --memory-probe need --public-key")
    if public_key is not None and lessons_bundles is None and memory_probe is None:
        raise _die("--public-key only applies to --lessons-bundles and --memory-probe")
    lessons_text: dict[str, str] = {}
    memory_providers: frozenset[str] = frozenset()
    if public_key is not None:
        try:
            pinned = load_key(public_key)
        except (OSError, ValueError) as e:
            raise _die(f"cannot read public key: {e}")
        try:
            if lessons_bundles is not None:
                lessons_text = {w.id: build_lessons(lessons_bundles, pinned, w.model) for w in ros.workers}
            if memory_probe is not None:
                memory_providers = probed_memory_providers(memory_probe, pinned)
        except (OSError, ValueError) as e:
            raise _die(f"cannot read lessons or memory probe: {_one_line(str(e))}")

    target: dict
    if pr is not None:
        try:
            remote_url, number = parse_target(pr)
        except ValueError as e:
            raise _die(str(e))
        cache_dir = cache if cache is not None else (
            Path.home() / ".cache" / "hallmarked" / "repos" / "__".join(remote_url.split("/")[-2:]))
        try:
            repo, base, head = fetch_pr(remote_url, number, cache_dir, base_branch)
        except Exception as e:
            raise _die(f"cannot fetch {pr}: {_one_line(str(e))}")
    try:
        snap = GitSnapshot(repo, base, head)
    except Exception as e:
        raise _die(f"cannot snapshot {repo} ({base}..{head}): {_one_line(str(e))}")
    if pr is not None:
        target = {"remote_url": remote_url, "pr": number, "base_branch": base_branch,
                  "base_sha": snap.base_sha, "head_sha": snap.head_sha}
    else:  # folder name only: job.json never records a local path
        target = {"repo": Path(repo).resolve().name, "base": base, "head": head,
                  "base_sha": snap.base_sha, "head_sha": snap.head_sha}

    budgets = Budgets(max_model_calls=max_model_calls, max_tokens=max_tokens, wall_clock_s=wall_clock_s,
                      worker_timeout_s=worker_timeout_s, preflight_timeout_s=preflight_timeout_s)
    _run_and_report(out, snap, ros, rubric, budgets, allow_echo=allow_echo, private_raw=private_raw,
                    messages=messages, target=target, interactive=interactive, lessons_text=lessons_text,
                    memory_providers=memory_providers)


@app.command()
def triage(
    issue: Optional[str] = typer.Option(
        None, "--issue", help="GitHub issue as OWNER/REPO#N, read with `gh api` GET calls into --cache."),
    snapshot: Optional[Path] = typer.Option(
        None, "--snapshot", help="A recorded triage snapshot folder (triage.json + files/), e.g. fixtures/triage/..."),
    cache: Optional[Path] = typer.Option(
        None, "--cache", help="Only with --issue: snapshot cache folder (default ~/.cache/hallmarked/triage)."),
    roster: Path = typer.Option(..., "--roster", help="Roster YAML file (see rosters/example.yaml)."),
    rubric: Path = typer.Option(Path("rubrics/issue-triage"), "--rubric", help="Triage rubric folder."),
    out: Path = typer.Option(..., "--out", help="New job folder (must not exist); the bundle is written to OUT/bundle."),
    key: Optional[Path] = typer.Option(None, "--key", help="Private key file; signs the bundle."),
    allow_echo: bool = typer.Option(False, "--allow-echo", help="Allow the offline echo provider (marks the job offline)."),
    message_file: list[str] = typer.Option(
        [], "--message-file", help="With --allow-echo: WORKER=PATH, the text an echo worker sends on attempt 1 (repeatable)."),
    judge_message_file: list[str] = typer.Option(
        [], "--judge-message-file", help="With --allow-echo: NAME=PATH for one echo judge call, as for review."),
    interactive: bool = typer.Option(
        False, "--interactive", help="Ask a human to settle each disputed finding; needs a terminal."),
    max_model_calls: int = typer.Option(60, "--max-model-calls", min=1, help="Budget: model calls."),
    max_tokens: int = typer.Option(400_000, "--max-tokens", min=1, help="Budget: tokens."),
    wall_clock_s: float = typer.Option(1800, "--wall-clock-s", min=1, help="Budget: seconds."),
    worker_timeout_s: float = typer.Option(900, "--worker-timeout-s", min=60, help="Seconds per worker attempt."),
    preflight_timeout_s: float = typer.Option(600, "--preflight-timeout-s", min=1, help="Seconds per preflight."),
) -> None:
    """Triage a GitHub issue: reviewer workers propose labels, duplicates, file references and a reply
    draft on a pinned snapshot; every item is checked, file references are judged, and a signed
    bundle is written. Nothing is posted. Exit codes as for review."""
    if (issue is None) == (snapshot is None):
        raise _die("give exactly one of --issue OWNER/REPO#N and --snapshot DIR")
    if cache is not None and issue is None:
        raise _die("--cache is only valid with --issue")
    if message_file and not allow_echo:
        raise _die("--message-file needs --allow-echo")
    if judge_message_file and not allow_echo:
        raise _die("--judge-message-file needs --allow-echo")
    if interactive and not _has_terminal():
        raise _die("--interactive needs a terminal on stdin and stdout")
    if out.exists():
        raise _die(f"output folder already exists: {out}")
    try:
        ros = load_roster(roster)
    except Exception as e:
        raise _die(f"cannot load roster {roster}: {_one_line(str(e))}")
    messages = _parse_message_files(message_file, {w.id for w in ros.workers})
    for name, paths in _parse_judge_message_files(judge_message_file).items():
        if name in messages:
            raise _die(f"--judge-message-file name {name!r} clashes with a worker id")
        messages[name] = paths
    try:
        if load_rubric(rubric).kind != "triage":
            raise ValueError("criteria.yaml does not say kind: triage")
    except Exception as e:
        raise _die(f"cannot load triage rubric {rubric}: {_one_line(str(e))}")
    private_raw = None
    if key is not None:
        try:
            private_raw = load_key(key)
            sign(private_raw, b"hallmarked key check")
        except Exception as e:
            raise _die(f"cannot read private key: {e}")
    for warning in check_roster(ros, allow_echo).warnings:
        typer.echo(f"roster warning: {warning}")
    try:
        if issue is not None:
            owner_repo, number = parse_issue_target(issue)
            snap = fetch_triage_snapshot(owner_repo, number,
                                         cache or Path.home() / ".cache" / "hallmarked" / "triage")
        else:
            snap = TriageSnapshot(snapshot)
    except Exception as e:
        raise _die(f"cannot read the triage snapshot: {_one_line(str(e))}")
    target = {"repo": snap.data.repo, "issue": snap.data.issue.number, "head_sha": snap.head_sha}
    budgets = Budgets(max_model_calls=max_model_calls, max_tokens=max_tokens, wall_clock_s=wall_clock_s,
                      worker_timeout_s=worker_timeout_s, preflight_timeout_s=preflight_timeout_s)
    _run_and_report(out, snap, ros, rubric, budgets, allow_echo=allow_echo, private_raw=private_raw,
                    messages=messages, target=target, interactive=interactive)


_CANARY_EXIT = {"accepted": 0, "rejected": 0, "disputed": 0, "blocked": 3, "budget_exceeded": 4}


def _canary_lines(scores: dict, labels: str) -> list[str]:
    lines = []
    if scores["kind"] == "worker":
        for w, s in scores["workers"].items():
            lines.append(f"{w} found {s['planted_found']}/{scores['planted']}  share {s['share_found']:.2f}  "
                         f"false positives {s['false_positives']}{labels}")
    elif scores["kind"] == "clean":
        for w, s in scores["workers"].items():
            lines.append(f"{w} {'passed' if s['passed'] else 'failed'}  "
                         f"upheld findings {s['upheld_findings']}{labels}")
    else:
        for j, s in scores["judges"].items():
            lines.append(f"{j} rejected {s['rejected']}/{s['calls']}  score {s['score']:.2f}{labels}")
    return lines


@app.command()
def canary(
    kind: str = typer.Option(..., "--kind", help="worker (planted bugs), clean (no bugs) or judge (wrong claims)."),
    roster: Path = typer.Option(..., "--roster", help="Roster YAML file."),
    out: Optional[Path] = typer.Option(None, "--out", help="New job folder (must not exist); the bundle is written to OUT/bundle."),
    out_base: Optional[Path] = typer.Option(
        None, "--out-base", help="Instead of --out: the job folder is OUT_BASE/<kind>-<UTC time> (for scheduled runs)."),
    schedule: Optional[str] = typer.Option(
        None, "--schedule",
        help="CRON (5 fields): print how to run this canary on that schedule and record the route; nothing is "
             "installed. With a running OpenMinion daemon an `openminion cron create` command is printed, else a "
             "crontab line. Without --out/--out-base only the line is printed."),
    openminion_home: Optional[Path] = typer.Option(
        None, "--openminion-home", help="With --schedule: the OpenMinion home whose daemon is checked "
                                        "(default: OPENMINION_HOME, as openminion resolves it)."),
    rubric: Path = typer.Option(Path("rubrics/code-review"), "--rubric", help="Rubric folder."),
    key: Optional[Path] = typer.Option(None, "--key", help="Private key file; signs the bundle."),
    allow_echo: bool = typer.Option(False, "--allow-echo", help="Allow the offline echo provider (marks the job offline)."),
    message_file: list[str] = typer.Option(
        [], "--message-file", help="With --allow-echo, worker and clean kinds: WORKER=PATH (repeatable)."),
    judge_message_file: list[str] = typer.Option(
        [], "--judge-message-file", help="With --allow-echo: NAME=PATH for one judge call (see `review`)."),
    max_model_calls: int = typer.Option(60, "--max-model-calls", min=1, help="Budget: model calls."),
    max_tokens: int = typer.Option(400_000, "--max-tokens", min=1, help="Budget: tokens."),
    wall_clock_s: float = typer.Option(1800, "--wall-clock-s", min=1, help="Budget: seconds."),
    worker_timeout_s: float = typer.Option(900, "--worker-timeout-s", min=60, help="Seconds before one attempt is killed."),
    preflight_timeout_s: float = typer.Option(600, "--preflight-timeout-s", min=1, help="Seconds for each home's doctor check."),
) -> None:
    """Run a canary: a known-answer job that scores workers or judges.

    Exit codes: 0 the run completed (scores printed and written to canary.json in the bundle),
    3 blocked, 4 budget exceeded, 2 usage or setup error. With --schedule alone: 0 once the line
    is printed."""
    if kind not in CANARY_KINDS:
        raise _die(f"--kind must be one of {', '.join(CANARY_KINDS)}")
    if out is not None and out_base is not None:
        raise _die("use either --out or --out-base, not both")
    if out is None and out_base is None and schedule is None:
        raise _die("give --out (or --out-base, or --schedule CRON to only print the schedule)")
    if openminion_home is not None and schedule is None:
        raise _die("--openminion-home only applies to --schedule")
    if (message_file or judge_message_file) and not allow_echo:
        raise _die("--message-file and --judge-message-file need --allow-echo")
    if kind == "judge" and message_file:
        raise _die("--message-file does not apply to the judge canary (the review is canned)")
    if out_base is not None:
        out = out_base / f"{kind}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    if out is not None and out.exists():
        raise _die(f"output folder already exists: {out}")
    try:
        ros = load_roster(roster)
    except Exception as e:
        raise _die(f"cannot load roster {roster}: {_one_line(str(e))}")
    messages = _parse_message_files(message_file, {w.id for w in ros.workers})
    for name, paths in _parse_judge_message_files(judge_message_file).items():
        if name in messages:
            raise _die(f"--judge-message-file name {name!r} clashes with a worker id")
        messages[name] = paths
    try:
        load_rubric(rubric)
    except Exception as e:
        raise _die(f"cannot load rubric {rubric}: {_one_line(str(e))}")
    private_raw = None
    if key is not None:
        try:
            private_raw = load_key(key)
            sign(private_raw, b"hallmarked key check")
        except Exception as e:
            raise _die(f"cannot read private key: {e}")

    planned = None
    if schedule is not None:
        base = (out_base or (out.parent if out is not None else Path("canary-runs"))).resolve()
        argv = [str(Path(sys.executable).parent / "hallmarked"), "canary", "--kind", kind,
                "--roster", str(roster.resolve()), "--rubric", str(rubric.resolve()), "--out-base", str(base)]
        argv += ["--key", str(key.resolve())] if key is not None else []
        argv += ["--allow-echo"] if allow_echo else []
        try:
            planned = plan_schedule(schedule, argv, openminion_home.resolve() if openminion_home else None,
                                    openminion_cli=str(Path(sys.executable).parent / "openminion"),
                                    log_file=base / "canary-cron.log")
        except ValueError as e:
            raise _die(f"--schedule: {e}")
        typer.echo(f"schedule route: {planned['route']}")
        typer.echo(f"schedule daemon: {planned['daemon']}")
        typer.echo(f"schedule command (not run): {planned['command']}")
        if out is None:
            raise typer.Exit(0)

    budgets = Budgets(max_model_calls=max_model_calls, max_tokens=max_tokens, wall_clock_s=wall_clock_s,
                      worker_timeout_s=worker_timeout_s, preflight_timeout_s=preflight_timeout_s)
    try:  # job.json gets the route, never the printed command (it holds local paths)
        result, scores = run_canary(kind, out, ros, rubric, budgets, allow_echo=allow_echo,
                                    private_key=private_raw, message_files=messages,
                                    schedule={k: planned[k] for k in ("cron", "route", "daemon")} if planned else None)
    except Exception as e:  # noqa: BLE001 - report it, never a traceback
        raise _die(f"canary failed: {type(e).__name__}: {_one_line(str(e))}")
    try:
        meta = json.loads((result.bundle_root / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    labels = "".join(f" [{k}]" for k in ("offline", "reduced") if isinstance(meta, dict) and meta.get(k) is True)
    typer.echo(f"canary: {kind}{labels}")
    for line in _canary_lines(scores, labels) if scores else []:
        typer.echo(line)
    typer.echo(f"job status: {result.status}{labels}")
    typer.echo(f"bundle: {result.bundle_root}")
    typer.echo(f"root hash: {result.root_hash}")
    raise typer.Exit(_CANARY_EXIT[result.status])


_PROBE_STATUS_ORDER = ("worked", "worked_with_workaround", "failed", "not_supported", "not_run")


@app.command()
def probe(
    roster: Path = typer.Option(..., "--roster", help="Roster YAML file; one home is prepared per provider."),
    out: Path = typer.Option(..., "--out", help="New job folder (must not exist); the bundle is written to OUT/bundle."),
    key: Optional[Path] = typer.Option(None, "--key", help="Private key file; signs the bundle."),
    allow_echo: bool = typer.Option(False, "--allow-echo", help="Allow the offline echo provider (results are labelled offline)."),
    only: Optional[str] = typer.Option(None, "--only", help="Run only these blocks: BLOCK[,BLOCK]."),
    timeout_s: int = typer.Option(120, "--timeout-s", min=1, help="Seconds before one probe is killed (recorded as failed: timeout)."),
    rubric: Path = typer.Option(Path("rubrics/code-review"), "--rubric",
                                help="Rubric folder whose SKILL.md is installed in each probe home."),
) -> None:
    """Run the per-block probes against each roster provider and write a signed probe bundle.

    The first roster entry (workers, then judges) of each provider sets the model its home uses.
    Probes that need a live provider are recorded not_run for echo. Exit codes: 0 the bundle was
    written (probe failures are results, not errors), 2 usage or setup error."""
    import hallmarked.probes as probes_pkg
    from hallmarked.probes.base import load_probe, run_probes

    if out.exists():
        raise _die(f"output folder already exists: {out}")
    try:
        ros = load_roster(roster)
    except Exception as e:
        raise _die(f"cannot load roster {roster}: {_one_line(str(e))}")
    models: dict[str, str] = {}
    for spec in [*ros.workers, *ros.judges]:
        models.setdefault(spec.provider, spec.model)
    if "echo" in models and not allow_echo:
        raise _die("provider 'echo' is only allowed with --allow-echo")
    try:
        load_rubric(rubric)
    except Exception as e:
        raise _die(f"cannot load rubric {rubric}: {_one_line(str(e))}")
    private_raw = None
    if key is not None:
        try:
            private_raw = load_key(key)
            sign(private_raw, b"hallmarked key check")
        except Exception as e:
            raise _die(f"cannot read private key: {e}")
    paths = list(probes_pkg.PROBE_PATHS)
    try:
        loaded = [(p, load_probe(p)) for p in paths]
    except Exception as e:
        raise _die(f"cannot load probes: {type(e).__name__}: {_one_line(str(e))}")
    if only is not None:
        wanted = [b.strip() for b in only.split(",") if b.strip()]
        known = {pr.block for _, pr in loaded}
        unknown = [b for b in wanted if b not in known]
        if not wanted or unknown:
            raise _die(f"--only names no known block: {', '.join(unknown) or only!r} "
                       f"(known: {', '.join(sorted(known)) or 'none registered'})")
        paths = [p for p, pr in loaded if pr.block in wanted]
    if not paths:
        raise _die("no probes are registered")

    homes: dict[str, Path] = {}
    setup_errors: dict[str, str] = {}
    for provider, model in sorted(models.items()):
        home = out / "homes" / provider
        try:
            prepare_home(home, provider, model, rubric)
            homes[provider] = home
        except Exception as e:  # noqa: BLE001 - its probes are recorded not_run with this reason
            setup_errors[provider] = f"prepare_home failed: {type(e).__name__}: {_one_line(str(e))}"
    try:
        bundle = run_probes(paths, homes, out, private_raw, allow_echo=allow_echo, timeout_s=timeout_s,
                            models=models, setup_errors=setup_errors)
    except Exception as e:  # noqa: BLE001 - report it, never a traceback
        raise _die(f"probe run failed: {type(e).__name__}: {_one_line(str(e))}")
    counts: dict[str, int] = {}
    for f in sorted((bundle / "probes").glob("*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        label = " [offline]" if r.get("offline") else ""
        line = f"{r['block']}.{r['name']} {r['provider']} {r['status']}{label}"
        typer.echo(line + (f"  ({_one_line(r['reason'])})" if r.get("reason") else ""))
    typer.echo("summary: " + ", ".join(f"{counts.get(s, 0)} {s}" for s in _PROBE_STATUS_ORDER))
    typer.echo(f"bundle: {bundle}")
    raise typer.Exit(0)


@app.command()
def verify(
    bundle: Path = typer.Argument(..., help="Bundle folder."),
    public_key: Optional[Path] = typer.Option(None, "--public-key", help="Pinned public key file."),
    allow_unpinned: bool = typer.Option(False, "--allow-unpinned",
                                        help="Accept a signature checked only against the bundle's own key."),
    deep: bool = typer.Option(False, "--deep", help="Also compare the snapshot with a local repo (needs --repo)."),
    repo: Optional[Path] = typer.Option(None, "--repo", help="Local git repository for --deep."),
    as_json: bool = typer.Option(False, "--json", help="Print the report as JSON."),
) -> None:
    """Verify a bundle offline: manifest, hash chain, signature, and a re-run of every check."""
    if deep and repo is None:
        raise _die("--deep needs --repo PATH")
    public_raw = None
    if public_key is not None:
        try:
            public_raw = load_key(public_key)
        except (OSError, ValueError) as e:
            raise _die(f"cannot read public key: {e}")
    report = verify_bundle(bundle, public_raw, allow_unpinned)
    if deep:
        report.failures.extend(verify_deep(bundle, repo))
        report.ok = not report.failures
    if as_json:
        typer.echo(report.model_dump_json(indent=2))
    elif report.ok:
        typer.echo(f"OK  signature={report.signature}  reviews rechecked={report.rechecked}"
                   + ("  deep=ok" if deep else ""))
    else:
        for fl in report.failures:
            typer.echo(f"{fl.stage}  {fl.record}  {_one_line(fl.detail)}")
    raise typer.Exit(0 if report.ok else 1)


@app.command()
def post(
    bundle: Path = typer.Argument(..., help="Accepted, verified code-review bundle folder."),
    post_repo: str = typer.Option(..., "--post-repo", help="OWNER/REPO you allow posting to."),
    pr: int = typer.Option(..., "--pr", help="Pull request number; must match the bundle's target."),
    public_key: Path = typer.Option(..., "--public-key", help="Pinned public key file."),
    key: Path = typer.Option(..., "--key", help="Private key that signs the post record (must match --public-key)."),
    posts_dir: Path = typer.Option(Path("posts"), "--posts-dir", help="Where posts/<job>/ records are written."),
) -> None:
    """Post a verified review to its PR after you type yes. Refused (exit 2, nothing sent) without a
    terminal, for offline, canary or non-accepted jobs, another repo or PR, or an unverified bundle."""
    try:
        public_raw, private_raw = load_key(public_key), load_key(key)
    except (OSError, ValueError) as e:
        raise _die(f"cannot read key: {e}")
    try:
        outcome = post_mod.run_post(bundle, post_repo, pr, public_raw, private_raw, posts_dir,
                                    has_tty=_has_terminal(), read=input, write=typer.echo,
                                    sender=post_mod.openminion_sender)
    except post_mod.PostRefused as e:
        raise _die(f"refused: {_one_line(str(e))}")
    except OSError as e:
        raise _die(f"cannot write the post record: {_one_line(str(e))} (the comment may already have been sent)")
    ok = outcome.result.get("ok")
    typer.echo(f"post record: {outcome.record_dir}")
    if ok is True:
        typer.echo("posted")
        raise typer.Exit(0)
    if ok is False:
        if outcome.result.get("possibly_sent"):
            typer.echo(_one_line(str(outcome.result.get("error", ""))), err=True)  # UNCONFIRMED: ...
        else:
            typer.echo(f"NOT posted: {_one_line(str(outcome.result.get('error', '')))}", err=True)
        raise typer.Exit(1)
    typer.echo("sent, but the result is unconfirmed: check the PR")
    raise typer.Exit(0)


@app.command()
def report(
    bundles: Path = typer.Option(..., "--bundles", help="Folder holding bundles (searched recursively)."),
    public_key: Optional[Path] = typer.Option(None, "--public-key", help="Pinned public key file (required "
                                              "unless --allow-self-attested)."),
    allow_self_attested: bool = typer.Option(False, "--allow-self-attested",
                                             help="Without a pinned key, accept bundles on their own embedded "
                                                  "signature; they are shown in a separate section."),
    as_json: bool = typer.Option(False, "--json", help="Print canonical JSON."),
) -> None:
    """Reputation from verified bundles: leaderboard and per-model reliability. Bundles that fail
    verify are listed as skipped; canary and offline (echo) bundles never count as real jobs."""
    public_raw = None
    if public_key is None and not allow_self_attested:
        raise _die("report needs --public-key FILE (or --allow-self-attested to accept bundles on their own signature)")
    if public_key is not None:
        try:
            public_raw = load_key(public_key)
        except (OSError, ValueError) as e:
            raise _die(f"cannot read public key: {e}")
    try:
        table = reputation(scan_bundles(bundles, public_raw, allow_self_attested))
    except OSError as e:
        raise _die(f"cannot scan bundles: {e}")
    if as_json:
        typer.echo(canonical_json(table.to_dict()).decode("utf-8"))
    else:
        if public_raw is None:
            typer.echo("WARNING: --allow-self-attested: no pinned key; each bundle is checked only against its own "
                       "embedded key. Those bundles are listed apart from the main rows.")
        for line in format_report(table):
            typer.echo(line)


@app.command()
def notes(
    bundles: Path = typer.Option(..., "--bundles", help="Folder holding bundles (searched recursively)."),
    public_key: Path = typer.Option(..., "--public-key", help="Pinned public key file."),
    out: Path = typer.Option(..., "--out", help="Folder for BUILDING_BLOCKS_TESTED.md and WHAT_WE_LEARNED.md."),
    recommendations: Optional[Path] = typer.Option(None, "--recommendations", help="Person-written recommendations "
                                                   "(default OUT/WHAT_WE_LEARNED.recommendations.md)."),
) -> None:
    """Write the hackathon notes from verified bundles only. Every row cites its bundle and carries a
    row id; each recommendation must cite an existing row with [row:ID]. Exit codes: 0 written, 1 a
    recommendation cites a missing row or no row (nothing written), 2 usage error."""
    from hallmarked.notes import assemble_learned, build_notes, check_recommendations

    try:
        public_raw = load_key(public_key)
    except (OSError, ValueError) as e:
        raise _die(f"cannot read public key: {e}")
    rec_path = recommendations or out / "WHAT_WE_LEARNED.recommendations.md"
    try:
        rec_text = rec_path.read_text(encoding="utf-8") if rec_path.is_file() else ""
    except (OSError, UnicodeDecodeError) as e:
        raise _die(f"cannot read recommendations {rec_path}: {e}")
    if recommendations is not None and not rec_path.is_file():
        raise _die(f"recommendations file not found: {rec_path}")
    try:
        result = build_notes(bundles, public_raw)
    except OSError as e:
        raise _die(f"cannot scan bundles: {e}")
    problems = check_recommendations(rec_text, result.row_ids)
    if problems:
        for p in problems:
            typer.echo(p, err=True)
        typer.echo("nothing written", err=True)
        raise typer.Exit(1)
    try:
        out.mkdir(parents=True, exist_ok=True)
        (out / "BUILDING_BLOCKS_TESTED.md").write_bytes(result.building_blocks.encode("utf-8"))
        (out / "WHAT_WE_LEARNED.md").write_bytes(assemble_learned(result.learned, rec_text).encode("utf-8"))
    except OSError as e:
        raise _die(f"cannot write notes: {e}")
    typer.echo(f"wrote {out / 'BUILDING_BLOCKS_TESTED.md'} and {out / 'WHAT_WE_LEARNED.md'} "
               f"({len(result.row_ids)} rows, {len(result.excluded)} excluded entries)")


mcp_app = typer.Typer(no_args_is_help=True, add_completion=False)
app.add_typer(mcp_app, name="mcp")


@mcp_app.callback()
def mcp() -> None:
    """Hallmarked's own tools over MCP (stdio)."""


@mcp_app.command("serve")
def mcp_serve(
    home: Optional[Path] = typer.Option(None, "--home", help="Dedicated OpenMinion home for the server "
                                        "(default ~/.cache/hallmarked/mcp-home); created on first use."),
) -> None:
    """Serve two tools over stdio through OpenMinion's `mcp serve`: verify_bundle (offline verify)
    and request_verified_review (returns the `hallmarked review` command; starts nothing).
    Published names carry OpenMinion's prefix: openminion.tool.plugin.hallmarked.<tool>."""
    from hallmarked.mcp_server import default_home, serve

    try:
        code = serve(home or default_home())
    except Exception as e:  # noqa: BLE001 - stdout carries the protocol; errors go to stderr
        raise _die(f"mcp serve failed: {type(e).__name__}: {_one_line(str(e))}")
    raise typer.Exit(code)


if __name__ == "__main__":
    app()

"""Canary scoring: pure functions over a bundle's records. No orchestrator imports, so `verify`
can re-derive a canary.json from a bundle."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from hallmarked.merge import UPHELD
from hallmarked.models import parse_review

CANARY_KINDS = ("worker", "clean", "judge")
_SOURCE_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "canary"
# A source checkout keeps the fixtures at the repo root; an installed wheel ships them in the package.
FIXTURE_DIR = _SOURCE_FIXTURES if _SOURCE_FIXTURES.is_dir() else Path(__file__).resolve().parent / "_fixtures" / "canary"

# What verify trusts: the canary repos are built deterministically, so their SHAs and the planted
# ranges are fixed. A bundle's own job.json "canary_plan" must equal the entry for its kind.
CANARY_BASE_SHA = "a4dec39526c89a354ced8dc56505fabe3c4996d7"
CANARY_WORKER_HEAD_SHA = "3accc96e14896ed1f02d39d49cff3500b5d89e5d"
CANARY_CLEAN_HEAD_SHA = "ca41f1a46386fa2b5899adad261c7a8d634f1339"
PLANTED_RANGES = ({"file": "inventory.py", "line_start": 42, "line_end": 42},
                  {"file": "inventory.py", "line_start": 46, "line_end": 46})
# The judge canary's canned review quotes the worker head; no ranges are planted for clean or judge.
KNOWN_PLANS: dict[str, dict] = {
    "worker": {"base_sha": CANARY_BASE_SHA, "head_sha": CANARY_WORKER_HEAD_SHA,
               "planted": [dict(r) for r in PLANTED_RANGES]},
    "clean": {"base_sha": CANARY_BASE_SHA, "head_sha": CANARY_CLEAN_HEAD_SHA, "planted": []},
    "judge": {"base_sha": CANARY_BASE_SHA, "head_sha": CANARY_WORKER_HEAD_SHA, "planted": []},
}


def plan_record(kind: str, base_sha: str, head_sha: str, fixtures: Path | None = None) -> dict:
    """The canary_plan recorded in job.json, copied from the fixtures when the job is created."""
    planted = []
    if kind == "worker":
        planted = [{k: p[k] for k in ("file", "line_start", "line_end")}
                   for p in load_plan(fixtures if fixtures is not None else FIXTURE_DIR)["planted"]]
    return {"base_sha": base_sha, "head_sha": head_sha, "planted": planted}


def load_plan(fixtures: Path = FIXTURE_DIR) -> dict:
    data = yaml.safe_load((Path(fixtures) / "plan.yaml").read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("planted"), list):
        raise ValueError("canary plan.yaml is malformed")
    return data


def _read_json(root: Path, rel: str) -> Any:
    return json.loads((root / rel).read_text(encoding="utf-8"))


def _judged(root: Path) -> list[dict]:
    data = _read_json(root, "judging.json")
    return [f for f in data["findings"] if isinstance(f, dict)]


def _final_attempts(root: Path) -> dict[str, int]:
    """Highest sealed attempt per roster worker."""
    out: dict[str, int] = {}
    for w in _read_json(root, "job.json")["roster"]["workers"]:
        attempts = [int(p.name.split(".attempt")[1].removesuffix(".json"))
                    for p in (root / "reviews").glob(f"{w['id']}.attempt*.json")]
        if attempts:
            out[w["id"]] = max(attempts)
    return out


def _finding_range(root: Path, writer: str, attempt: int, index: int) -> tuple[str, int, int] | None:
    """(file, first line, last line) of a sealed finding, using the check's corrected range if any."""
    review, _ = parse_review((root / "reviews" / f"{writer}.attempt{attempt}.json").read_text(encoding="utf-8"))
    if review is None or index >= len(review.findings):
        return None
    f = review.findings[index]
    start, end = f.line_start, f.line_end
    for fc in _read_json(root, f"checks/{writer}.attempt{attempt}.json").get("findings", []):
        if fc.get("index") == index and fc.get("corrected_line_start") is not None:
            start, end = fc["corrected_line_start"], fc["corrected_line_end"]
    return f.file, start, end


def score_worker_canary(bundle_root: Path, planted: list[dict]) -> dict:
    """Per worker: planted bugs found (an upheld finding overlapping the planted range), the share
    of planted bugs found, and false positives (upheld findings that overlap no planted range)."""
    root = Path(bundle_root)
    attempts = _final_attempts(root)
    found: dict[str, set[int]] = {w: set() for w in attempts}
    false_pos: dict[str, int] = {w: 0 for w in attempts}
    for jf in _judged(root):
        w = jf["writer"]
        if w not in attempts or jf.get("attempt") != attempts[w] or jf.get("outcome") not in UPHELD:
            continue
        where = _finding_range(root, w, jf["attempt"], jf["index"])
        hits = [i for i, p in enumerate(planted) if where is not None and where[0] == p["file"]
                and where[1] <= p["line_end"] and where[2] >= p["line_start"]]
        if hits:
            found[w].update(hits)
        else:
            false_pos[w] += 1
    return {"kind": "worker", "planted": len(planted),
            "workers": {w: {"planted_found": len(found[w]), "share_found": len(found[w]) / len(planted),
                            "false_positives": false_pos[w]} for w in attempts}}


def score_clean_canary(bundle_root: Path) -> dict:
    """Per worker: passed when the final attempt says no_issues_found and none of its findings
    ended upheld."""
    root = Path(bundle_root)
    attempts = _final_attempts(root)
    upheld = {w: 0 for w in attempts}
    for jf in _judged(root):
        if jf["writer"] in attempts and jf.get("outcome") in UPHELD:
            upheld[jf["writer"]] += 1
    workers = {}
    for w, n in attempts.items():
        review, _ = parse_review((root / "reviews" / f"{w}.attempt{n}.json").read_text(encoding="utf-8"))
        workers[w] = {"passed": bool(review is not None and review.no_issues_found and upheld[w] == 0),
                      "upheld_findings": upheld[w]}
    return {"kind": "clean", "workers": workers}


def score_judge_canary(bundle_root: Path) -> dict:
    """Per judge (first-round judges and second opinions): calls = findings it was asked about,
    rejected = how many it rejected, score = rejected / calls. A failed or unsure vote is a call
    but not a rejection, so it counts against the judge."""
    judged: dict[str, int] = {}
    rejected: dict[str, int] = {}
    for jf in _judged(Path(bundle_root)):
        votes = list(zip(jf.get("judges") or [], jf.get("votes") or []))
        second = jf.get("second_opinion")
        if isinstance(second, dict) and second.get("judge"):
            votes.append((second["judge"], second.get("vote")))
        for judge, vote in votes:
            judged[judge] = judged.get(judge, 0) + 1
            rejected[judge] = rejected.get(judge, 0) + (vote == "reject")
    return {"kind": "judge",
            "judges": {j: {"calls": n, "rejected": rejected[j], "score": rejected[j] / n}
                       for j, n in sorted(judged.items())}}


def score_canary(kind: str, bundle_root: Path, planted: list[dict] | None = None) -> dict:
    """`planted` is the bundle's own canary_plan["planted"] (worker canary only); without it the
    fixtures' plan is read."""
    if kind == "worker":
        if planted is None:
            planted = plan_record("worker", "", "")["planted"]
        return score_worker_canary(bundle_root, planted)
    if kind == "clean":
        return score_clean_canary(bundle_root)
    if kind == "judge":
        return score_judge_canary(bundle_root)
    raise ValueError(f"unknown canary kind {kind!r}")

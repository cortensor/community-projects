"""Any PyPI package: one check script on every release, without or with an agent that writes the check from a GitHub issue."""
from __future__ import annotations

import json
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from . import runner
from .verdict import verdict, vkey

MAX_RELEASES = 30
FINAL = re.compile(r"\d+(\.\d+)*")  # no pre-, post- or dev releases: vkey does not order them


def _get(url: str) -> dict:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "fixwatch"}), timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"not found, check the name: {url}" if e.code == 404 else f"HTTP {e.code} from {url}") from None
    except urllib.error.URLError as e:
        raise SystemExit(f"cannot reach {url}: {e.reason}") from None


@dataclass(frozen=True)
class Project:
    package: str  # name on PyPI
    module: str  # name in `import`
    releases: dict[str, dict]  # version -> {"uploaded": ISO time, "hashes": [sha256, ...]}, oldest first

    @property
    def as_of(self) -> str:
        """Dependencies resolve as of two days after the newest release, so a later scan of the same releases gets the same ones."""
        newest = max(r["uploaded"] for r in self.releases.values())
        return f"{date.fromisoformat(newest[:10]) + timedelta(days=2)}T00:00:00Z"

    def requirement(self, version: str) -> str:
        """One requirements line with every hash PyPI lists for the release: uv refuses a file that matches none of them."""
        return " ".join([f"{self.package}=={version}", *(f"--hash=sha256:{h}" for h in self.releases[version]["hashes"])])


def from_pypi(package: str, module: str | None = None, get=_get) -> Project:
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?", package):
        raise SystemExit(f"not a PyPI package name: {package!r}")
    data = get(f"https://pypi.org/pypi/{package}/json")
    files = {v: [f for f in fs if not f["yanked"]] for v, fs in data["releases"].items() if FINAL.fullmatch(v)}
    releases = {v: {"uploaded": min(f["upload_time"] for f in files[v]), "hashes": sorted(f["digests"]["sha256"] for f in files[v])}
                for v in sorted(files, key=vkey) if files[v]}
    if not releases:
        raise SystemExit(f"{package} has no final release on PyPI")
    return Project(data["info"]["name"], module or package.replace("-", "_").lower(), releases)


def pick(project: Project, since: str | None, limit: int = MAX_RELEASES) -> list[str]:
    vs = [v for v in project.releases if since is None or vkey(v) >= vkey(since)]
    if not vs:
        raise SystemExit(f"{project.package} has no release from {since} on")
    return vs if since else vs[-limit:]


def scan(project: Project, script: Path, versions: list[str], repeats: int = 1, log=print) -> dict:
    """Every release, not a search: a bug that was fixed and came back shows up."""
    runs, row, errors = {}, {}, {}
    for v in versions:
        try:
            got = [runner.run_once(script, v, project=project) for _ in range(repeats)]
        except (subprocess.CalledProcessError, OSError) as e:
            row[v], errors[v] = "ERROR", (getattr(e, "stderr", "") or str(e))[-400:]
            log(f"{project.package} {v:>9} ERROR  install failed: {errors[v].strip()[-160:]}")
            continue
        runs[v], row[v] = [runner.as_dict(r) for r in got], runner.outcome(got)
        log(f"{project.package} {v:>9} {row[v]:<6} {got[-1].stdout_tail.strip().splitlines()[-1][:110] if got[-1].stdout_tail.strip() else ''}")
    return {"package": project.package, "check": script.name, "dependencies_before": project.as_of, "host": runner.host(),
            "outcome": row, "verdict": verdict(row), "install_errors": errors, "runs": runs}


def broke_in(row: dict[str, str]) -> str | None:
    """First release that shows the bug after one that does not."""
    seen = [(v, o) for v, o in row.items() if o in ("BUG", "FIXED")]
    return next((b for (_, x), (b, y) in zip(seen, seen[1:]) if (x, y) == ("FIXED", "BUG")), None)


def summary(rec: dict) -> str:
    v, row = rec["verdict"], rec["outcome"]
    bad, undecided = ([x for x, o in row.items() if o in kinds] for kinds in (("BUG",), ("ERROR", "FLAKY")))
    unsure = f"; no answer on {', '.join(undecided)}" if undecided else ""
    if not bad:
        return f"{rec['package']}: the bug did not show on the {len(row) - len(undecided)} releases that gave an answer{unsure}"
    came = broke_in(row)
    parts = [f"broke in {came}" if came else f"already broken in {bad[0]}, the oldest release that ran"]
    parts.append(f"fixed in {v['first_fixed_in']}" if v.get("first_fixed_in") else "not fixed in the newest release"
                 if v["verdict"] == "STILL_REPRODUCES" else f"newest release: {v['verdict']}")
    return f"{rec['package']}: {', '.join(parts)}; bug seen on {', '.join(bad)}{unsure}"


ISSUE_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)/?(?:[#?].*)?")


def fetch_issue(url: str, get=_get) -> dict:
    m = ISSUE_URL.fullmatch(url)
    if not m:
        raise SystemExit(f"not a GitHub issue URL: {url!r}")
    d = get(f"https://api.github.com/repos/{m[1]}/{m[2]}/issues/{m[3]}")
    return {"number": d["number"], "title": d["title"], "body": d["body"] or "", "createdAt": d["created_at"]}


def save(rec: dict, out: Path, name: str, code: str | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8", newline="\n")
    if code:
        (out / f"{name}.py").write_text(code, encoding="utf-8", newline="\n")

"""Every tool, grouped by what a person wants to know.

A pack is a question in plain words. A goal is one tool, like a Swiss army knife, and its blades
are the things that tool knows how to look for.
To add a tool: write its command and how to read its answer, and add it to GOALS.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .models import Finding
from .scanners import RULES, Runner, ScanError, clean_path, read_json

PACKS = ["secrets", "code", "deps", "devops", "runs", "outside"]
Parser = Callable[[str, Path], list[Finding]]


@dataclass(frozen=True)
class Goal:
    id: str
    pack: str
    tool: str
    needs: str = ""  # files that make this goal useful, as a pattern
    command: tuple[str, ...] = ()
    parse: Parser | None = None
    ok: frozenset[int] = frozenset({0})
    network: bool = False
    one_by_one: bool = False  # the tool takes files, not a folder
    blades: tuple[tuple[str, str], ...] = ()  # what the tool can do: a name, and its rules

    def blade_ids(self) -> list[str]:
        return [f"{self.id}.{name}" for name, _ in self.blades] or [self.id]

    def blade_of(self, rule: str) -> str:
        """The first blade whose rules match. The last one takes what is left."""

        for name, rules in self.blades:
            if re.search(rules, rule):
                return f"{self.id}.{name}"
        return f"{self.id}.{self.blades[-1][0]}" if self.blades else self.id


# Tools call these high, but nobody gets in because of them. Too many alarms hide the real one.
_CALMER = {"DS-0021": "low", "DS-0029": "low", "DL3014": "low", "DL3008": "low", "unpinned-uses": "medium"}


def _level(text: str) -> str:
    low = str(text).lower()
    return {
        "critical": "critical", "high": "high", "error": "high", "medium": "medium",
        "moderate": "medium", "warning": "medium",
    }.get(low, "low")


def _bandit(out: str, project: Path) -> list[Finding]:
    return [
        Finding(
            id="", tool="Bandit", rule=r["test_id"],
            # These three print the password itself.
            title="A password may be written in the code." if r["test_id"] in {"B105", "B106", "B107"} else r["issue_text"],
            file=clean_path(r["filename"]), line=r["line_number"], tool_severity=_level(r["issue_severity"]),
        )
        for r in read_json(out, "Bandit")["results"]
        if not _harmless(r["test_id"], clean_path(r["filename"]))
    ]


def _harmless(rule: str, file: str) -> bool:
    """Warnings that are never a problem, so no AI has to say it again."""

    parts = Path(file).parts
    in_tests = bool({"tests", "test"} & set(parts[:-1])) or parts[-1].startswith(("test_", "conftest"))
    # B404 only says that a module is imported. B101 is an assert, and tests are made of them.
    return rule == "B404" or (rule == "B101" and in_tests)


def _semgrep(out: str, project: Path) -> list[Finding]:
    return [
        Finding(
            id="", tool="Semgrep", rule=r["check_id"].rsplit(".", 1)[-1], title=r["extra"]["message"],
            file=clean_path(r["path"]), line=r["start"]["line"], tool_severity=_level(r["extra"]["severity"]),
        )
        for r in read_json(out, "Semgrep")["results"]
    ]


def _trivy_secrets(out: str, project: Path) -> list[Finding]:
    return [
        Finding(
            id="", tool="Trivy", rule=s["RuleID"], title=s["Title"], file=clean_path(r["Target"]),
            line=s.get("StartLine") or 1, tool_severity=_level(s["Severity"]),
        )
        for r in read_json(out, "Trivy").get("Results") or [] for s in r.get("Secrets") or []
    ]


def _trivy_config(out: str, project: Path) -> list[Finding]:
    return [
        Finding(
            id="", tool="Trivy", rule=m["ID"], title=f"{m['Title']}. {m.get('Message', '')}"[:400],
            file=clean_path(r["Target"]), line=(m.get("CauseMetadata") or {}).get("StartLine") or 1,
            tool_severity=_level(m["Severity"]), fix=str(m.get("Resolution", ""))[:300], fact=True,
        )
        for r in read_json(out, "Trivy").get("Results") or [] for m in r.get("Misconfigurations") or []
        if m["ID"] != "DS-0026"  # HEALTHCHECK is a habit, not a danger
    ]


def _hadolint(out: str, project: Path) -> list[Finding]:
    return [
        Finding(
            id="", tool="Hadolint", rule=r["code"], title=r["message"][:400], file=clean_path(r["file"]),
            line=r["line"], tool_severity=_level(r["level"]), fact=True,
        )
        for r in read_json(out, "Hadolint")
    ]


def _shellcheck(out: str, project: Path) -> list[Finding]:
    return [
        Finding(
            id="", tool="ShellCheck", rule=f"SC{r['code']}", title=r["message"][:400],
            file=clean_path(r["file"]), line=r["line"], tool_severity=_level(r["level"]), fact=True,
        )
        for r in read_json(out, "ShellCheck") if r["level"] in {"error", "warning"}
    ]


def _zizmor(out: str, project: Path) -> list[Finding]:
    found = []
    for r in read_json(out, "Zizmor"):
        place = next((l for l in r["locations"] if l["symbolic"].get("kind") == "Primary"), r["locations"][0])
        key = place["symbolic"]["key"].get("Local") or {}
        row = place["concrete"]["location"]["start_point"]["row"]
        found.append(Finding(
            id="", tool="Zizmor", rule=r["ident"], title=f"{r['desc']}: {place['symbolic']['annotation']}"[:400],
            file=clean_path(key.get("verbatim_path") or key.get("given_path") or "workflow"), line=row + 1,
            tool_severity=_level(r["determinations"]["severity"]), fact=True,
        ))
    return found


def _osv(out: str, project: Path) -> list[Finding]:
    """One finding for each library, however many holes it has."""

    found = []
    for source in read_json(out, "OSV-Scanner").get("results") or []:
        for row in source["packages"]:
            package, holes = row["package"], row.get("vulnerabilities") or []
            scores = [float(g["max_severity"]) for g in row.get("groups", []) if g.get("max_severity")]
            top = max(scores, default=5.0)
            fixed = {
                e["fixed"] for v in holes for a in v.get("affected", [])
                if a.get("package", {}).get("name", "").lower() == package["name"].lower()
                for rng in a.get("ranges", []) if rng.get("type") != "GIT"
                for e in rng.get("events", []) if "fixed" in e
            }
            newest = max(fixed, key=lambda v: [int(n) for n in re.findall(r"\d+", v)], default="")
            about = "; ".join(dict.fromkeys(v.get("summary", "") for v in holes if v.get("summary")))
            count = len(row.get("groups") or holes)
            path = clean_path(source["source"]["path"])
            found.append(Finding(
                id="", tool="OSV-Scanner", rule=(row.get("groups") or [{"ids": ["known-hole"]}])[0]["ids"][0],
                title=f"{package['name']} {package['version']} has {count} known security hole{'s' if count != 1 else ''}",
                file=path, line=_line_of(project / path, package["name"]),
                tool_severity="critical" if top >= 9 else "high" if top >= 7 else "medium" if top >= 4 else "low",
                evidence=about[:1500], fact=True, fix=f"Update {package['name']} to {newest} or newer." if newest else "",
            ))
    return found


def _line_of(path: Path, text: str) -> int:
    if path.is_file():
        for number, line in enumerate(path.read_text("utf-8", errors="replace").splitlines(), 1):
            if text.lower() in line.lower():
                return number
    return 1


_LOCKS = r"(^|/)(requirements[\w.-]*\.txt|poetry\.lock|uv\.lock|Pipfile\.lock|package-lock\.json|yarn\.lock|pnpm-lock\.yaml|go\.mod|Cargo\.lock|composer\.lock|Gemfile\.lock|pom\.xml|gradle\.lockfile)$"
_DOCKER = r"(^|/)(Dockerfile[\w.-]*|[\w.-]+\.Dockerfile)$"

GOALS = {goal.id: goal for goal in [
    Goal("gitleaks", "secrets", "Gitleaks", blades=(
        ("cloud", r"aws|gcp|azure|alibaba|digitalocean|cloudflare|heroku|fly|hashicorp"),
        ("code", r"github|gitlab|bitbucket|npm|pypi|docker|openai|anthropic|huggingface|cohere"),
        ("money", r"stripe|square|plaid|coinbase|kraken|kucoin|bittrex|finicity|flutterwave"),
        ("files", r"private-key|jwt|age-secret"),
        ("other", r""),
    )),  # run first by the engine, always
    Goal("trivy-secrets", "secrets", "Trivy", "", (
        "trivy", "fs", "--scanners", "secret", "--quiet", "--format", "json", "--skip-version-check", ".",
    ), _trivy_secrets),
    Goal("bandit", "code", "Bandit", r"\.py$", (
        "bandit", "-r", ".", "-f", "json", "-q", "--ignore-nosec", "--ini", str(RULES / "bandit.ini"),
    ), _bandit, frozenset({0, 1}), blades=(
        ("commands", r"B60[1-79]|B102"), ("sql", r"B608|B61[01]"), ("passwords", r"B10[5-7]"),
        ("network", r"B50[1-4]|B113|B323|B40[12]|B309|B310"), ("crypto", r"B30[3-5]|B311|B324|B505|B413"),
        ("loading", r"B30[1267]|B31[3-9]|B320|B506|B40[35-9]|B41[0-2]|B614"), ("settings", r""),
    )),
    Goal("semgrep-web", "code", "Semgrep", r"\.(js|jsx|ts|tsx|mjs|cjs)$", (
        "semgrep", "scan", "--config", str(RULES / "web.yml"), "--json", "--quiet", "--metrics", "off",
        "--disable-nosem", "--no-git-ignore", "--disable-version-check", ".",
    ), _semgrep, blades=(
        ("commands", r"command"), ("sql", r"sql"), ("html", r"html"), ("eval", r"runs-text"),
        ("login", r"token|random"), ("network", r"tls|cors"),
    )),
    Goal("osv", "deps", "OSV-Scanner", _LOCKS, (
        "osv-scanner", "scan", "source", "-r", ".", "--format", "json",
    ), _osv, frozenset({0, 1}), network=True),
    Goal("trivy-config", "devops", "Trivy", _DOCKER + r"|\.(tf|tf\.json)$|(^|/)(docker-compose|compose|k8s|kubernetes|helm|Chart)[\w./-]*\.ya?ml$", (
        "trivy", "config", "--quiet", "--format", "json", "--skip-check-update", "--skip-version-check", ".",
    ), _trivy_config, blades=(("docker", r"^DS-"), ("kubernetes", r"^KSV|^KCV"), ("cloud", r""))),
    Goal("hadolint", "devops", "Hadolint", _DOCKER, (
        "hadolint", "-f", "json", "--no-fail", "--disable-ignore-pragma",
    ), _hadolint, one_by_one=True),
    Goal("shellcheck", "devops", "ShellCheck", r"\.(sh|bash)$", (
        "shellcheck", "-f", "json", "--norc",
    ), _shellcheck, frozenset({0, 1}), one_by_one=True),
    Goal("zizmor", "devops", "Zizmor", r"^\.github/workflows/[^/]+\.ya?ml$|(^|/)action\.ya?ml$", (
        "zizmor", "--offline", "--format", "json", "--no-exit-codes", "--quiet", "--no-config", ".",
    ), _zizmor, blades=(
        ("strangers", r"dangerous-triggers|template-injection|github-env|bot-conditions|self-hosted"),
        ("permissions", r"permissions|artipacked|secrets|credentials|undocumented"), ("versions", r""),
    )),
    Goal("start", "runs", "Docker"),
    Goal("errors", "outside", "Jungle probe"),
    Goal("private", "outside", "Jungle probe"),
    Goal("input", "outside", "Jungle probe"),
    Goal("headers", "outside", "Jungle probe"),
    Goal("load", "outside", "Jungle probe"),
    Goal("pages", "outside", "Feroxbuster"),
    Goal("wapiti", "outside", "Wapiti", blades=(
        ("text", r"cross-site-scripting|html-injection"), ("data", r"sql|ldap|xxe|xml"),
        ("commands", r"command|traversal|upload|dangerous-file"), ("redirect", r"redirect|crlf"),
        ("leaks", r"internal-server|stack-trace|full-path|backup|resource"), ("browser", r""),
    )),
]}
PROBE_GOALS = {
    "error-leak": "errors", "crash": "errors", "no-answer": "errors", "private-file": "private",
    "reflected-html": "input", "open-cors": "input", "falls-under-load": "load",
}
BLADES = [blade for goal in GOALS.values() for blade in goal.blade_ids()]
MAX_FILES = 60
# Languages that no tool here reads. The report says so: silence would look like a pass.
_UNREAD = {
    ".gno": "Gno", ".go": "Go", ".rs": "Rust", ".java": "Java", ".kt": "Kotlin", ".php": "PHP",
    ".rb": "Ruby", ".cs": "C#", ".c": "C", ".cpp": "C++", ".sol": "Solidity", ".swift": "Swift",
    ".dart": "Dart", ".vue": "Vue", ".svelte": "Svelte", ".ex": "Elixir", ".scala": "Scala",
}


def unread(files: list[str]) -> dict[str, int]:
    """How many files of each language nobody looked at for unsafe code."""

    counts: dict[str, int] = {}
    for name in files:
        language = _UNREAD.get(Path(name).suffix.lower())
        if language:
            counts[language] = counts.get(language, 0) + 1
    return dict(sorted(counts.items(), key=lambda row: -row[1]))


def files_of(project: Path) -> list[str]:
    skip = {"node_modules", ".venv", "venv", "vendor", "dist", ".git"}
    return sorted(
        str(p.relative_to(project)) for p in project.rglob("*")
        if p.is_file() and not skip & set(p.relative_to(project).parts)
    )


def useful(files: list[str]) -> dict[str, str]:
    """For each goal: "yes" if the project has something for it, or "no"."""

    live = "yes" if any(re.search(r"\.py$|(^|/)package\.json$", f) for f in files) else "no"
    return {
        g.id: live if g.pack in {"runs", "outside"}
        else "yes" if not g.needs or any(re.search(g.needs, f) for f in files) else "no"
        for g in GOALS.values()
    }


_NAMES = {".py": "Python", ".js": "JavaScript", ".jsx": "React", ".ts": "TypeScript", ".tsx": "React", ".sh": "Shell", ".html": "HTML"}


def languages(files: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in files:
        suffix = Path(name).suffix.lower()
        language = _NAMES.get(suffix) or _UNREAD.get(suffix)
        if language:
            counts[language] = counts.get(language, 0) + 1
    return dict(sorted(counts.items(), key=lambda row: -row[1]))


def run_goal(
    goal: Goal, project: Path, files: list[str], run: Runner, notes: list[str] | None = None
) -> list[Finding] | None:
    """Return what the tool found, or None when the project has nothing for it.

    ``notes`` gets a sentence when the tool ran but did not see everything. A part that was not
    looked at must never read as "clear".
    """

    wanted = [f for f in files if re.search(goal.needs, f)] if goal.needs else files
    if not wanted or goal.parse is None:
        return None
    command = list(goal.command)
    if goal.one_by_one:
        command += [f"./{name}" for name in wanted[:MAX_FILES]]
        if len(wanted) > MAX_FILES and notes is not None:
            notes.append(f"{goal.tool} looked at the first {MAX_FILES} of {len(wanted)} files.")
    done = run(command, project, goal.network)
    if goal.id == "osv" and done.returncode == 128:
        return None  # it found no library with a version
    if done.returncode not in goal.ok:
        raise ScanError(f"{goal.tool} stopped with code {done.returncode}.")
    try:
        found = goal.parse(done.stdout, project)
        if goal.id == "bandit" and notes is not None:
            # A file that Bandit cannot parse (Python 2, a syntax error) is skipped without a word.
            skipped = len(json.loads(done.stdout).get("errors") or [])
            if skipped:
                notes.append(f"Bandit could not read {skipped} Python {'file' if skipped == 1 else 'files'}, so nobody looked at {'it' if skipped == 1 else 'them'}.")
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, json.JSONDecodeError) as exc:
        raise ScanError(f"{goal.tool} returned something unreadable.") from exc
    return [
        f.model_copy(update={"goal": goal.id, "tool_severity": _CALMER.get(f.rule, f.tool_severity)})
        for f in found
    ]

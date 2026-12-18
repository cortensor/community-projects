"""ShipCheck: an OpenMinion agent that audits a hackathon submission
before the deadline and returns a GO / NO-GO verdict.

Why: most hackathon entries do not lose on code quality. They lose on a
missing demo link, a README with no run instructions, a leaked API key,
or a deadline nobody counted down. ShipCheck checks exactly those things.

Design rule: the model must call the read-only tools below; every check,
score, and date calculation happens in plain Python so the verdict is
reproducible and never hallucinated. The model only narrates the result
and picks the single most important fix.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from openminion import Agent, ProviderError, TurnTimeoutError, tool

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "deadlines.json"

# Patterns that must never ship in a public hackathon repo.
SECRET_PATTERNS = [
    (r"sk-[A-Za-z0-9]{20,}", "OpenAI-style API key"),
    (r"ghp_[A-Za-z0-9]{30,}", "GitHub personal access token"),
    (r"AKIA[0-9A-Z]{16}", "AWS access key id"),
    (r"-----BEGIN (RSA |EC )?PRIVATE KEY-----", "private key block"),
    (r"\b(seed phrase|mnemonic)\s*[:=]\s*\w+(\s+\w+){5,}", "seed phrase"),
    (r"(?i)(api[_-]?key|password|secret)\s*[:=]\s*['\"][^'\"]{8,}['\"]",
     "hardcoded credential"),
]
TEXT_SUFFIXES = {".py", ".js", ".ts", ".md", ".txt", ".json", ".yml",
                 ".yaml", ".toml", ".env", ".sh", ".html"}
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__",
             "sample-broken-repo"}  # intentional demo fixture, fake data


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="ignore")
    except OSError:
        return ""


def audit_repo(repo: Path) -> dict:
    """Deterministic submission-readiness audit. Returns checks + score."""
    checks = []

    def add(name, ok, fix, weight):
        checks.append({"name": name, "ok": bool(ok), "fix": fix,
                       "weight": weight})

    readme = next((repo / n for n in ("README.md", "README.rst", "README")
                   if (repo / n).exists()), None)
    readme_text = _read(readme) if readme else ""
    add("README exists", readme, "Add a README.md at the repo root.", 15)
    add("README explains what it is", len(readme_text) > 200,
        "Write 2-3 sentences: problem, solution, who it helps.", 10)
    add("README has run instructions",
        bool(re.search(r"(?i)(pip install|npm install|run|usage|quick ?start)",
                       readme_text)),
        "Add a Run/Quickstart section judges can copy-paste.", 15)
    add("Demo link or video in README",
        bool(re.search(r"(?i)(demo|video|youtube|youtu\.be|loom|mp4)",
                       readme_text)),
        "Link the 1-5 minute demo video in the README.", 20)

    tests = [p for p in repo.rglob("*")
             if p.is_file() and ("test" in p.name.lower())
             and not SKIP_DIRS.intersection(p.parts)]
    add("Tests present", tests,
        "Add at least one test file proving the core logic.", 10)

    leaks = []
    for p in repo.rglob("*"):
        rel_dirs = p.relative_to(repo).parts[:-1] if p.is_file() else ()
        if (not p.is_file() or SKIP_DIRS.intersection(rel_dirs)
                or p.suffix.lower() not in TEXT_SUFFIXES
                or p.stat().st_size > 512_000):
            continue
        text = _read(p)
        for pattern, label in SECRET_PATTERNS:
            if re.search(pattern, text):
                leaks.append(f"{label} in {p.relative_to(repo)}")
    add("No leaked secrets", not leaks,
        "Remove and rotate: " + "; ".join(leaks) if leaks else "", 20)

    add(".gitignore present", (repo / ".gitignore").exists(),
        "Add a .gitignore (.venv, .env, __pycache__).", 5)
    add("Requirements / manifest present",
        any((repo / n).exists() for n in
            ("requirements.txt", "package.json", "pyproject.toml")),
        "Pin dependencies (requirements.txt / package.json).", 5)

    score = sum(c["weight"] for c in checks if c["ok"])
    verdict = "GO" if score >= 85 and not leaks else "NO-GO"
    return {"checks": checks, "score": score, "verdict": verdict,
            "leaks": leaks}


def _urgency(deadline_iso: str, now: datetime) -> dict:
    dl = datetime.fromisoformat(deadline_iso)
    hours = (dl - now).total_seconds() / 3600
    level = ("OVERDUE" if hours < 0 else "CRITICAL" if hours <= 48
             else "SOON" if hours <= 24 * 7 else "OK")
    return {"hours_left": round(hours, 1), "level": level}


@tool(min_scope="READ_ONLY", idempotent=True)
def audit_submission(repo_path: str) -> str:
    """Audit a local repo folder for hackathon submission readiness."""
    repo = Path(repo_path).expanduser()
    if not repo.is_dir():
        return f"NO-GO: {repo_path} is not a folder."
    result = audit_repo(repo)
    lines = [f"Verdict: {result['verdict']}  Score: {result['score']}/100"]
    for c in result["checks"]:
        mark = "PASS" if c["ok"] else "FAIL"
        lines.append(f"[{mark}] {c['name']}"
                     + ("" if c["ok"] else f" -> fix: {c['fix']}"))
    return "\n".join(lines)


@tool(min_scope="READ_ONLY", idempotent=True)
def deadline_status() -> str:
    """List tracked hackathon deadlines with hours left and urgency."""
    now = datetime.now(timezone.utc)
    rows = []
    for item in sorted(json.loads(DATA.read_text()),
                       key=lambda x: x["deadline"]):
        u = _urgency(item["deadline"], now)
        rows.append(f"{item['name']}: {u['level']}, {u['hours_left']}h "
                    f"left, prize ${item['prize_usd']}, "
                    f"status {item['status']}")
    return "\n".join(rows)


def main() -> None:
    repo_path = sys.argv[1] if len(sys.argv) > 1 else str(ROOT)
    if os.environ.get("SHIPCHECK_TOOLS_ONLY") == "1":
        # Deterministic audit without a model (tests / CI). This is NOT a
        # model-backed run and must be labeled as such in any demo.
        print(audit_submission(repo_path))
        print(deadline_status())
        return
    try:
        with Agent(
            instructions=(
                "You are ShipCheck. Always call audit_submission and "
                "deadline_status, then answer in 4 short lines: verdict "
                "and score, the single most important fix, hours left to "
                "the nearest deadline, and one encouraging next step. "
                "Never invent checks, dates, or prizes."
            ),
            tools=[audit_submission, deadline_status],
            forced_tools=["audit_submission", "deadline_status"],
            session_id="shipcheck-demo-20261218b",
        ) as agent:
            repo_abs = str(Path(repo_path).resolve())
            result = agent.run(
                f"Audit the hackathon submission at repo_path {repo_abs}. "
                "Copy that repo_path exactly, character for character. "
                "Are we ready to submit?",
                timeout_seconds=600,
            )
            print(result.text)
            print(f"session={result.session_id}")
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}")
        raise SystemExit(1)
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()

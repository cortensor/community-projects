"""Generate long runbooks for the capsule-truncation measurement (finding F1).

Each file keeps a normal head (markers, Triage) and a unique tail section
("Final verification") whose sentence appears nowhere else. If a capsule budget
cuts the file, the end marker and the tail sentence disappear together - which
is what the app then reports as ``truncated``.

    python bench/gen_long_runbooks.py          # writes runbooks-long/
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runbooks-long"
SIZES = (1000, 2000, 4000, 8000, 12000)

TAIL_SENTENCE = (
    "Final verification: confirm the recovery step at the end of the runbook ran, "
    "because this sentence only exists at the very bottom of the document."
)

FILLER = (
    "Intermediate step: capture the metric value, write it into the incident channel, "
    "and compare it with the same window from yesterday before changing anything.\n\n"
)


def build(size: int) -> str:
    head = (
        "---\n"
        f"name: rb-long-{size}\n"
        f"description: Synthetic {size}-character runbook used to measure capsule truncation.\n"
        "status: verified\n"
        "risk: low\n"
        "tags: [fixture, truncation]\n"
        "version: 1\n"
        "verification:\n"
        "  - the tail section was reached\n"
        "---\n\n"
        f"<!--marker:RL{size}S-->\n\n"
        "## Summary\n\n"
        f"A synthetic runbook of roughly {size} characters. The only unique sentence is at the bottom.\n\n"
        "## Triage (first 5 minutes)\n\n"
        "Check the first metric and record it before doing anything else.\n\n"
        "## Procedure\n\n"
    )
    tail = f"\n## Final verification\n\n{TAIL_SENTENCE}\n\n<!--marker:RL{size}E-->\n"
    body = ""
    index = 0
    while len(head) + len(body) + len(tail) < size:
        index += 1
        body += f"{index}. {FILLER}"
    return head + body + tail


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        text = build(size)
        path = OUT / f"rb-long-{size}.md"
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({len(text)} chars)")


if __name__ == "__main__":
    main()

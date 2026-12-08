"""Set measured narration-friendly timings; run measure_narration.py after edits."""
from pathlib import Path
import re

from story import SLIDES

TARGETS = {
    "title": 17,
    "problem": 24,
    "architecture": 29,
    "commands": 23,
    "approval": 22,
    "numeric": 24,
    "symptom": 22,
    "review": 22,
    "limits": 24,
    "closing": 21,
}
ROOT = Path(__file__).resolve().parent


def main():
    path = ROOT / "story.py"
    source = path.read_text(encoding="utf-8")
    for slide in SLIDES:
        old = f'"seconds": {slide["seconds"]},\n        "narration": ('
        new = f'"seconds": {TARGETS[slide["id"]]},\n        "narration": ('
        if old not in source:
            raise ValueError(f"Could not find a unique timing for {slide['id']}.")
        source = source.replace(old, new, 1)
    path.write_text(source, encoding="utf-8")
    print("Updated timings:", TARGETS)


if __name__ == "__main__":
    main()

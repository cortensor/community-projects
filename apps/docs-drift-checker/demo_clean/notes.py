"""Tiny notes CLI whose README is correct (control repo for false positives)."""
import argparse
import json
import os

PATH = os.environ.get("NOTES_PATH", "notes.json")


def main() -> None:
    ap = argparse.ArgumentParser(prog="notes.py", description="Tiny notes keeper")
    ap.add_argument("--version", action="version", version="notes 1.0")
    sub = ap.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add")
    add.add_argument("text")
    show = sub.add_parser("show")
    show.add_argument("--limit", type=int, default=10)
    sub.add_parser("delete").add_argument("id", type=int)
    args = ap.parse_args()
    print(json.dumps(vars(args)))


if __name__ == "__main__":
    main()

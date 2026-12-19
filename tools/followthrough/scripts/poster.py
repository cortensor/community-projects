"""Make the demo video poster from the frozen result of a real live sweep (ADR 0023, ADR 0030).

Host tool, not a project dependency: needs Playwright (WebKit) and Pillow.
    python3 scripts/poster.py SITE_DIR
SITE_DIR is the output of scripts/build_pages.py. The script refuses a result file ([results_file]) that is not from a
live sweep, or whose sweep start time is not config/pages.toml [landing] video_poster_run, then serves the site and
photographs the first screen of the English result page ([results_paths]) in the scheme and viewport of
[shots.poster], and writes the WebP named by video_poster (video_poster_width x video_poster_height, no larger than
[shots.poster] max_kb). The result page holds thread numbers, labels, dates and counts only, so the poster carries no
text from the threads.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import shots


def check_result(doc: dict[str, Any], land: dict[str, Any]) -> None:
    """Refuse a result that is not the live sweep named in the config."""
    if doc.get("mode") != "live":
        raise SystemExit(f"result file: not a live sweep (mode {doc.get('mode')!r})")
    started = (doc.get("run") or {}).get("started_at")
    if started != land["video_poster_run"]:
        raise SystemExit(f"result file: sweep started {started}, config names {land['video_poster_run']}")


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    cfg = shots.load_config()
    land, capture = cfg["landing"], cfg["shots"]["poster"]
    check_result(json.loads((ROOT / cfg["results_file"]).read_text(encoding="utf-8")), land)
    server, base = shots.serve(Path(argv[0]).resolve())
    try:
        with sync_playwright() as p:
            browser = p.webkit.launch()
            try:
                context = browser.new_context(**shots.context_args(p, capture, capture["scheme"]))
                page = context.new_page()
                page.goto(base + cfg["results_paths"]["en"], wait_until="load")
                page.evaluate(shots.SETTLE_JS)
                png = page.screenshot()
                context.close()
            finally:
                browser.close()
    finally:
        server.shutdown()
    size = (land["video_poster_width"], land["video_poster_height"])
    target = ROOT / land["source_dir"] / land["video_poster"]
    target.write_bytes(shots.webp(png, size, cfg["shots"]["quality"], capture["max_kb"]))
    print(f"{target.relative_to(ROOT)}  {target.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

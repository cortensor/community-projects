"""Press the check-one-thread page (ADR 0034) in WebKit as an iPhone 13, in each language, and report what happened.

Host tool, like scripts/check_page.py (needs Playwright with WebKit, and the network: jsDelivr and api.github.com):
    python3 scripts/check_thread_page.py OUT_DIR BASE_URL NUMBER [NUMBER ...]
BASE_URL serves the built site (scripts/build_pages.py). For each language the report lists the requests that left
the site before the button was pressed (must be none), then each NUMBER's answer, seconds and GitHub requests, an
invalid entry, a missing thread, and the page width; plus the width at 320 px. Screenshots go to OUT_DIR.
"""

import json
import sys
import time

from playwright.sync_api import sync_playwright

out, base, numbers = sys.argv[1], sys.argv[2].rstrip("/") + "/", sys.argv[3:]
report = {}
with sync_playwright() as p:
    b = p.webkit.launch()
    dev = p.devices["iPhone 13"]
    for lang, path, scheme in (("en", "check/", "light"), ("ms", "ms/check/", "dark")):  # = [check] paths
        ctx = b.new_context(**dev, color_scheme=scheme)
        pg = ctx.new_page()
        reqs = []
        pg.on("request", lambda r, reqs=reqs: reqs.append(r.url))
        errs = []
        pg.on("console", lambda m, errs=errs: errs.append(m.text) if m.type == "error" else None)
        pg.goto(base + path); pg.wait_for_load_state("networkidle")
        before = [u for u in reqs if not u.startswith(base)]
        pg.screenshot(path=f"{out}/check-{lang}-{scheme}-before.png")
        rows = {}
        for n in numbers:
            pg.fill("#ask-n", n); t0 = time.time()
            pg.click("button.go")
            pg.wait_for_function("n => document.querySelector('#a-num').textContent === '#' + n && !document.querySelector('button.go').disabled", arg=n, timeout=240000)
            rows[n] = {"s": round(time.time() - t0, 1), "action": pg.text_content("#a-action"), "line": pg.text_content("#a-line"),
                       "facts": pg.text_content("#a-facts"), "meta": pg.text_content("#a-meta"), "status": pg.text_content("#ask-status")}
            pg.screenshot(path=f"{out}/check-{lang}-{scheme}-{n}.png", full_page=True)
        pg.fill("#ask-n", "abc"); pg.click("button.go"); bad = pg.text_content("#ask-status")
        pg.fill("#ask-n", "999999"); pg.click("button.go")
        pg.wait_for_function("() => !document.querySelector('button.go').disabled", timeout=120000)
        missing = pg.text_content("#ask-status")
        sw = pg.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
        report[lang] = {"external_before_press": before, "rows": rows, "invalid": bad, "not_found": missing,
                        "scroll": sw, "console_errors": errs, "hosts": sorted({u.split('/')[2] for u in reqs})}
        ctx.close()
    ctx = b.new_context(viewport={"width": 320, "height": 800}); pg = ctx.new_page()
    pg.goto(base + "check/"); pg.wait_for_load_state("networkidle")
    report["w320"] = pg.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    pg.screenshot(path=f"{out}/check-w320.png", full_page=True)
    b.close()
print(json.dumps(report, indent=1, ensure_ascii=False))
sys.exit(0 if all(not report[k]["external_before_press"] for k in ("en", "ms")) and report["w320"][0] <= report["w320"][1] else 1)

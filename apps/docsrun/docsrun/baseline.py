"""The naive runner: every item exactly as written, one fresh sandbox per page, no model help."""
from __future__ import annotations

import re
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .extract import Item
from .sandbox import ModelEndpoint, PageSandbox

TIMEOUTS = {"python": 90, "shell": 60, "example": 120}


SELF_SETUP = re.compile(r"\bopenminion\s+(setup\b.*--provider|config\s+init\b)")


def page_needs_seed(items: list[Item]) -> bool:
    """Pages that configure a provider non-interactively start unconfigured; every other page starts with
    a configured provider, as the docs assume ("They expect a configured model provider"). An interactive
    `openminion setup` cannot run without a terminal, so the seed stands in for it."""
    return not any(it.kind == "shell" and SELF_SETUP.search(it.code) for it in items)


def run_item(sb: PageSandbox, item: Item) -> dict:
    setup = sb.setup(item.preamble)  # earlier setup lines on the page not run yet (variables, cd, file copies)
    if item.kind == "python":
        r = sb.run_python(item.code, timeout=TIMEOUTS["python"], preamble=item.preamble)
    else:
        r = sb.run_shell(item.code, preamble=item.preamble, timeout=TIMEOUTS[item.kind])
    return {"id": item.id, **r.to_dict(), **({"setup": setup} if setup else {})}


def run_page(corpus: Path, venv_bin: Path, page_items: list[Item], endpoint: ModelEndpoint | None,
             on_result: Callable[[Item, dict], None] | None = None) -> dict[str, dict]:
    results: dict[str, dict] = {}
    with PageSandbox(corpus, venv_bin, endpoint, seed=page_needs_seed(page_items)) as sb:
        for it in page_items:
            res = run_item(sb, it)
            res["page_seeded"] = sb.seeded
            results[it.id] = res
            if on_result:
                on_result(it, res)
    return results


def run_pages(corpus: Path, venv_bin: Path, items: list[Item], endpoint: ModelEndpoint | None,
              on_result: Callable[[Item, dict], None] | None = None, workers: int = 4) -> dict[str, dict]:
    by_page: dict[str, list[Item]] = defaultdict(list)
    for it in items:
        by_page[it.page].append(it)
    results: dict[str, dict] = {}
    lock = threading.Lock()

    def locked(it: Item, res: dict) -> None:
        with lock:
            results[it.id] = res
            if on_result:
                on_result(it, res)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lambda p: run_page(corpus, venv_bin, by_page[p], endpoint, locked), list(by_page)))
    return {it.id: results[it.id] for it in items if it.id in results}

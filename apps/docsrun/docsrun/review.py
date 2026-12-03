"""Run a docs tree page by page, explain each failure (rules first, then the agent), check every proposed fix."""
from __future__ import annotations

import json
import site
import time
from collections import defaultdict
from pathlib import Path
from typing import Callable

from . import agent_home, oneshot
from .baseline import page_needs_seed, run_item
from .extract import Item
from .investigate import investigate
from .pacer import Pacer, RateWindow
from .sandbox import ModelEndpoint, PageSandbox
from .triage import needs_tty_check, triage, tty_check


def site_packages() -> Path:
    return Path(next(p for p in site.getsitepackages() if p.endswith("site-packages")))


def review(corpus: Path, venv_bin: Path, items: list[Item], sandbox_ep: ModelEndpoint | None, agent_ep: ModelEndpoint,
           agent_dir: Path, emit: Callable[[dict], None], with_oneshot: bool = True, use_agent: bool = True,
           rpm: int = 25) -> dict:
    # The agent's calls and the examples' own model calls share one rate window (same upstream token). The
    # sandbox gets a local URL and a dummy key: its pacer adds the real key, so docs code never holds it.
    window = RateWindow(rpm)
    pacer = Pacer(agent_ep.base_url, api_key=agent_ep.api_key, window=window)
    paced = ModelEndpoint(pacer.start(), agent_ep.model, "docsrun-agent", agent_ep.label)
    sb_pacer = None
    if sandbox_ep:
        sb_pacer = Pacer(sandbox_ep.base_url, api_key=sandbox_ep.api_key,
                         window=window if sandbox_ep.api_key == agent_ep.api_key else None)
        sandbox_ep = ModelEndpoint(sb_pacer.start(), sandbox_ep.model, "docsrun-sandbox", sandbox_ep.label)
    cfg = agent_home.prepare(agent_dir, paced)
    by_page: dict[str, list[Item]] = defaultdict(list)
    for it in items:
        by_page[it.page].append(it)
    sp = site_packages()
    try:
        for page, page_items in by_page.items():
            emit({"type": "page", "page": page, "items": len(page_items)})
            with PageSandbox(corpus, venv_bin, sandbox_ep, seed=page_needs_seed(page_items)) as sb:
                history: list = []
                for it in page_items:
                    run = run_item(sb, it)
                    if needs_tty_check(it, run):
                        run["tty_run"] = tty_check(sb, it)
                    rec: dict = {"type": "item", "id": it.id, "page": it.page, "line": it.line, "kind": it.kind,
                                 "code": it.code, "preamble": it.preamble, "run": run}
                    if not run["ok"]:
                        rule = triage(it, run)
                        if rule:
                            rec["verdict"] = rule
                        elif use_agent:
                            n0 = len(pacer.calls)
                            emit({"type": "investigating", "id": it.id})
                            res = investigate(sb, it, run, sp, cfg, history=list(history))
                            help_text = res.get("help_text", "")
                            res["model_calls"] = pacer.calls[n0:]
                            rec["agent"] = res
                            if res.get("verdict"):
                                rec["verdict"] = {**res["verdict"], "by": "agent"}
                            if with_oneshot:
                                n1 = len(pacer.calls)
                                o = oneshot.ask(paced, it, run, help_text, history=list(history),
                                                changed=res.get("changed_files"), setup_log=res.get("setup_log"))
                                o["model_calls"] = pacer.calls[n1:]
                                if o.get("verdict") and o["verdict"].get("fixed_code"):
                                    o["fix_check"] = oneshot.check_fix(sb, it, o["verdict"]["fixed_code"])
                                rec["oneshot"] = o
                    history.append((it, run))
                    emit(rec)
    finally:
        pacer.stop()
        if sb_pacer:
            sb_pacer.stop()
    return {"model_calls": pacer.calls, "sandbox_model_calls": sb_pacer.calls if sb_pacer else []}

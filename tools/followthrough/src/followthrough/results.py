"""The results page (ADR 0030): one sweep of a live repository, where every thread number links to the thread.

`document` turns a sweep's digest.json + metrics.json (and, when kept, the GitHub snapshot it read) into the data the
page shows: per line the thread number, issue or pull request, the maintainers' status labels, the action, the reason
with its dates and who is waited on. It copies no title, body, user name or quote; `assert_clean` refuses any such
key. `render` writes the page in one language. The frozen result (`/openminion/`) and the daily labels sweep
(`/openminion/latest/`) both use it and link to each other. Layout = `templates/results.html`, colours =
`templates/digest.css` tokens, words = `locales/` [results].
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from html import escape
from pathlib import Path
from string import Template
from typing import Any

from followthrough import __version__
from followthrough.config import load, t
from followthrough.digest import line, listed, waiting_for
from followthrough.drafts_page import block as draft_block
from followthrough.page import TEMPLATES, _usd, _when

RESULTS_SCHEMA = 1
# Keys that would carry third-party text or identity. A results document never has them, at any depth.
FORBIDDEN_KEYS = frozenset({"title", "body", "author", "user", "login", "name", "quote", "comments", "text"})
_ROW_KEYS = ("number", "action", "reason", "dates", "release_tag", "source", "waiting_on", "pr")
_SLOT = "\x00"  # stands in for markup while the sentence around it is escaped
_SUMMARY_KEYS = ("repo", "as_of", "mode", "reader", "threads", "counts", "folded_prs", "guard_rejected", "read_failed",
                 "not_read", "stopped")


def status_labels(labels: Sequence[Any], prefix: str) -> list[str]:
    """The maintainers' status labels of one thread (labels starting with `prefix`), sorted."""
    return sorted(str(label) for label in labels if str(label).startswith(prefix))


def document(digest: Mapping[str, Any], metrics: Mapping[str, Any] | None, snapshot: Mapping[str, Any] | None,
             status_prefix: str, waiting_by_action: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The page data. Without a snapshot, `kind` and `status_labels` are None (not known), never guessed.

    `waiting_on` is derived again from each line's action (ADR 0032; map defaults to config/policy.toml
    [waiting_by_action]), so a digest written before that rule gives the same page as a new one."""
    by_action = load("policy")["waiting_by_action"] if waiting_by_action is None else waiting_by_action
    known = {int(th["number"]): th for th in (snapshot or {}).get("threads", [])}
    folded: dict[int, list[int]] = defaultdict(list)
    for item in digest["items"]:
        if item.get("folded_into") is not None:
            folded[int(item["folded_into"])].append(int(item["number"]))
    rows = []
    for item in listed(digest["items"]):
        number = int(item["number"])
        thread = known.get(number)
        row = {key: item.get(key) for key in _ROW_KEYS}
        row["waiting_on"] = waiting_for(str(row["action"]), row["waiting_on"], by_action)
        row["kind"] = None if thread is None else ("pr" if thread.get("is_pr") else "issue")
        row["status_labels"] = None if thread is None else status_labels(thread.get("labels", []), status_prefix)
        row["with_prs"] = sorted(folded.get(number, []))
        rows.append(row)
    metrics = metrics or {}
    doc = {"schema": RESULTS_SCHEMA, **{key: digest.get(key) for key in _SUMMARY_KEYS},
           "snapshot_taken_at": (snapshot or {}).get("taken_at"),
           "run": {"started_at": metrics.get("started_at"), "seconds": metrics.get("seconds"),
                   "usd": metrics.get("usd"), "http": metrics.get("http"), "coverage": metrics.get("coverage")},
           "items": rows}
    assert_clean(doc)
    return doc


def assert_clean(value: Any, where: str = "$") -> None:
    """Raise ValueError if any mapping in `value` has a key from FORBIDDEN_KEYS."""
    if isinstance(value, Mapping):
        for key, inner in value.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                raise ValueError(f"results document carries a forbidden key at {where}.{key}")
            assert_clean(inner, f"{where}.{key}")
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            assert_clean(inner, f"{where}[{n}]")


def _a(href: str, text: str, external: bool = False) -> str:
    rel = ' rel="noopener"' if external else ""
    return f'<a href="{escape(href)}"{rel}>{text}</a>'


def _thread_url(cfg: Mapping[str, Any], repo: str, number: int, kind: str | None) -> str:
    path = cfg["thread_paths"]["pr" if kind == "pr" else "issue"]
    return cfg["thread_url"].format(repo=repo, path=path, number=number)


def _pr_link(cfg: Mapping[str, Any], doc: Mapping[str, Any], pr: int) -> str:
    return _a(_thread_url(cfg, doc["repo"], int(pr), "pr"), f"#{int(pr)}", external=True)


def _why(cfg: Mapping[str, Any], doc: Mapping[str, Any], row: Mapping[str, Any], lang: str) -> str:
    """The reason line, escaped, with the pull request it names as a link (the locale writes "#{pr}")."""
    if row["pr"] is None:
        return escape(line(row, lang))
    pr_link = _pr_link(cfg, doc, row["pr"])
    return escape(line({**row, "pr": _SLOT}, lang)).replace(f"#{_SLOT}", pr_link).replace(_SLOT, pr_link)


def _row(cfg: Mapping[str, Any], doc: Mapping[str, Any], row: Mapping[str, Any], lang: str,
         draft: str | None = None) -> str:
    number = int(row["number"])
    link = _a(_thread_url(cfg, doc["repo"], number, row["kind"]), f"#{number}", external=True)
    facts = []
    if row["kind"]:
        facts.append(f'<span class="kind">{escape(t(f"results.kind_{row["kind"]}", lang))}</span>')
    for label in row["status_labels"] or []:
        facts.append(f'<span class="label-chip">{escape(t("results.label_chip", lang, label=label))}</span>')
    if row["waiting_on"]:
        facts.append(f'<span class="who">{escape(t(f"results.waiting_{row["waiting_on"]}", lang))}</span>')
    for pr in (n for n in row["with_prs"] if n != row["pr"]):  # the reason line already names row["pr"]
        facts.append(f'<span class="with">{escape(t("results.with_pr", lang, pr=_SLOT)).replace(_SLOT, _pr_link(cfg, doc, pr))}</span>')
    return (f'<li class="row"><span class="num">{link}</span><div class="what">'
            f'<p class="why">{_why(cfg, doc, row, lang)}</p>'
            f'<p class="facts">{"".join(facts)}</p>{draft_block(draft, lang) if draft else ""}</div></li>')


def _section(cfg: Mapping[str, Any], doc: Mapping[str, Any], action: str, lang: str, folded: bool,
             drafts: Mapping[int, str]) -> str:
    rows = [r for r in doc["items"] if r["action"] == action]
    slug = escape(action.lower())
    heading = (f'{escape(t(f"actions.{action}", lang))} <span class="count">{len(rows)}</span>')
    body = ('<ol class="rows">\n' + "\n".join(_row(cfg, doc, r, lang, drafts.get(int(r["number"]))) for r in rows) + '\n</ol>') if rows else \
        f'<p class="empty">{escape(t("results.none_here", lang))}</p>'
    if folded:
        return (f'<section class="action tone-{escape(action)}" id="{slug}">\n<details>\n'
                f'<summary><h2>{heading}</h2><span class="hint">{escape(t("results.show_all", lang))}</span></summary>\n'
                f'{body}\n</details>\n</section>')
    return f'<section class="action tone-{escape(action)}" id="{slug}">\n<h2>{heading}</h2>\n{body}\n</section>'


def _jumps(doc: Mapping[str, Any], lang: str) -> str:
    return "\n".join(f'<li class="jump tone-{escape(a)}{" is-zero" if n == 0 else ""}"><a href="#{escape(a.lower())}">'
                     f'<span class="count">{int(n)}</span><span class="name">{escape(t(f"actions.{a}", lang))}</span>'
                     f'</a></li>' for a, n in doc["counts"].items())


def _figures(doc: Mapping[str, Any], lang: str) -> str:
    run = doc["run"]
    coverage = run.get("coverage") or {}
    decided = coverage.get("covered", doc["threads"] - doc["read_failed"] - (doc.get("not_read") or 0))
    http = run.get("http") or {}
    cells = [(f'{int(decided)}', t("results.fig_decided", lang, threads=int(doc["threads"]))),
             (str(sum(n for a, n in doc["counts"].items() if a != "NO_ACTION")), t("results.fig_waiting", lang)),
             (t("page.v_usd", lang, usd=_usd(float(run.get("usd") or 0.0))),
              t("results.fig_cost", lang, requests=http.get("requests", 0), non_get=http.get("non_get", 0)))]
    return "\n".join(f'<div class="fig"><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>'
                     for value, label in cells)


def _how(doc: Mapping[str, Any], lang: str) -> str:
    parts = ((doc["run"].get("coverage") or {}).get("parts") or {})
    shown = [(k, int(v)) for k, v in parts.items() if int(v)]
    if not shown:
        return ""
    cells = "".join(f'<li><span class="count">{v}</span> {escape(t(f"results.part_{k}", lang))}</li>' for k, v in shown)
    return f'<p class="how-h">{escape(t("results.how_heading", lang))}</p><ul class="how">{cells}</ul>'


def render(doc: Mapping[str, Any], lang: str, cfg: Mapping[str, Any], *, frozen: bool, logo_svg: str,
           list_actions: Sequence[str], data_url: str = "", drafts: Mapping[int, str] | None = None) -> str:
    """The page as a string. `cfg` = config/pages.toml; every value from the document is HTML-escaped.
    `drafts` = thread number -> follow-up draft (drafts_page.by_number), shown folded under its row."""
    site = cfg["site_url"]
    here, there = (cfg["results_paths"], cfg["latest_paths"]) if frozen else (cfg["latest_paths"], cfg["results_paths"])
    assets = "../" * here[lang].count("/") + cfg["landing"]["assets_out"]  # relative: works on any host or copy
    stamp = f'<time datetime="{escape(doc["as_of"])}">{escape(_when(doc["as_of"]))}</time>'
    mode = t(f"page.reader_{doc['reader']}", lang)
    intro_key = "results.intro_frozen" if frozen else "results.intro_latest"
    intro = escape(t(intro_key, lang, as_of=_SLOT, threads=int(doc["threads"]), reader=mode)).replace(_SLOT, stamp)
    sections = [_section(cfg, doc, a, lang, folded=a not in list_actions, drafts=drafts or {})
                for a in doc["counts"]]
    data = (f'<p>{_a(data_url, escape(t("results.data_link", lang)), external=True)}</p>' if data_url else "")
    fields = {
        "lang": escape(lang),
        "title": escape(t("results.title_frozen" if frozen else "results.title_latest", lang, repo=doc["repo"],
                          day=doc["as_of"][:10])),
        "css": (TEMPLATES / "digest.css").read_text(encoding="utf-8") + (TEMPLATES / "results.css").read_text(
            encoding="utf-8").replace("$assets", assets),
        "logo": logo_svg,
        "home_url": escape(site + cfg["paths"][lang]),
        "home": escape(t("results.nav_home", lang)),
        "other_url": escape(site + there[lang]),
        "other": escape(t("results.nav_latest" if frozen else "results.nav_frozen", lang)),
        "repo_url": escape(cfg["landing"]["repo_url"]),
        "code": escape(t("landing.nav_code", lang)),
        "nav_label": escape(t("landing.nav_label", lang)),
        "repo": "/<wbr>".join(escape(part) for part in doc["repo"].split("/", 1)),
        "intro": intro,
        "figures": _figures(doc, lang),
        "jumps_label": escape(t("results.jumps_label", lang)),
        "jumps": _jumps(doc, lang),
        "how": _how(doc, lang),
        "sections": "\n".join(sections),
        "other_note": escape(t("results.other_frozen" if frozen else "results.other_latest", lang)),
        "other_link": _a(site + there[lang], escape(t("results.nav_latest" if frozen else "results.nav_frozen", lang))),
        "data": data,
        "privacy_note": escape(t("results.privacy_note", lang)),
        "made_by": escape(t("page.made_by", lang, version=__version__)),
    }
    return Template((TEMPLATES / "results.html").read_text(encoding="utf-8")).substitute(fields)


def logo(path: Path) -> str:
    """The brand mark for the page header, inline, without its XML prolog and with a header-sized box."""
    svg = path.read_text(encoding="utf-8")
    svg = svg[svg.index("<svg"):]
    svg = svg.replace(' role="img" aria-labelledby="t"', "", 1).replace('<title id="t">Follow-Through</title>', "", 1)
    return svg.replace('width="256" height="256"', 'width="32" height="32" class="mark" aria-hidden="true"', 1)

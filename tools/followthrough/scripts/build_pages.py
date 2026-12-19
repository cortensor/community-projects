"""Assemble the public demo site: a landing page and the fixture digest pages (ADR 0016, ADR 0017).

    uv run python scripts/build_pages.py RUNS_DIR SITE_DIR [LATEST_DIR]

RUNS_DIR/<lang>/<date>/digest.html comes from `followthrough sweep --fixture --lang <lang> --out RUNS_DIR/<lang>`.
Each digest is copied to SITE_DIR/<digest path>index.html with a description, social preview tags, language
alternates and a tab icon added to <head>; the page body is not changed. The landing page for each language
(scripts/build_landing.py) goes to SITE_DIR/<path>index.html, with its assets under the [landing] assets folder, and the
first language's digest.json + metrics.json become the proof panel's summary.json next to that digest.
LATEST_DIR/<date>/digest.json + metrics.json come from the scheduled daily sweep (.github/workflows/sweep.yml,
ADR 0029); the newest one is rendered in every language at the [latest_paths]. Without one, those pages say that no
daily sweep is published yet. The frozen result ([results_file], made by scripts/results_data.py, ADR 0030) goes to
the [results_paths]; it and the daily sweep page share one renderer (followthrough.results) and link to each other.
Paths come from config/pages.toml.
"""

from __future__ import annotations

import json
import shutil
import sys
from html import escape
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from followthrough import __version__, drafts_page, page, results
from followthrough.config import load, t

sys.path.insert(0, str(ROOT / "scripts"))
import build_check
import build_landing


def head_tags(cfg: dict, lang: str, title: str, paths: dict[str, str] | None = None,
              description_key: str = "pages.description", **values: str) -> str:
    """The <head> additions for one language. `title` is the page's own <title> text (already escaped);
    `paths` maps each language to its page (default: the landing paths); `values` fill the description text."""
    site = cfg["site_url"]
    paths = paths or cfg["paths"]
    image = site + Path(cfg["image"]).name
    description = escape(t(description_key, lang, **values))
    rows = [
        f'<meta name="description" content="{description}">',
        f'<link rel="icon" type="image/png" href="{escape(site + Path(cfg["icon"]).name)}">',
        f'<link rel="canonical" href="{escape(site + paths[lang])}">',
        *(f'<link rel="alternate" hreflang="{code}" href="{escape(site + path)}">' for code, path in paths.items()),
        '<meta property="og:type" content="website">',
        f'<meta property="og:url" content="{escape(site + paths[lang])}">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{description}">',
        f'<meta property="og:image" content="{escape(image)}">',
        f'<meta property="og:image:width" content="{int(cfg["image_width"])}">',
        f'<meta property="og:image:height" content="{int(cfg["image_height"])}">',
        f'<meta property="og:image:alt" content="{escape(t(cfg["image_alt_key"], lang))}">',
        f'<meta property="og:locale" content="{"ms_MY" if lang == "ms" else "en_US"}">',
        '<meta name="twitter:card" content="summary_large_image">',
    ]
    return "\n".join(rows) + "\n"


def with_tags(html: str, tags: str) -> str:
    """Insert `tags` just before </head>; fail loudly if the page has no head or no title."""
    if html.count("</head>") != 1 or "<title>" not in html:
        raise ValueError("digest page has no single <head> with a <title>")
    return html.replace("</head>", tags + "</head>", 1)


def page_title(html: str) -> str:
    return html.split("<title>", 1)[1].split("</title>", 1)[0]


def find_page(runs: Path, lang: str) -> Path:
    found = sorted((runs / lang).glob("*/digest.html"))
    if len(found) != 1:
        raise FileNotFoundError(f"expected one digest.html under {runs / lang}, found {len(found)}")
    return found[0]


def write(out: Path, html: str) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def write_summary(cfg: dict, run: Path, folder: Path) -> Path:
    """The proof panel's counts (scripts/build_landing.summary) from one run folder's digest.json and metrics.json."""
    digest, metrics = (json.loads((run / name).read_text(encoding="utf-8")) for name in ("digest.json", "metrics.json"))
    data = build_landing.summary(digest, metrics, cfg["landing"]["actions"])
    return write(folder / cfg["landing"]["summary_file"], json.dumps(data, indent=1) + "\n")


def newest_run(latest: Path | None) -> Path | None:
    """The newest LATEST_DIR/<date>/ folder holding both digest.json and metrics.json, or None."""
    if latest is None:
        return None
    runs = [d.parent for d in sorted(latest.glob("*/digest.json")) if (d.parent / "metrics.json").is_file()]
    return runs[-1] if runs else None


def missing_page(cfg: dict, lang: str) -> str:
    """The honest stand-in for the daily sweep page: says that none is published yet and links home."""
    repo = cfg["latest_repo"]
    fields = {
        "lang": escape(lang),
        "title": escape(t("pages.latest_missing_title", lang, repo=repo)),
        "css": (page.TEMPLATES / "digest.css").read_text(encoding="utf-8"),
        "kicker": escape(t("page.kicker", lang)),
        "repo": "/<wbr>".join(escape(part) for part in repo.split("/", 1)),
        "message": escape(t("pages.latest_missing", lang)),
        "home_url": escape(cfg["site_url"] + cfg["paths"][lang]),
        "home": escape(t("pages.latest_home", lang)),
        "made_by": escape(t("page.made_by", lang, version=__version__)),
    }
    template = (page.TEMPLATES / "latest-missing.html").read_text(encoding="utf-8")
    return Template(template).substitute(fields)


def write_latest(cfg: dict, latest: Path | None, site: Path, root: Path = ROOT) -> list[Path]:
    """The daily sweep page in every language: the newest finished sweep, or the stand-in page."""
    run = newest_run(latest)
    data = None
    if run is not None:
        data = [json.loads((run / name).read_text(encoding="utf-8")) for name in ("digest.json", "metrics.json")]
    policy = load("policy")
    doc = results.document(data[0], data[1], None, policy["labels"]["status_prefix"]) if data else None
    logo = results.logo(root / cfg["landing"]["logo"])
    written = []
    for lang, path in cfg["latest_paths"].items():
        html = (results.render(doc, lang, cfg, frozen=False, logo_svg=logo,
                               list_actions=policy["digest"]["list_actions"]) if doc else missing_page(cfg, lang))
        tags = head_tags(cfg, lang, page_title(html), cfg["latest_paths"], "pages.latest_description",
                         repo=cfg["latest_repo"])
        written.append(write(site / path / "index.html", with_tags(html, tags)))
    return written


def write_results(cfg: dict, site: Path, root: Path = ROOT) -> list[Path]:
    """The frozen result in every language, from the tracked [results_file]."""
    doc = json.loads((root / cfg["results_file"]).read_text(encoding="utf-8"))
    results.assert_clean(doc)
    policy = load("policy")
    logo = results.logo(root / cfg["landing"]["logo"])
    data_url = cfg["landing"]["repo_url"] + cfg["data_link_path"] + cfg["results_file"]
    found = drafts_page.load(root / cfg["results_drafts_file"])
    if found is not None and drafts_page.problems(doc, found, cfg["results_draft_actions"]):
        raise ValueError(f"{cfg['results_drafts_file']} does not match {cfg['results_file']}")
    drafts = drafts_page.by_number(found)
    written = []
    for lang, path in cfg["results_paths"].items():
        html = results.render(doc, lang, cfg, frozen=True, logo_svg=logo,
                              list_actions=policy["digest"]["list_actions"], data_url=data_url, drafts=drafts)
        tags = head_tags(cfg, lang, page_title(html), cfg["results_paths"], "pages.results_description",
                         repo=doc["repo"])
        written.append(write(site / path / "index.html", with_tags(html, tags)))
    return written


def build(runs: Path, site: Path, root: Path = ROOT, latest: Path | None = None) -> list[Path]:
    cfg = load("pages")
    site.mkdir(parents=True, exist_ok=True)
    written = []
    for lang, path in cfg["digest_paths"].items():
        found = find_page(runs, lang)
        html = found.read_text(encoding="utf-8")
        tags = head_tags(cfg, lang, page_title(html), cfg["digest_paths"])
        written.append(write(site / path / "index.html", with_tags(html, tags)))
    first = next(iter(cfg["digest_paths"]))
    written.append(write_summary(cfg, find_page(runs, first).parent, site / cfg["digest_paths"][first]))
    for lang, path in cfg["paths"].items():
        tags = head_tags(cfg, lang, escape(t("landing.title", lang)), description_key="landing.description")
        written.append(write(site / path / "index.html", build_landing.page(cfg, lang, tags, root)))
    written.extend(write_results(cfg, site, root))
    written.extend(write_latest(cfg, latest, site, root))
    written.extend(build_check.build(cfg, site, lambda lang, title: head_tags(
        cfg, lang, title, cfg["check"]["paths"], "check.description", repo=cfg["check"]["repo"]), root))
    build_landing.copy_assets(cfg, site, root)
    for key in ("image", "icon"):
        shutil.copyfile(root / cfg[key], site / Path(cfg[key]).name)
    (site / ".nojekyll").touch()
    return written


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 2
    for path in build(Path(argv[0]), Path(argv[1]), latest=Path(argv[2]) if len(argv) == 3 else None):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

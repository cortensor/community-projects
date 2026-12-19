"""The "check one thread" pages (ADR 0034), called by scripts/build_pages.py.

Each language gets SITE_DIR/<[check] paths>index.html; the files in [check] files are copied byte for byte under
<[landing] assets_out><[check] py_out>, where the page's script fetches them into Pyodide. Words come from
locales/<lang>.toml [check], colours from the digest tokens and docs/site/token.css.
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

from followthrough import __version__, config, page, results
from followthrough.config import t

FS_ROOT = "/followthrough"  # where the files sit in Pyodide's file system; config.py finds config/ next to src/


def pyodide_version(url: str) -> str:
    """"314.0.8" from ".../pyodide/v314.0.8/full/"."""
    part = next((p for p in url.split("/") if p.startswith("v") and p[1:2].isdigit()), "")
    return part[1:]


def strings(lang: str) -> dict[str, str]:
    """The texts the script shows, unfilled: it fills {number}, {repo}, {n}, {remaining}, {limit}, {time}."""
    keys = ("button", "busy", "loading", "reading", "rate_left", "requests", "as_of", "closed", "err_invalid",
            "err_not_found", "err_rate_limited", "err_offline", "err_http", "err_python", "frozen_link")
    every = config.strings(lang)
    return {key: every[f"check.{key}"] for key in keys}


def render(cfg: dict, lang: str, root: Path = ROOT) -> str:
    check = cfg["check"]
    site, repo, path = cfg["site_url"], check["repo"], check["paths"][lang]
    assets = "../" * path.count("/") + cfg["landing"]["assets_out"]
    other = next(code for code in check["paths"] if code != lang)
    py_url = assets + check["py_out"]
    files = "\n".join(f'<li><a href="{escape(py_url + f)}">{escape(Path(f).name)}</a></li>' for f in check["files"])
    data = {
        "lang": lang, "repo": repo, "pyodide_url": check["pyodide_url"], "packages": check["packages"],
        "files": check["files"], "py_url": py_url, "fs_root": FS_ROOT,
        "thread_url": cfg["thread_url"].replace("{repo}", repo), "thread_paths": cfg["thread_paths"],
        "frozen_url": site + cfg["results_paths"][lang], "strings": strings(lang),
    }
    css = "".join((page.TEMPLATES / name).read_text(encoding="utf-8") for name in ("digest.css", "results.css"))
    css += (root / cfg["landing"]["source_dir"] / "token.css").read_text(encoding="utf-8")
    css += (page.TEMPLATES / "check.css").read_text(encoding="utf-8")
    fields = {
        "lang": escape(lang),
        "title": escape(t("check.title", lang, repo=repo)),
        "css": css.replace("$assets", assets),
        "logo": results.logo(root / cfg["landing"]["logo"]),
        "home_url": escape(site + cfg["paths"][lang]),
        "nav_label": escape(t("landing.nav_label", lang)),
        "frozen_url": escape(site + cfg["results_paths"][lang]),
        "frozen": escape(t("results.nav_frozen", lang)),
        "other_lang": escape(other),
        "other_lang_url": escape(site + check["paths"][other]),
        "other_lang_name": escape(t("landing.lang_other", lang)),
        "repo_url": escape(cfg["landing"]["repo_url"]),
        "code": escape(t("landing.nav_code", lang)),
        "heading": escape(t("check.heading", lang)),
        "intro": escape(t("check.intro", lang, repo=repo)),
        "field_label": escape(t("check.field_label", lang)),
        "placeholder": escape(t("check.placeholder", lang)),
        "button": escape(t("check.button", lang)),
        "rate_note": escape(t("check.rate_note", lang)),
        "mode_note": escape(t("check.mode_note", lang)),
        "alone_note": escape(t("check.alone_note", lang)),
        "files_heading": escape(t("check.files_heading", lang)),
        "files_note": escape(t("check.files_note", lang, version=pyodide_version(check["pyodide_url"]))),
        "files": files,
        "privacy": escape(t("check.privacy", lang)),
        "made_by": escape(t("page.made_by", lang, version=__version__)),
        "config": json.dumps(data, ensure_ascii=False).replace("</", "<\\/"),
        "assets": escape(assets),
    }
    return Template((page.TEMPLATES / check["template"]).read_text(encoding="utf-8")).substitute(fields)


def copy_files(cfg: dict, site: Path, root: Path = ROOT) -> list[Path]:
    """The Python, config and locale files the page runs, byte for byte."""
    out = site / cfg["landing"]["assets_out"] / cfg["check"]["py_out"]
    written = []
    for rel in cfg["check"]["files"]:
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, target)
        written.append(target)
    return written


def build(cfg: dict, site: Path, head_tags, root: Path = ROOT) -> list[Path]:
    """Both language pages plus the copied files; `head_tags(lang, title)` gives the <head> additions."""
    written = []
    for lang, path in cfg["check"]["paths"].items():
        html = render(cfg, lang, root)
        title = escape(t("check.title", lang, repo=cfg["check"]["repo"]))
        html = html.replace("</head>", head_tags(lang, title) + "</head>", 1)
        out = site / path / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html, encoding="utf-8")
        written.append(out)
    return written + copy_files(cfg, site, root)

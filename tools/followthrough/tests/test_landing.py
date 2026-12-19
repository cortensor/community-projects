"""The landing page of the public demo site (ADR 0017): built from locale text and config only, styled only through
the generated tokens, and every local link resolves in the built site."""

from __future__ import annotations

import importlib.util
import json
import re
import tomllib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE_SRC = ROOT / "docs" / "site"


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_pages = _module("build_pages")
build_landing = build_pages.build_landing
DIGEST_JSON = {"schema": 1, "repo": "o/sandbox", "as_of": "2026-11-20T09:00:00Z", "threads": 6, "guard_rejected": 1, "read_failed": 0,
               "counts": {"FOLLOW_UP_DUE": 2, "TAKEOVER_ALLOWED": 1, "READY_TO_VERIFY": 2, "NO_ACTION": 1}, "items": [{"number": 1}]}
METRICS_JSON = {"schema": 1, "guard": {"checked": 6, "rejected": 1}, "usd": 0.0}
PAGE = '<!doctype html>\n<html lang="{lang}">\n<head>\n<title>Digest {lang}</title>\n</head>\n<body><p>{lang}</p></body>\n</html>\n'


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.refs: list[str] = []
        self.tags: list[tuple[str, dict]] = []

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        self.tags.append((tag, found))
        for key in ("href", "src"):
            if found.get(key):
                self.refs.append(found[key])


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("pages")
    for lang in ("en", "ms"):
        folder = base / "runs" / lang / "2026-11-20"
        folder.mkdir(parents=True)
        (folder / "digest.html").write_text(PAGE.format(lang=lang), encoding="utf-8")
        (folder / "digest.json").write_text(json.dumps(DIGEST_JSON), encoding="utf-8")
        (folder / "metrics.json").write_text(json.dumps(METRICS_JSON), encoding="utf-8")
    build_pages.build(base / "runs", base / "site")
    return base / "site"


def _cfg() -> dict:
    return build_pages.load("pages")


# --- renderer -------------------------------------------------------------------------------------------------------

def test_render_fills_text_context_lists_and_conditions() -> None:
    template = '<p>{{a}}</p><b>{{@x.y}}</b><!--if @x.z-->Z<!--/if--><!--if @x.none-->N<!--/if--><!--each items--><i>{{.v}}</i><!--/each-->'
    out = build_landing.render(template, {"a": "<A>", "items": [{"v": "1"}, {"v": "&"}]},
                               {"x": {"y": "Y", "z": "on", "none": ""}})
    assert out == "<p>&lt;A&gt;</p><b>Y</b>Z<i>1</i><i>&amp;</i>"


@pytest.mark.parametrize("template", ["{{missing}}", "{{@nope.x}}", "<!--each missing-->x<!--/each-->", "<!--if @a-->"])
def test_render_fails_loudly(template: str) -> None:
    with pytest.raises(build_landing.TemplateError):
        build_landing.render(template, {}, {"a": "1"})


@pytest.mark.parametrize(("page", "target", "expected"), [
    ("", "", "./"), ("", "digest/", "digest/"), ("ms/", "digest/", "../digest/"), ("ms/", "ms/digest/", "digest/"),
    ("ms/", "", "../"), ("", "ms/", "ms/"), ("", "assets/", "assets/"), ("ms/", "assets/", "../assets/"),
])
def test_relative_links(page: str, target: str, expected: str) -> None:
    assert build_landing.relative(page, target) == expected


def test_inline_logo_is_decorative_and_sized() -> None:
    svg = build_landing.inline_logo((ROOT / _cfg()["landing"]["logo"]).read_text(encoding="utf-8"), 36)
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert 'aria-hidden="true"' in svg and "<title" not in svg and "aria-labelledby" not in svg
    assert svg.split(">", 1)[0].count('width="36"') == 1
    assert len(svg.encode()) <= 2048


# --- the built pages ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("lang", ["en", "ms"])
def test_landing_page_language_tokens_first_and_local_links_resolve(site: Path, lang: str) -> None:
    cfg = _cfg()
    path = cfg["paths"][lang]
    html = (site / path / "index.html").read_text(encoding="utf-8")
    assert f'<html lang="{lang}">' in html
    assert html.index("token.css") < html.index("landing.css")
    parser = _Links()
    parser.feed(html)
    base = "https://site.test/" + path
    for ref in parser.refs:
        if ref.startswith(("http://", "https://", "#")):
            continue
        local = urljoin(base, ref).removeprefix("https://site.test/")
        target = site / local
        assert (target / "index.html" if local.endswith("/") or not local else target).exists(), ref
    assert sum(1 for tag, _ in parser.tags if tag == "svg") >= 1  # the inline brand mark
    imgs = [a for tag, a in parser.tags if tag == "img"]
    assert all(a.get("width") and a.get("height") and "alt" in a for a in imgs)


def test_every_landing_text_comes_from_the_locale(site: Path) -> None:
    for lang, path in _cfg()["paths"].items():
        html = (site / path / "index.html").read_text(encoding="utf-8")
        text = tomllib.loads((ROOT / "locales" / f"{lang}.toml").read_text(encoding="utf-8"))["landing"]
        for key in ("hero_title", "hero_lede", "cta_primary", "cta_secondary", "footer_note"):
            assert build_landing.escape(text[key]) in html, key


def test_template_holds_no_copy() -> None:
    template = (SITE_SRC / _cfg()["landing"]["template"]).read_text(encoding="utf-8")
    body = template.split("<body>", 1)[1]
    visible = re.sub(r"<script.*?</script>|<!--.*?-->|<[^>]+>|\{\{[^}]+\}\}", " ", body, flags=re.S)
    assert set(visible.split()) <= {"Follow-Through"}


def test_landing_assets_are_copied(site: Path) -> None:
    land = _cfg()["landing"]
    out = site / land["assets_out"]
    for name in land["copy"]:
        assert (out / name).exists(), name
    fonts = sorted(p.name for p in (out / "fonts").iterdir())
    assert len([f for f in fonts if f.endswith(".woff2")]) >= 2 and "OFL.txt" in fonts
    for frame in land["shots"].values():
        for scheme in ("light", "dark"):
            if frame.get(scheme):
                assert (out / frame[scheme]).stat().st_size <= 80 * 1024


# --- styles ---------------------------------------------------------------------------------------------------------

COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(rgba?|hsla?|oklch|oklab|lab|lch)\(|(?<![\w-])(white|black|red|blue|green|gray|grey)(?![\w-])")


@pytest.mark.parametrize("css", sorted(p.name for p in SITE_SRC.glob("*.css") if p.name != "token.css"))
def test_page_styles_use_only_tokens(css: str) -> None:
    text = re.sub(r"/\*.*?\*/", "", (SITE_SRC / css).read_text(encoding="utf-8"), flags=re.S)
    assert not COLOUR.search(text), COLOUR.search(text)


def test_one_column_hero_shows_the_product_before_the_lede() -> None:
    """On phones the frames sit right after the headline and actions, so the real digest is on the first screen."""
    css = re.sub(r"/\*.*?\*/", "", (SITE_SRC / "landing.css").read_text(encoding="utf-8"), flags=re.S)
    block = re.search(r"@media \(max-width: 959px\) \{(.*?)\n\}", css, flags=re.S)
    assert block, "no one-column hero rule"
    rules = block.group(1)
    assert re.search(r"\.hero-text \{ display: contents; \}", rules)
    order = {name: int(re.search(rf"\.hero \.{name} \{{ order: (\d+);", rules).group(1)) for name in ("actions", "stage", "lede", "note")}
    assert order["actions"] < order["stage"] < order["lede"] < order["note"], order


def test_phone_hero_headline_is_smaller_so_the_product_starts_on_the_first_screen() -> None:
    """On a phone (≤ 430 px) the headline is set smaller and runs the full width, so the frames move up into the first screen."""
    css = re.sub(r"/\*.*?\*/", "", (SITE_SRC / "landing.css").read_text(encoding="utf-8"), flags=re.S)
    block = re.search(r"@media \(max-width: 430px\) \{(.*?)\n\}", css, flags=re.S)
    assert block, "no phone hero rule"
    rules = block.group(1)
    h1 = re.search(r"\.hero h1 \{([^}]*)\}", rules)
    assert h1, "the phone rule does not set the headline"
    assert "max-width: none" in h1.group(1)
    size = re.search(r"font-size: clamp\(var\(--saiz-telefon-h1\) \* ([\d.]+),", h1.group(1))
    wide = re.search(r"\.hero h1 \{ font-size: clamp\(var\(--saiz-telefon-h1\) \* ([\d.]+),", css)
    assert size and wide and float(size.group(1)) < float(wide.group(1)), "the phone headline is not smaller"
    assert re.search(r"\.hero \.stage \{ margin-top: calc\(var\(--jarak-unit\) \* [\d.]+\); \}", rules)


def test_no_blur_glass_or_shouting_labels() -> None:
    for path in SITE_SRC.glob("*.*"):
        if path.suffix not in {".css", ".html", ".js"}:
            continue
        text = path.read_text(encoding="utf-8")
        assert "backdrop-filter" not in text and not re.search(r"filter:\s*blur", text), path.name
        assert "text-transform: uppercase" not in text and "uppercase" not in text, path.name
        assert "fonts.googleapis" not in text and "cdn." not in text, path.name


def test_landing_locale_keys_match() -> None:
    keys = [set(tomllib.loads((ROOT / "locales" / f"{lang}.toml").read_text(encoding="utf-8"))["landing"]) for lang in ("en", "ms")]
    assert keys[0] == keys[1]


# --- sections, proof panel, FAQ, demo (R2) ----------------------------------------------------------------------------

def _landing(site: Path, lang: str) -> tuple[str, _Links]:
    html = (site / _cfg()["paths"][lang] / "index.html").read_text(encoding="utf-8")
    parser = _Links()
    parser.feed(html)
    return html, parser


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_landing_has_six_headed_sections_and_every_anchor_lands(site: Path, lang: str) -> None:
    html, parser = _landing(site, lang)
    assert sum(1 for tag, _ in parser.tags if tag == "h2") >= 6
    assert sum(1 for tag, _ in parser.tags if tag == "section") >= 6
    ids = {a["id"] for _, a in parser.tags if a.get("id")}
    anchors = {ref[1:] for ref in parser.refs if ref.startswith("#")}
    assert {"how", "proof", "faq", "demo"} <= anchors <= ids


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_faq_and_lists_come_from_the_locale_in_both_languages(site: Path, lang: str) -> None:
    html, parser = _landing(site, lang)
    text = build_landing.locale(lang)
    assert len(text["faq"]) >= 5
    assert sum(1 for tag, _ in parser.tags if tag == "details") == len(text["faq"])
    for key, fields in (("faq", ("q", "a")), ("how_steps", ("title", "text")), ("proof_measured", ("lead", "text")),
                        ("problem_rules", ("rule", "action"))):
        for item in text[key]:
            for field in fields:
                assert build_landing.escape(item[field]) in html, (key, field)


def test_locale_lists_have_the_same_length_in_both_languages() -> None:
    en, ms = build_landing.locale("en"), build_landing.locale("ms")
    for key, value in en.items():
        if isinstance(value, list):
            assert len(value) == len(ms[key]), key
            assert [sorted(item) for item in value] == [sorted(item) for item in ms[key]], key
    known = set(_cfg()["landing"]["actions"])
    assert {rule["code"] for rule in en["problem_rules"]} <= known


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_proof_panel_loads_the_published_summary(site: Path, lang: str) -> None:
    cfg = _cfg()
    _, parser = _landing(site, lang)
    slots = [a["data-hidup"] for _, a in parser.tags if "data-hidup" in a]
    assert len(slots) == 1
    local = urljoin("https://site.test/" + cfg["paths"][lang], slots[0]).removeprefix("https://site.test/")
    data = json.loads((site / local).read_text(encoding="utf-8"))
    codes = [a["data-code"] for tag, a in parser.tags if tag == "span" and "data-code" in a and a.get("class") is None]
    assert codes == cfg["landing"]["actions"] == [row["code"] for row in data["actions"]]
    states = {a["data-keadaan"] for _, a in parser.tags if "data-keadaan" in a}
    assert states == {"muat", "ada", "kosong", "ralat"}


def test_summary_holds_the_digest_counts_in_config_order_and_no_thread_text() -> None:
    order = _cfg()["landing"]["actions"]
    data = build_landing.summary(DIGEST_JSON, METRICS_JSON, order)
    assert [row["code"] for row in data["actions"]] == order
    assert {row["code"]: row["count"] for row in data["actions"] if row["count"]} == DIGEST_JSON["counts"]
    assert sum(row["count"] for row in data["actions"]) == DIGEST_JSON["threads"]
    assert (data["checked"], data["rejected"], data["read_failed"], data["usd"]) == (6, 1, 0, "0.00")
    assert data["date"] == "2026-11-20" and "items" not in data


def test_demo_section_links_and_video_only_when_set(site: Path) -> None:
    cfg = _cfg()["landing"]
    html, parser = _landing(site, "en")
    hrefs = set(parser.refs)
    assert cfg["demo_url"] in hrefs and cfg["demo_guide_url"] in hrefs and cfg["results_url"] in hrefs
    assert bool("<video" in html or (cfg["video_url"] and cfg["video_url"] in hrefs)) == bool(cfg["video_url"])
    assert build_landing.escape(build_landing.locale("en")["demo_command"]) in html


# --- demo video (click to load) and the measured numbers -------------------------------------------------------------

VIDEO_ID = "AbC_d-12345"


def _video_cfg(url: str = f"https://youtu.be/{VIDEO_ID}", seconds: int = 165) -> dict:
    cfg = _cfg()
    cfg["landing"] = {**cfg["landing"], "video_url": url, "video_seconds": seconds}
    return cfg


@pytest.mark.parametrize("url", [f"https://youtu.be/{VIDEO_ID}", f"https://www.youtube.com/watch?v={VIDEO_ID}&t=3",
                                 f"https://youtube.com/embed/{VIDEO_ID}", f"https://youtu.be/{VIDEO_ID}?si=x"])
def test_video_id_comes_from_any_youtube_address(url: str) -> None:
    assert build_landing.video_id(url) == VIDEO_ID


@pytest.mark.parametrize("url", ["https://vimeo.com/123", "https://youtu.be/", "not a url"])
def test_video_id_refuses_other_addresses(url: str) -> None:
    with pytest.raises(ValueError):
        build_landing.video_id(url)


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_video_player_loads_nothing_from_youtube_before_play(lang: str) -> None:
    cfg = _video_cfg()
    land = cfg["landing"]
    html = build_landing.page(cfg, lang, "")
    parser = _Links()
    parser.feed(html)
    assert "<iframe" not in html
    assert not [r for r in parser.refs if "youtube" in r and not r.startswith(land["video_url"])]  # only the plain link
    watch = [a for tag, a in parser.tags if a.get("data-video")]
    assert len(watch) == 1 and watch[0]["data-video"] == land["video_embed"] + VIDEO_ID
    assert land["video_embed"].startswith("https://www.youtube-nocookie.com/")
    poster = [a for tag, a in parser.tags if tag == "img" and a.get("src", "").endswith(land["video_poster"])]
    assert len(poster) == 1 and poster[0]["width"] and poster[0]["height"]
    assert (SITE_SRC / land["video_poster"]).is_file()
    assert build_landing.locale(lang)["video_play"] in html and "2:45" in html


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_video_has_its_own_titled_section_right_after_the_hero(lang: str) -> None:
    html = build_landing.page(_video_cfg(), lang, "")
    hero_end = html.index("</section>", html.index('class="wrap hero"'))
    section = re.search(r'<section class="wrap band watch-band" id="watch" aria-labelledby="(watch-title)">', html)
    assert section and section.start() > hero_end
    assert html[hero_end + len("</section>"):section.start()].strip() == ""  # nothing between the hero and the video
    assert re.search(r'<h2 id="watch-title">[^<]+</h2>', html)
    assert section.start() < html.index('class="watch"') < html.index("problem-title")
    assert html.count('class="watch"') == 1


def test_video_poster_is_a_dated_live_run_not_a_fixture_screenshot() -> None:
    cfg = _video_cfg()
    land = cfg["landing"]
    fixture_shots = {frame[s] for frame in land["shots"].values() for s in ("light", "dark") if s in frame}
    assert land["video_poster"] not in fixture_shots
    run = land["video_poster_run"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", run)
    for lang in ("en", "ms"):
        html = build_landing.page(cfg, lang, "")
        assert f'<time datetime="{run}">{run[:10]} {run[11:16]} UTC</time>' in html
        assert build_landing.locale(lang)["video_poster_note"] in html


def test_video_length_is_optional() -> None:
    html = build_landing.page(_video_cfg(seconds=0), "en", "")
    assert re.search(r'<b class="length">\s*</b>', html)


def test_no_player_without_a_video_address(site: Path) -> None:
    assert _cfg()["landing"]["video_url"] or "data-video" not in (site / "index.html").read_text(encoding="utf-8")


def test_player_script_takes_the_address_from_the_page() -> None:
    script = (SITE_SRC / "landing.js").read_text(encoding="utf-8")
    assert "data-video" in script or "dataset.video" in script
    assert "youtube" not in script.lower()


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_measured_numbers_on_the_page_are_in_the_test_results(lang: str) -> None:
    results = (ROOT / "docs" / "TEST-RESULTS.md").read_text(encoding="utf-8")
    for item in build_landing.locale(lang)["proof_measured"]:
        for number in re.findall(r"\d[\d,.]*\d|\d", item["lead"] + " " + item["text"]):
            assert re.search(rf"(?<![\d.]){re.escape(number.replace(',', ''))}(?![\d])", results.replace(",", "")), number


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_hero_opens_on_the_frozen_result(site: Path, lang: str) -> None:
    """The hero's main button, browser bar and frames show the frozen result (ADR 0030), not the synthetic sample."""
    cfg = _cfg()
    html, _ = _landing(site, lang)
    hero = html.split('class="wrap hero"', 1)[1].split("</section>", 1)[0]
    button = re.search(r'<a class="button" href="([^"]+)"', hero)
    page_url = urljoin(cfg["site_url"] + cfg["paths"][lang], button[1])
    assert page_url == cfg["site_url"] + cfg["results_paths"][lang]
    host = cfg["site_url"].split("://", 1)[-1]
    assert f"<span>{host}{cfg['results_paths'][lang]}</span>" in hero
    assert cfg["shots"]["page"] == "results"
    note = build_landing.locale(lang)["hero_note"]
    assert str(json.loads((ROOT / cfg["results_file"]).read_text(encoding="utf-8"))["threads"]) in note


def test_video_poster_is_the_frozen_result() -> None:
    """scripts/poster.py photographs the frozen result page and refuses any other run (ADR 0030)."""
    cfg = _cfg()
    doc = json.loads((ROOT / cfg["results_file"]).read_text(encoding="utf-8"))
    assert doc["mode"] == "live"
    assert cfg["landing"]["video_poster_run"] == doc["run"]["started_at"]

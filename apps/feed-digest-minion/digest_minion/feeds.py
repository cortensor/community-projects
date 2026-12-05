"""RSS/Atom fetching and parsing using only the Python standard library.

The parser is deliberately small and forgiving: it handles the two shapes that
cover nearly every public feed (RSS 2.0 ``<item>`` and Atom ``<entry>``),
keeps namespaces out of the way by matching on local tag names, and never
raises on a single malformed entry -- a bad item is skipped, not fatal.
"""

from __future__ import annotations

import hashlib
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

USER_AGENT = "feed-digest-minion/0.1.0 (+https://github.com/ruisuskill/feed-digest-minion)"
FETCH_TIMEOUT_SECONDS = 30
MAX_SUMMARY_CHARS = 500


@dataclass
class FeedItem:
    """One feed entry, normalised across RSS and Atom."""

    feed_title: str
    title: str
    link: str
    published: str = ""
    summary: str = ""
    guid: str = ""
    feed_url: str = ""

    def __post_init__(self) -> None:
        if not self.guid:
            basis = self.link or self.title
            self.guid = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:24]

    def to_dict(self) -> dict:
        return {
            "feed": self.feed_title,
            "title": self.title,
            "link": self.link,
            "published": self.published,
            "summary": self.summary,
            "guid": self.guid,
        }


@dataclass
class FeedResult:
    url: str
    title: str = ""
    items: list[FeedItem] = field(default_factory=list)
    error: str = ""


def _local(tag: str) -> str:
    """Strip an XML namespace from a tag name."""
    return tag.rsplit("}", 1)[-1]


def _child_text(elem: ET.Element, names: tuple[str, ...]) -> str:
    for child in elem:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _atom_link(elem: ET.Element) -> str:
    fallback = ""
    for child in elem:
        if _local(child.tag) != "link":
            continue
        href = child.get("href", "")
        rel = child.get("rel", "alternate")
        if rel == "alternate" and href:
            return href
        fallback = fallback or href
    return fallback


def _clean_summary(raw: str) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_SUMMARY_CHARS:
        text = text[:MAX_SUMMARY_CHARS].rsplit(" ", 1)[0] + " ..."
    return text


def parse_feed(xml_bytes: bytes, url: str) -> FeedResult:
    """Parse RSS 2.0 or Atom XML bytes into a FeedResult. Never raises."""
    result = FeedResult(url=url)
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        result.error = f"XML parse error: {exc}"
        return result

    root_name = _local(root.tag)
    if root_name == "feed":  # Atom
        result.title = _child_text(root, ("title",))
        for entry in root:
            if _local(entry.tag) != "entry":
                continue
            item = FeedItem(
                feed_title=result.title,
                title=_child_text(entry, ("title",)),
                link=_atom_link(entry),
                published=_child_text(entry, ("published", "updated")),
                summary=_clean_summary(_child_text(entry, ("summary", "content"))),
                guid=_child_text(entry, ("id",)),
            )
            if item.title:
                result.items.append(item)
        for item in result.items:
            item.feed_url = url
        return result

    # RSS 2.0 / RDF: find the channel, then its items.
    channel = root if root_name == "channel" else None
    if channel is None:
        for child in root:
            if _local(child.tag) == "channel":
                channel = child
                break
    container = channel if channel is not None else root
    if channel is not None:
        result.title = _child_text(channel, ("title",))
    for elem in container.iter():
        if _local(elem.tag) != "item":
            continue
        item = FeedItem(
            feed_title=result.title,
            title=_child_text(elem, ("title",)),
            link=_child_text(elem, ("link",)),
            published=_child_text(elem, ("pubDate", "date")),
            summary=_clean_summary(_child_text(elem, ("description", "summary"))),
            guid=_child_text(elem, ("guid",)),
            feed_url=url,
        )
        if item.title:
            result.items.append(item)
    return result


def fetch_feed(url: str) -> FeedResult:
    """Fetch one feed over HTTP(S) and parse it. Errors land in FeedResult.error."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            payload = response.read()
    except Exception as exc:  # network errors are data for the caller, not crashes
        return FeedResult(url=url, error=f"{type(exc).__name__}: {exc}")
    return parse_feed(payload, url)

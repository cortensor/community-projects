"""Offline tests for the RSS/Atom parser. No network, no model."""

from digest_minion.feeds import parse_feed

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>Example News</title><link>https://example.com</link>
<item><title>First Post</title><link>https://example.com/1</link>
<guid>post-1</guid><pubDate>Thu, 04 Dec 2026 10:00:00 GMT</pubDate>
<description>&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;</description></item>
<item><title>Second Post</title><link>https://example.com/2</link>
<pubDate>Thu, 04 Dec 2026 11:00:00 GMT</pubDate>
<description>Plain summary</description></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Atom Blog</title>
<entry><title>Atom Entry</title>
<link rel="alternate" href="https://blog.example.com/a"/>
<id>urn:uuid:1234</id><published>2026-12-04T09:00:00Z</published>
<summary>Atom summary</summary></entry>
</feed>"""


def test_parse_rss_items():
    result = parse_feed(RSS, "https://example.com/feed")
    assert result.error == ""
    assert result.title == "Example News"
    assert len(result.items) == 2
    first = result.items[0]
    assert first.title == "First Post"
    assert first.link == "https://example.com/1"
    assert first.guid == "post-1"
    assert "Hello" in first.summary and "<p>" not in first.summary


def test_parse_rss_missing_guid_falls_back_to_hash():
    result = parse_feed(RSS, "https://example.com/feed")
    second = result.items[1]
    assert second.guid  # derived from the link
    assert second.guid != "post-1"


def test_parse_atom_entry():
    result = parse_feed(ATOM, "https://blog.example.com/feed")
    assert result.error == ""
    assert result.title == "Atom Blog"
    assert len(result.items) == 1
    entry = result.items[0]
    assert entry.title == "Atom Entry"
    assert entry.link == "https://blog.example.com/a"
    assert entry.guid == "urn:uuid:1234"


def test_parse_garbage_reports_error_not_exception():
    result = parse_feed(b"this is not xml", "https://example.com/bad")
    assert result.items == []
    assert "XML parse error" in result.error

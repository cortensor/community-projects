"""Read-only web tools for the research-brief agent.

No API keys, no paid services: web search runs against the public Bing
HTML endpoint and page fetching is a plain HTTP GET. Both tools are
read-only and idempotent, so the OpenMinion action policy runs them
without a confirmation prompt.
"""

from __future__ import annotations

import html as html_lib
from html.parser import HTMLParser
import http.client
import ipaddress
import re
import socket
import urllib.error
import zlib
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from openminion import tool

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
SEARCH_TIMEOUT_SECONDS = 20
FETCH_TIMEOUT_SECONDS = 20
MAX_FETCH_CHARS = 6000
MAX_RESULTS = 5

# URLs the tools actually returned during this process, in first-seen
# order. run_brief uses this as the citation source, because the model
# sometimes forgets to list its sources in the final answer even though
# it searched. Only real tool-returned URLs ever land here.
RETURNED_URLS: list[str] = []
# Final URLs of pages fetch_url actually opened, first-seen order. The
# brief cites these before search-result URLs: a search alone records
# up to 5 URLs per query, so first-seen order would fill the citation
# cap with results the model may never have read and push the pages it
# did read out of the list.
FETCHED_URLS: list[str] = []


def _record_url(url: str) -> None:
    if url and url not in RETURNED_URLS:
        RETURNED_URLS.append(url)


def _record_fetched_url(url: str) -> None:
    _record_url(url)
    if url and url not in FETCHED_URLS:
        FETCHED_URLS.append(url)


def recorded_urls() -> list[str]:
    """URLs returned by the tools so far, in first-seen order."""
    return list(RETURNED_URLS)


def fetched_urls() -> list[str]:
    """Final URLs of pages actually opened, in first-seen order."""
    return list(FETCHED_URLS)


def clear_recorded_urls() -> None:
    """Forget URLs from earlier runs in this process.

    run_brief calls this before each run so citations from a previous
    topic can never leak into the next brief.
    """
    RETURNED_URLS.clear()
    FETCHED_URLS.clear()

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _clean(text: str) -> str:
    """Strip tags/entities and collapse whitespace."""
    text = _TAG_RE.sub(" ", text)
    text = html_lib.unescape(text)
    return _WS_RE.sub(" ", text).strip()


_SKIP_TAGS = {"script", "style", "noscript", "template", "iframe"}
_VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
_HIDDEN_STYLE_RE = re.compile(
    r"(?:display\s*:\s*none(?![\w-])|visibility\s*:\s*(?:hidden|collapse)(?![\w-])"
    # opacity/font-size of exactly 0 renders nothing a reader can
    # see; 0.5 must stay visible, so the zero may not be followed
    # by another digit or a decimal point.
    r"|opacity\s*:\s*0(?:\.0+)?%?(?![\d.])"
    r"|font-size\s*:\s*0(?:\.0+)?(?:px|em|rem|pt|%)?(?![\d.]))",
    re.IGNORECASE,
)


class _VisibleTextParser(HTMLParser):
    """Extract only text a reader would actually see.

    Tag-stripping leaked every hidden subtree to the model as page
    text "actually read": comments, script/style/noscript/template
    bodies, and elements hidden with the `hidden` attribute or inline
    `display:none`/`visibility:hidden` (the classic SEO/injection
    hiding spots). A real parser tracks nested hidden subtrees, where
    a regex stops at the first close tag and leaks the tail.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_stack: list[str] = []
        # Closed <details> renders only its first <summary>; the rest
        # is not on screen until a reader expands it. Each entry:
        # [closed, summary_depth, summary_seen].
        self._details_stack: list[list] = []

    def _is_hidden(self, tag: str, attrs) -> bool:
        if tag in _SKIP_TAGS:
            return True
        # A <dialog> without `open` is display:none by default.
        if tag == "dialog" and all(name != "open" for name, _v in attrs):
            return True
        for name, value in attrs:
            if name == "hidden":
                return True
            if name == "style" and value and _HIDDEN_STYLE_RE.search(value):
                return True
        return False

    def handle_starttag(self, tag, attrs):
        if tag == "details":
            closed = all(name != "open" for name, _v in attrs)
            self._details_stack.append([closed, 0, False])
        elif tag == "summary" and self._details_stack:
            top = self._details_stack[-1]
            if not top[2]:
                top[2] = True
                top[1] = 1
            elif top[1]:
                top[1] += 1  # summary nested in the first summary
            # A second summary in closed details is not rendered.
        if self._skip_stack:
            if tag not in _VOID_TAGS:
                self._skip_stack.append(tag)
        elif self._is_hidden(tag, attrs) and tag not in _VOID_TAGS:
            self._skip_stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass  # self-closing: no text content either way

    def handle_endtag(self, tag):
        if tag == "details" and self._details_stack:
            self._details_stack.pop()
        elif tag == "summary" and self._details_stack:
            top = self._details_stack[-1]
            if top[1]:
                top[1] -= 1
        if tag in self._skip_stack:
            # Pop through the matching open tag (tolerates mis-nesting).
            while self._skip_stack:
                if self._skip_stack.pop() == tag:
                    break

    def handle_data(self, data):
        if self._skip_stack:
            return
        if any(closed and not depth for closed, depth, _s in self._details_stack):
            return
        self.parts.append(data)


def _visible_text(html: str) -> str:
    parser = _VisibleTextParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # malformed markup must not crash the tool
        pass
    return _WS_RE.sub(" ", " ".join(parser.parts)).strip()


def _is_public_ip(ip) -> bool:
    # is_global is the load-bearing check: it also excludes CGNAT shared
    # space (100.64.0.0/10), which is_private misses. fec0::/10 is the
    # deprecated IPv6 site-local range, which ipaddress still calls
    # global. Embedded-IPv4 forms are unwrapped by the caller.
    if isinstance(ip, ipaddress.IPv6Address) and ip in ipaddress.IPv6Network(
        "fec0::/10"
    ):
        return False
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _ip_is_public(ip) -> bool:
    """Public check including IPv6 forms embedding an IPv4 address."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _is_public_ip(ip.ipv4_mapped)
        embedded = [ip.sixtofour]
        if ip.teredo is not None:
            embedded.append(ip.teredo[0])
        if any(addr is not None and not _is_public_ip(addr) for addr in embedded):
            return False
    return _is_public_ip(ip)


def _normalize_host(host: str) -> str | None:
    """IDNA-normalize a hostname, or None when it is not a valid host.

    The resolver IDNA-maps lookalikes onto real addresses — fullwidth
    digits and ideographic dots ("１２７.0.0.1", "127。0。0。1") both
    resolve to 127.0.0.1 — so checks must run on the normalized form,
    not the spelling the model supplied.
    """
    host = host.strip().lower()
    if not host or any(ch.isspace() or ord(ch) < 0x20 for ch in host):
        return None
    try:
        host = host.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return None
    return host.rstrip(".") or None


_NUMERIC_PART_RE = re.compile(r"^(?:0[xX][0-9a-fA-F]+|[0-9]+)$")


def _parse_numeric_ipv4(host: str):
    """Parse inet_aton-style numeric IPv4 forms, or return None.

    The system resolver accepts far more than dotted quads: "127.1",
    "2130706433", "0x7f000001" and "0177.0.0.1" all resolve to
    127.0.0.1, and "2852039166" is the cloud metadata address
    169.254.169.254. ipaddress.ip_address() rejects those spellings,
    so without this they would pass as "public hostnames". Returns
    the IPv4Address for a valid numeric form, False for a
    numeric-looking host that is out of range / malformed (refuse it
    rather than guessing how a resolver would treat it), and None
    when the host is not numeric at all (a real hostname).
    """
    parts = host.split(".")
    if not all(_NUMERIC_PART_RE.match(part) for part in parts):
        return None
    if len(parts) > 4:
        return False
    values = []
    for part in parts:
        try:
            if part.lower().startswith("0x"):
                values.append(int(part, 16))
            elif len(part) > 1 and part.startswith("0"):
                values.append(int(part, 8))  # leading 0 means octal
            else:
                values.append(int(part, 10))
        except ValueError:
            return False  # e.g. "08": not valid octal, do not guess
    # inet_aton: leading parts are single bytes; the last part fills
    # all remaining bytes (a.b.c -> c is 16 bits, a.b -> 24, a -> 32).
    if any(value > 255 for value in values[:-1]):
        return False
    last_bits = 8 * (5 - len(values))
    if values[-1] >= 1 << last_bits:
        return False
    packed = 0
    for value in values[:-1]:
        packed = (packed << 8) | value
    packed = (packed << last_bits) | values[-1]
    return ipaddress.IPv4Address(packed)


def _is_public_web_url(url: str) -> bool:
    """True only for http(s) URLs on a public host.

    fetch_url takes model-supplied URLs, so it must never reach the
    machine it runs on: localhost, *.local, and literal private /
    loopback / link-local / reserved / CGNAT IPs are refused —
    including inet_aton spellings (127.1, 0x7f000001, 2130706433),
    IDNA lookalikes of them, and IPv6 forms embedding a non-public
    IPv4. Hostnames that merely *resolve* to a private address are
    checked separately in _host_resolves_public, at fetch time.
    """
    # Whitespace/control anywhere (a literal newline in a search href
    # passed on hostname alone) breaks the fetch and, once recorded,
    # injects lines into the Markdown Sources section. Percent-encoded
    # forms (%20) stay allowed.
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        return False
    # Characters that are never valid unencoded in a URL ("<>`^|{}\ and
    # backslash): a search href carrying them passed on hostname alone,
    # was recorded as a citation, and rendered raw into the Markdown
    # Sources section — `https://example.com/"><svg...>` is HTML
    # injection into the artifact, and a backslash is a host/path
    # ambiguity between urllib and browsers. Percent-encoded forms
    # (%22, %3C) stay allowed.
    if any(ch in '"<>`^|{}\\ ' for ch in url):
        return False
    try:
        parsed = urllib.parse.urlparse(url)
        hostname = parsed.hostname
        username, password, port = parsed.username, parsed.password, parsed.port
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not hostname:
        return False
    # Credentials in a model-supplied URL would be sent to the host and
    # then recorded as a citation; an invalid port is silently ignored
    # by urllib (it fetched the bare host), so refuse both up front.
    # An empty username ("https://@host/") is still a credential slot,
    # and a "%" in the host is an IPv6 zone id (local interface) or an
    # encoded host — neither is a plain public web URL.
    if username is not None or password is not None:
        return False
    if "%" in hostname:
        return False
    if port is not None and not 1 <= port <= 65535:
        return False
    host = _normalize_host(hostname)
    if host is None:
        return False
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return False
    numeric = _parse_numeric_ipv4(host)
    if numeric is False:
        return False
    if numeric is not None:
        return _is_public_ip(numeric)
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True  # a public hostname, not a literal IP
    return _ip_is_public(ip)


def _host_resolves_public(url: str) -> bool:
    """False when DNS positively resolves the host to a non-public IP.

    A public-looking hostname can still point at the local network
    (lvh.me and 127.0.0.1.nip.io resolve to loopback), so the literal
    check alone is not an SSRF guard. Resolution failure fails open:
    a proxy may still resolve the name, and the fetch itself will
    fail honestly if nobody can. (A rebinding race between this
    lookup and the connect remains possible; this stops the
    deterministic private-resolution cases.)
    """
    try:
        parsed = urllib.parse.urlparse(url)
        hostname, port = parsed.hostname, parsed.port
    except ValueError:
        return False
    if not hostname:
        return False
    host = _normalize_host(hostname)
    if host is None:
        return False
    if _parse_numeric_ipv4(host) is not None:
        return True  # literal address, already checked
    try:
        ipaddress.ip_address(host)
        return True  # literal IP, already checked
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(
            host,
            port or (443 if parsed.scheme == "https" else 80),
            proto=socket.IPPROTO_TCP,
        )
    except (socket.gaierror, UnicodeError, ValueError):
        return True
    for info in infos:
        sockaddr = info[4]
        try:
            ip = ipaddress.ip_address(str(sockaddr[0]).split("%")[0])
        except ValueError:
            return False
        if not _ip_is_public(ip):
            return False
    return True


class _PublicOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse redirects that land on a non-public host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_public_web_url(newurl) or not _host_resolves_public(newurl):
            raise urllib.error.URLError(
                f"redirect to non-public URL refused: {newurl!r}"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_PublicOnlyRedirectHandler())


def _get(url: str, timeout: int) -> tuple[str, str]:
    """GET a public URL; return (text, final URL after redirects)."""
    if not _is_public_web_url(url) or not _host_resolves_public(url):
        raise urllib.error.URLError(f"non-public URL refused: {url!r}")
    request = urllib.request.Request(
        url,
        # identity: a gzipped body would decode as gibberish text and
        # still be recorded as a read source.
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
    )
    with _OPENER.open(request, timeout=timeout) as response:
        raw = response.read(200_000)
        final_url = response.geturl()
        headers = getattr(response, "headers", None)
        charset = (
            headers.get_content_charset()
            if headers is not None and hasattr(headers, "get_content_charset")
            else None
        )
        content_type = (
            headers.get_content_type()
            if headers is not None and hasattr(headers, "get_content_type")
            else None
        )
        content_encoding = (
            (headers.get("Content-Encoding") or "").strip().lower()
            if headers is not None and hasattr(headers, "get")
            else ""
        )
    if not _is_public_web_url(final_url):
        raise urllib.error.URLError(f"redirect to non-public URL refused: {final_url!r}")
    # A search result can point at a PDF/image/archive. Decoding binary
    # as text hands the model gibberish and — worse — fetch_url would
    # record it as a page "actually read" and cite it first. Only
    # textual content may pass; a missing type is tolerated (some
    # servers omit it) but NUL bytes below still betray binary.
    if content_type and not (
        content_type.startswith("text/")
        or content_type
        in ("application/json", "application/xml", "application/xhtml+xml",
            "application/javascript")
        or content_type.endswith(("+json", "+xml"))
    ):
        raise urllib.error.URLError(
            f"non-text content refused: {content_type} at {final_url!r}"
        )
    # We ask for identity encoding, but some CDNs gzip anyway; decode
    # what we can and refuse the rest instead of returning gibberish.
    # decompressobj (not gzip.decompress) so a body truncated by the
    # 200 KB read cap still yields its readable prefix.
    if content_encoding in ("gzip", "x-gzip"):
        try:
            raw = zlib.decompressobj(31).decompress(raw, 400_000)
        except zlib.error as exc:
            raise urllib.error.URLError(
                f"undecodable gzip body at {final_url!r}: {exc}"
            ) from exc
    elif content_encoding == "deflate":
        try:
            raw = zlib.decompressobj().decompress(raw, 400_000)
        except zlib.error:
            try:
                raw = zlib.decompressobj(-zlib.MAX_WBITS).decompress(
                    raw, 400_000
                )
            except zlib.error as exc:
                raise urllib.error.URLError(
                    f"undecodable deflate body at {final_url!r}: {exc}"
                ) from exc
    elif content_encoding not in ("", "identity"):
        raise urllib.error.URLError(
            f"unsupported content-encoding refused: {content_encoding} "
            f"at {final_url!r}"
        )
    if b"\x00" in raw:
        raise urllib.error.URLError(
            f"binary content refused (NUL bytes) at {final_url!r}"
        )
    try:
        return raw.decode(charset or "utf-8", errors="ignore"), final_url
    except LookupError:  # bogus charset label from the server
        return raw.decode("utf-8", errors="ignore"), final_url


def _unwrap_bing_link(href: str) -> str:
    """Bing wraps result URLs in /ck/a?...&u=<base64-target>."""
    href = html_lib.unescape(href)
    if "/ck/a" in href:
        query = urllib.parse.urlparse(href).query
        encoded = urllib.parse.parse_qs(query).get("u", [""])[0]
        if encoded:
            import base64

            # Bing prefixes the base64 target with a 2-char version ("a1").
            candidates = [encoded[2:], encoded] if encoded.startswith("a1") else [encoded]
            for candidate in candidates:
                padded = candidate + "=" * (-len(candidate) % 4)
                try:
                    target = base64.urlsafe_b64decode(padded).decode(
                        "utf-8", "ignore"
                    )
                except (ValueError, UnicodeDecodeError):
                    continue
                parsed_target = urllib.parse.urlparse(target)
                if parsed_target.scheme in ("http", "https") and parsed_target.netloc:
                    return target
            return ""
    return href


def _parse_bing(html: str) -> list[tuple[str, str, str]]:
    """Parse Bing HTML results into (url, title, snippet) triples."""
    results = []
    for block in re.findall(r'<li class="b_algo"[^>]*>(.*?)</li>', html, re.S):
        link = re.search(
            r'<h2[^>]*><a[^>]+href="([^"]+)"[^>]*>(.*?)</a></h2>', block, re.S
        )
        if not link:
            continue
        url = _unwrap_bing_link(link.group(1))
        title = _clean(link.group(2))
        if not url or not title:
            continue
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if host == "bing.com" or host.endswith(".bing.com"):
            continue
        # Search results become citations, so only public web URLs may
        # pass — a result pointing at localhost/private space must not
        # be recorded (fetch_url would refuse it anyway).
        if not _is_public_web_url(url):
            continue
        if any(existing == url for existing, _t, _s in results):
            continue  # same page twice wastes a result slot + citation
        snippet_match = re.search(
            r'<div class="b_caption"><p[^>]*>(.*?)</p>', block, re.S
        )
        snippet = _clean(snippet_match.group(1)) if snippet_match else ""
        results.append((url, title, snippet))
        if len(results) >= MAX_RESULTS:
            break
    return results


def _search_once(query: str) -> list[tuple[str, str, str]]:
    url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query})
    html, _final = _get(url, SEARCH_TIMEOUT_SECONDS)
    return _parse_bing(html)


def _now_iso() -> str:
    """UTC timestamp for tool results.

    The OpenMinion freshness gate requires dated evidence in tool
    outputs (a ``retrieved_at`` key) before it accepts a current-events
    answer, so every tool result carries one.
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _result(data: str) -> dict:
    return {"data": data, "retrieved_at": _now_iso()}


@tool(min_scope="READ_ONLY", idempotent=True)
def search_web(query: str, count: int = 5) -> dict:
    """Search the public web and return the top results with URLs.

    Use this first to find sources about a topic, then open the most
    relevant ones with fetch_url. Returns one line per result:
    "title - url - snippet", plus the retrieval timestamp.
    Returns an error message when search fails.
    """
    if not isinstance(query, str) or not query.strip():
        return _result("SEARCH FAILED: empty query.")
    query = query.strip()
    try:
        count = int(count)
    except (TypeError, ValueError):
        count = MAX_RESULTS
    count = max(1, min(count, MAX_RESULTS))
    try:
        results = _search_once(query)
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        http.client.HTTPException,
        ValueError,
    ) as exc:
        return _result(f"SEARCH FAILED: {exc}")
    if not results:
        return _result(f"SEARCH FAILED: no results for {query!r}.")
    lines = []
    for url, title, snippet in results[:count]:
        _record_url(url)
        lines.append(f"- {title} | {url} | {snippet}")
    return _result("\n".join(lines))


@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_url(url: str) -> dict:
    """Fetch one public web page and return its readable text.

    Pass a URL returned by search_web. Returns the page text truncated
    to a few thousand characters, plus the retrieval timestamp,
    or an error message when it fails.
    """
    if not isinstance(url, str):
        return _result(f"FETCH FAILED: not a public web URL: {url!r}.")
    url = url.strip()
    if not _is_public_web_url(url):
        return _result(f"FETCH FAILED: not a public web URL: {url!r}.")
    try:
        html, final_url = _get(url, FETCH_TIMEOUT_SECONDS)
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        http.client.HTTPException,
        ValueError,
    ) as exc:
        return _result(f"FETCH FAILED: {url} ({exc})")
    # Hidden markup is not page text the reader saw, so only visible
    # text can be summarised and cited as read (see _VisibleTextParser:
    # comments, script/style/noscript/template/iframe bodies, and
    # hidden/display:none subtrees never reach the model).
    text = _visible_text(html)
    if not text:
        return _result(f"FETCH FAILED: no readable text at {url}.")
    if len(text) > MAX_FETCH_CHARS:
        text = text[:MAX_FETCH_CHARS] + "… [truncated]"
    # Cite the page actually read, not the pre-redirect URL.
    _record_fetched_url(final_url)
    return _result(text)

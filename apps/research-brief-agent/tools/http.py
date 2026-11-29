# -*- coding: utf-8 -*-
"""统一的 HTTP 抓取通道：优先 Scrapling（可解析 CSS），失败时退回系统 curl。

实测在这台机器上，Scrapling 底层 curl_cffi 在连续请求后会整段超时，
而系统 curl 仍然正常，因此加一条兜底通道，保证流程不因单一客户端失效而中断。
"""

import html as html_lib
import logging
import os
import re
import subprocess
import urllib.parse
from html.parser import HTMLParser

log = logging.getLogger("research-brief-agent")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

# 本进程内已被证伪的域名：Scrapling 在某站点失败一次后，同一次运行里对该站
# 直接改用 curl。实测单次失败要硬等一个完整超时（15s），一次演示里会白等 1~2 分钟。
_SCRAPLING_DEAD_HOSTS: set[str] = set()


def _host_of(url: str) -> str:
    try:
        return urllib.parse.urlparse(url).netloc.lower()
    except Exception:
        return ""


def _silence_scrapling() -> None:
    """把 Scrapling 的库内日志彻底静音。

    它在每次重试失败时都会用 ERROR 级别打一条完整堆栈描述，而这类失败我们
    本来就会回退到系统 curl 并记录一条结论日志；留着只会让运行日志里堆满
    与最终结果无关的噪声，也会误导看日志的人以为整轮失败了。
    注意：必须在 scrapling 被导入之后调用——它在导入时会重置自己的日志级别。
    """
    for name in ("scrapling", "scrapling.fetchers", "scrapling.engines", "scraping"):
        lg = logging.getLogger(name)
        lg.setLevel(logging.CRITICAL)
        lg.disabled = True
        lg.propagate = False


def _curl_get(url: str, timeout: int = 15) -> str:
    """用系统 curl 抓页面 HTML，返回正文源码。"""
    proc = subprocess.run(
        [
            "curl",
            "-sL",
            "--compressed",
            "--max-time",
            str(timeout),
            "-A",
            USER_AGENT,
            url,
        ],
        capture_output=True,
        timeout=timeout + 10,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"curl 失败(code={proc.returncode})")
    return proc.stdout.decode("utf-8", errors="replace")


class _TextExtractor(HTMLParser):
    """把 HTML 转成纯文本（跳过 script/style/noscript）。"""

    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self.SKIP:
            self._skip_depth += 1
        if tag == "title":
            self._in_title = True
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skip_depth > 0:
            self._skip_depth -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
            return
        if self._skip_depth == 0 and data.strip():
            self.parts.append(data.strip())

    def text(self) -> str:
        raw = " ".join(self.parts)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n\s*\n+", "\n", raw)
        return raw.strip()


def html_to_text(html: str) -> tuple[str, str]:
    """HTML → (标题, 纯文本)。"""
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        # 解析异常时退回正则粗暴去标签
        text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
        text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        return "", re.sub(r"\s+", " ", html_lib.unescape(text)).strip()
    return parser.title.strip(), parser.text()


def get_html_with_curl(url: str, timeout: int = 15) -> tuple[str, str]:
    """curl 通道：返回 (html, title)。"""
    html = _curl_get(url, timeout=timeout)
    title, _ = html_to_text(html)
    return html, title


def fetch_html(url: str, timeout: int = 15) -> tuple[str, str, str]:
    """抓页面 HTML：先试 Scrapling，失败退回 curl。

    返回 (html, title, via)，via 取值 "scrapling" / "curl"。
    同一进程内某域名一旦被 Scrapling 证伪，后续直接走 curl（避免重复硬等）。
    """
    host = _host_of(url)

    # 通道一：Scrapling（curl_cffi，带浏览器指纹）
    if host not in _SCRAPLING_DEAD_HOSTS:
        try:
            from scrapling.fetchers import Fetcher

            _silence_scrapling()
            response = Fetcher.get(
                url,
                timeout=timeout,
                retries=1,
                retry_delay=0.5,
                stealthy_headers=True,
                follow_redirects=True,
            )
            if response.status == 200:
                title = ""
                try:
                    nodes = response.css("title")
                    if nodes:
                        title = (nodes[0].text or "").strip()
                except Exception:
                    pass
                return str(response.html_content or ""), title, "scrapling"
            raise RuntimeError(f"HTTP {response.status}")
        except Exception as exc:
            # 只记一条结论，不刷库内的逐次重试明细
            _SCRAPLING_DEAD_HOSTS.add(host)
            log.info(
                "抓取通道切换: scrapling 在 %s 不可用(%s)，本次运行改用系统 curl",
                host or url,
                type(exc).__name__,
            )

    # 通道二：系统 curl 兜底
    html = _curl_get(url, timeout=timeout)
    title, _ = html_to_text(html)
    return html, title, "curl"

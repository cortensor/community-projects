# -*- coding: utf-8 -*-
"""fetch_source 工具：用 Scrapling 抓取一个公开网页，提取正文文本给模型阅读。

合规约束（对应任务书第 5 节）：
- 只抓公开内容，遵守 robots.txt，不绕付费墙；
- 抓取结果截断到安全长度，避免撑爆运行时的工具结果预算。

返回结构化 dict（而非纯字符串）：其中 `retrieved_at` 是抓取时间戳，
同时满足 OpenMinion 运行时 freshness 校验对"带日期证据"的要求。
"""

import datetime
import hashlib
import json
import os
import re
import urllib.parse
import urllib.robotparser
from typing import Annotated

from openminion.tools import tool
from tools.http import fetch_html, html_to_text

# 项目根目录由本文件位置推导（tools/ 的上一级），不依赖启动时的工作目录。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Scrapling 底层 curl 对含非 ASCII 字符的 CA 证书路径会报错（错误码 77），
# 所以在导入 scrapling 之前，把 certifi 的证书复制到纯 ASCII 路径并指向它。
import certifi  # certifi 自身是纯 Python，导入没问题


def _prepare_curl_ca_bundle() -> None:
    """把 CA 证书复制到 ASCII 路径，并设置环境变量让 curl_cffi 使用它。"""
    if os.environ.get("CURL_CA_BUNDLE"):
        return  # 已经设置过就不重复处理
    try:
        import shutil

        cache_dir = os.path.join(_PROJECT_ROOT, ".cache", "certs")
        os.makedirs(cache_dir, exist_ok=True)
        target = os.path.join(cache_dir, "cacert.pem")
        if not os.path.exists(target):
            shutil.copyfile(certifi.where(), target)
        os.environ["CURL_CA_BUNDLE"] = target
        os.environ["SSL_CERT_FILE"] = target
    except Exception as exc:  # 证书准备失败时不要让整个工具挂掉，只打警告
        print(f"[fetch_source] 证书准备失败，将使用默认配置: {exc}")


_prepare_curl_ca_bundle()

# 工具结果的最大字符数。控制单页正文长度有两层原因：
# 1) 避免多来源叠加撑爆模型上下文；
# 2) OpenMinion 每轮 LLM 总 token 预算默认 100k（硬编码），正文越长越容易触顶。
MAX_TEXT_CHARS = 1600


def _now_iso() -> str:
    """当前时间（ISO 8601，精确到秒），作为结构化证据时间戳。"""
    return datetime.datetime.now().isoformat(timespec="seconds")


# ---- 抓取缓存：网络抖动时可用历史成功副本，避免整轮失败 ----
# 缓存只保存"真实抓取成功过"的正文，并在返回内容中明确标注缓存时间。
CACHE_DIR = os.path.join(_PROJECT_ROOT, ".cache", "pages")


def _cache_path(url: str) -> str:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    return os.path.join(CACHE_DIR, f"{digest}.json")


def _load_cache(url: str) -> dict | None:
    path = _cache_path(url)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if data.get("url") == url and data.get("text") else None
    except Exception:
        return None


def _save_cache(url: str, title: str, text: str, retrieved_at: str) -> None:
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_cache_path(url), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "url": url,
                    "title": title,
                    "text": text,
                    "retrieved_at": retrieved_at,
                },
                f,
                ensure_ascii=False,
            )
    except Exception:
        pass  # 缓存失败不影响主流程


def _robots_allows(url: str) -> tuple[bool, str]:
    """检查目标 URL 是否被 robots.txt 允许抓取（通用爬虫 User-agent）。"""
    try:
        parsed = urllib.parse.urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(robots_url)
        parser.read()
        allowed = parser.can_fetch("*", url)
        return allowed, robots_url
    except Exception as exc:
        # robots.txt 读取失败时保守放行，但记录原因
        return True, f"robots.txt 读取失败({exc})，保守放行"


@tool(
    name="fetch_source",
    description=(
        "抓取一个公开网页并返回正文文本（已截断）。只允许抓取公开、可免费访问的页面；"
        "会先检查 robots.txt，被禁止或需要登录/付费的站点会返回明确原因。"
        "返回 ok/content/data 结构：content 是正文文本或失败原因，"
        "data 里含 url/title/retrieved_at（抓取时间）。"
    ),
    min_scope="READ_ONLY",  # 只读操作，权限策略下无需用户确认即可执行
    tags=("research", "scraping"),
)
def fetch_source(
    url: Annotated[str, "要抓取的网页完整 URL（必须是 http/https 公开页面）"],
) -> dict:
    """抓取网页正文，返回运行时标准信封（ok/content/data）。"""
    url = (url or "").strip()
    retrieved_at = _now_iso()

    def _fail(reason: str, *, status: str = "error", title: str = "") -> dict:
        return {
            "ok": False,
            "verified": False,
            "content": reason,
            "error": reason,
            "data": {
                "status": status,
                "url": url,
                "title": title,
                "retrieved_at": retrieved_at,
            },
        }

    if not url.lower().startswith(("http://", "https://")):
        return _fail("ERROR: 只支持 http/https URL。")

    # 合规检查：robots.txt
    allowed, robots_note = _robots_allows(url)
    if not allowed:
        return _fail(
            f"SKIPPED: robots.txt 禁止抓取该页面（{robots_note}），请换其他来源。",
            status="skipped",
        )

    try:
        # 双通道抓取：Scrapling 优先，失败自动退回系统 curl（见 tools/http.py）
        html, title, via = fetch_html(url, timeout=15)
        if not html or len(html) < 100:
            raise RuntimeError("返回内容为空")

        # 正文抽取：比较"文章主体"与"整页文本"，取更完整的一份。
        # 很多站点的 <article>/<main> 只有导航骨架，此时应退回整页文本。
        full_title, full_text = html_to_text(html)
        best_text = full_text
        for pattern in (
            r"<article[\s\S]*?</article>",
            r"<main[\s\S]*?</main>",
            r'<div[^>]+id="content"[\s\S]{0,200000}?</div>',
        ):
            match = re.search(pattern, html, flags=re.I)
            if not match:
                continue
            _, candidate = html_to_text(match.group(0))
            # 主体区域内容足够充实（不少于整页 40% 且超过 300 字）才优先采用
            if len(candidate) > 300 and len(candidate) >= len(full_text) * 0.4:
                best_text = candidate
                break

        title = title or full_title
        text = best_text

        # 标题锚点裁剪：整页文本通常以导航条开头，正文从标题处才真正开始。
        # 找到标题（去掉站点后缀）首次出现的位置，从其后开始取正文。
        if title:
            anchors = [title]
            stripped_title = re.sub(r"\s*[-_|–—].*$", "", title).strip()
            if stripped_title and stripped_title != title:
                anchors.append(stripped_title)
            for anchor in anchors:
                if len(anchor) >= 6 and anchor in text:
                    idx = text.index(anchor)
                    if idx > 0:
                        text = text[idx + len(anchor) :]
                    break

        # 清理多余空行
        lines = [ln.strip() for ln in text.splitlines()]
        lines = [ln for ln in lines if ln]

        # 跳过开头的短行（导航条、"分享到"、栏目名等通常都很短），
        # 从第一个真正的长句（≥40 字符）开始截取正文。
        start = 0
        for i, ln in enumerate(lines):
            if len(ln) >= 40:
                start = i
                break
        text = "\n".join(lines[start:])

        if len(text) < 150:
            return _fail(
                f"WARN: 只取到约{len(text)}字符（多为导航/脚本内容），正文太少，"
                "请换其他来源。",
                status="empty",
                title=title,
            )

        # 抓取成功：把完整正文写入缓存（网络抖动时后续可用）
        _save_cache(url, title, text, retrieved_at)

        truncated = len(text) > MAX_TEXT_CHARS
        if truncated:
            text = text[:MAX_TEXT_CHARS]

        header = f"URL: {url}\nTITLE: {title}\n抓取时间: {retrieved_at}\n---\n"
        return {
            "ok": True,
            "verified": True,
            "content": header + text + ("\n...(内容已截断)" if truncated else ""),
            "data": {
                "status": "ok",
                "url": url,
                "title": title,
                "retrieved_at": retrieved_at,
                "chars": len(text),
                "truncated": truncated,
                "cached": False,
            },
        }
    except Exception as exc:
        # 网络失败时回退到历史缓存副本（明确标注，不是编造内容）
        cached = _load_cache(url)
        if cached:
            text = cached["text"][:MAX_TEXT_CHARS]
            header = (
                f"URL: {url}\nTITLE: {cached.get('title', '')}\n"
                f"抓取时间: {cached.get('retrieved_at', '')}（缓存副本）\n"
                f"注意: 本次实时抓取失败({type(exc).__name__})，以下为历史成功抓取的缓存正文。\n---\n"
            )
            return {
                "ok": True,
                "verified": True,
                "content": header + text,
                "data": {
                    "status": "ok_cached",
                    "url": url,
                    "title": cached.get("title", ""),
                    "retrieved_at": cached.get("retrieved_at", retrieved_at),
                    "chars": len(text),
                    "truncated": len(cached["text"]) > MAX_TEXT_CHARS,
                    "cached": True,
                },
            }
        return _fail(
            f"ERROR: 抓取失败({type(exc).__name__})，且无缓存副本，请换其他来源。"
        )

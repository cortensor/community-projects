# -*- coding: utf-8 -*-
"""save_brief 工具：把整理好的研究简报保存为 Markdown 文件。"""

import datetime
import os
import re
from typing import Annotated

from openminion.tools import tool

# 项目根目录由本文件位置推导（tools/ 的上一级），不依赖启动时的工作目录，
# 这样从任意目录执行 `python <项目>/agent.py "主题"` 简报都会落到项目内。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 简报统一保存到项目根目录的 briefs/ 下
BRIEFS_DIR = os.path.join(_PROJECT_ROOT, "briefs")


def _safe_topic_slug(topic: str) -> str:
    """把主题转成安全的文件名片段：保留中英文与数字，其余替换为连字符。"""
    topic = (topic or "").strip().lower()
    # 去掉文件系统不允许的字符
    slug = re.sub(r"[^\w\u4e00-\u9fff]+", "-", topic, flags=re.UNICODE)
    slug = slug.strip("-")
    return slug[:40] or "untitled"


@tool(
    name="save_brief",
    description=(
        "把最终整理好的 Markdown 简报保存到 briefs/ 目录，文件名为 日期-主题.md。"
        "简报必须包含：TL;DR、背景、关键要点(带来源)、争议点、结论、来源清单 六个部分。"
        "返回 ok/content/data 结构：content 是给模型看的说明文字。"
    ),
    idempotent=True,  # 覆盖同名文件属于可重复操作
    tags=("research", "output"),
)
def save_brief(
    topic: Annotated[str, "研究主题（用于生成文件名）"],
    markdown: Annotated[str, "完整的 Markdown 简报内容（UTF-8 文本）"],
) -> dict:
    """保存简报文件，返回运行时标准信封（ok/content/data）。"""
    topic = (topic or "").strip()
    markdown = (markdown or "").strip()
    saved_at = datetime.datetime.now().isoformat(timespec="seconds")

    def _fail(reason: str) -> dict:
        # 显式给出 ok/error/content，避免运行时把原因吞成 "Tool execution failed"
        return {
            "ok": False,
            "verified": False,
            "content": reason,
            "error": reason,
            "data": {"saved_at": saved_at},
        }

    if not topic:
        return _fail("ERROR: topic 不能为空。")
    if len(markdown) < 200:
        return _fail(
            f"ERROR: 简报内容太短（{len(markdown)} 字符，至少需要 200），请补全六个部分后重试。"
        )

    # 必填结构检查：六个部分必须各自以标题行的形式出现，且该节要有实质内容。
    # 用标题锚定而非全文子串匹配，避免把六个词挤在一段正文里也能通过的假阳性。
    required_sections = ["TL;DR", "背景", "关键要点", "争议点", "结论", "来源"]
    missing = [
        s
        for s in required_sections
        if not re.search(rf"^#{{1,3}}\s*{re.escape(s)}", markdown, re.MULTILINE)
    ]
    if missing:
        return _fail(
            f"ERROR: 简报缺少必需部分（需以标题行出现，如 `## {missing[0]}`）: "
            f"{'、'.join(missing)}。请补全后重试。"
        )

    # 每一节至少 10 个字符的正文，防止「标题齐全但内容空壳」
    for section in required_sections:
        m = re.search(
            rf"^#{{1,3}}\s*{re.escape(section)}[^\n]*\n+(.*?)(?=\n#{{1,3}}\s|\Z)",
            markdown,
            re.MULTILINE | re.DOTALL,
        )
        if m and len(m.group(1).strip()) < 10:
            return _fail(f"ERROR: 「{section}」一节内容为空或过短，请补全后重试。")

    os.makedirs(BRIEFS_DIR, exist_ok=True)
    date_str = datetime.date.today().isoformat()
    filename = f"{date_str}-{_safe_topic_slug(topic)}.md"
    path = os.path.join(BRIEFS_DIR, filename)

    with open(path, "w", encoding="utf-8") as f:
        f.write(markdown + "\n")

    return {
        "ok": True,
        "verified": True,
        "content": f"SAVED: 简报已保存到 {path}（{len(markdown)} 字符，{saved_at}）",
        "data": {
            "status": "saved",
            "path": path,
            "chars": len(markdown),
            "saved_at": saved_at,
        },
    }

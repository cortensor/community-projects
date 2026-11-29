# -*- coding: utf-8 -*-
"""工具单元测试：不依赖真实模型，直接验证工具函数行为。

运行：python -m tests.test_tools
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.fetch_source import fetch_source, _robots_allows, MAX_TEXT_CHARS  # noqa: F401
from tools.save_brief import save_brief, _safe_topic_slug


class SkipTest(Exception):
    """网络类测试在环境不可达时跳过，而不是误报失败。"""


def test_fetch_source_rejects_non_http() -> None:
    """非 http/https 的 URL 应被直接拒绝。"""
    out = fetch_source("ftp://example.com/file")
    assert out["ok"] is False, out
    assert "http/https" in out["content"], out


def test_fetch_source_example_com() -> None:
    """抓取公开示例站点，验证返回信封与日期证据字段。"""
    out = fetch_source("https://example.com")
    if not out.get("ok"):
        reason = str(out.get("content", "")).lower()
        if "timeout" in reason or "connection" in reason or "timed out" in reason:
            raise SkipTest(f"网络不可达，跳过。({out.get('content')})")
    assert out["ok"] is True, out
    assert "Example Domain" in out["content"], out
    assert out["data"]["retrieved_at"], out  # 满足运行时 freshness 校验的日期证据


def test_save_brief_rejects_short_content() -> None:
    """内容过短应被拒绝保存，且原因要能传到模型。"""
    out = save_brief(topic="测试", markdown="太短了")
    assert out["ok"] is False, out
    assert "太短" in out["content"], out


def test_save_brief_rejects_missing_sections() -> None:
    """缺少必需章节应被拒绝并指出缺什么。"""
    out = save_brief(topic="测试", markdown="# 测试\n\n" + "字" * 300)
    assert out["ok"] is False and "缺少必需部分" in out["content"], out


def test_save_brief_rejects_keywords_in_one_line() -> None:
    """六个关键词挤在一行正文里、没有各自标题行时，应被拒绝（防绕过）。"""
    body = "# 垃圾\n\n## TL;DR 背景 关键要点 争议点 结论 来源\n" + "字" * 300
    out = save_brief(topic="测试-挤一行", markdown=body)
    assert out["ok"] is False, out
    assert "缺少必需部分" in out["content"], out


def test_save_brief_rejects_empty_section() -> None:
    """章节标题齐全但某节正文为空时，应被拒绝。"""
    body = (
        "# 空节\n\n## TL;DR\n\n## 背景\n\n## 关键要点\n\n"
        "## 争议点\n\n## 结论\n\n## 来源清单\n" + "字" * 300
    )
    out = save_brief(topic="测试-空节", markdown=body)
    assert out["ok"] is False, out
    assert "过短" in out["content"] or "为空" in out["content"], out


def test_briefs_dir_is_project_relative() -> None:
    """briefs 目录必须跟着工具文件走，不能跟着启动时的工作目录走。"""
    import sys as _sys

    import tools.save_brief  # noqa: F401  —— 先确保子模块已被加载

    save_brief_mod = _sys.modules["tools.save_brief"]
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    expected = os.path.join(project_root, "briefs")
    assert os.path.abspath(save_brief_mod.BRIEFS_DIR) == os.path.abspath(expected), (
        save_brief_mod.BRIEFS_DIR
    )


def test_save_brief_success() -> None:
    """内容完整时应成功保存并返回路径。"""
    body = (
        "# 测试主题\n\n## TL;DR\n本简报用于验证保存流程，结论是校验逻辑可以正常工作。\n\n## 背景\n背景内容，用于撑起足够长度，"
        "让校验逻辑可以通过，这里再多写一句描述背景的信息，凑足两百个字符以上。"
        "顺便验证中文标点和换行处理是否正常，确保保存流程稳定可靠。\n\n"
        "## 关键要点\n- 要点1 (来源1)\n- 要点2 (来源2)\n\n## 争议点\n暂无明显争议，各方说法基本一致。\n\n"
        "## 结论\n所有必需部分齐全，保存成功。\n\n## 来源清单\n1. [示例](https://example.com)\n"
    )
    out = save_brief(topic="测试主题 unit-test", markdown=body)
    assert out["ok"] is True, out
    saved_path = out["data"]["path"]
    assert os.path.exists(saved_path), saved_path
    # 测试产物清理（仅删除本次测试生成的文件）
    os.remove(saved_path)


def test_topic_slug() -> None:
    """文件名片段应去掉非法字符并限长。"""
    slug = _safe_topic_slug("Hello World / 量子计算?! 2026")
    assert "/" not in slug and "?" not in slug and "!" not in slug
    assert "量子计算" in slug


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    skipped = 0
    for t in tests:
        try:
            t()
            print(f"[PASS] {t.__name__}")
        except SkipTest as exc:
            skipped += 1
            print(f"[SKIP] {t.__name__}: {exc}")
        except AssertionError as exc:
            failed += 1
            print(f"[FAIL] {t.__name__}: {exc}")
    total = len(tests)
    passed = total - failed - skipped
    print(f"\n{passed}/{total} passed" + (f"，{skipped} skipped" if skipped else ""))
    sys.exit(1 if failed else 0)

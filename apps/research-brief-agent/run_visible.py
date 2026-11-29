# -*- coding: utf-8 -*-
"""run_visible.py —— 在「最大化且置顶的控制台窗口」里运行 demo，方便录屏。

和 demo.py 的分工：
  - demo.py        真正的一键演示本体，任意终端里 `python demo.py` 就能跑；
  - run_visible.py 录屏辅助。把当前控制台最大化并强制置顶（每 2 秒重申一次），
                   避免录制过程中被鼠标点开的其他窗口盖住；跑完后保留窗口一段时间，
                   方便截屏或手动关闭。

用法：
    python run_visible.py                    # 包装 demo.py，默认主题
    python run_visible.py "可控核聚变"          # 参数原样透传给 demo.py
    DEMO_TARGET=shots.py python run_visible.py  # 包装别的脚本（可选）
    DEMO_KEEP_OPEN=60 python run_visible.py     # 跑完后保持窗口 60 秒（默认 600）

跨平台说明：置顶与最大化只在 Windows 上生效，其他系统仅原样运行目标脚本。
"""

from __future__ import annotations

import os
import runpy
import sys
import tempfile
import threading
import time
import pathlib

ROOT = os.path.dirname(os.path.abspath(__file__))
TARGET = os.environ.get("DEMO_TARGET", os.path.join(ROOT, "demo.py"))
TITLE = os.environ.get("DEMO_TITLE", "研究简报 Agent — 一键演示（录制中，请勿关闭）")
KEEP_OPEN = int(os.environ.get("DEMO_KEEP_OPEN", "600"))

# 标记文件与单实例锁都放在系统临时目录，不污染项目目录
FLAG = pathlib.Path(tempfile.gettempdir(), "research-brief-agent-demo_done.flag")
SESSION = pathlib.Path(tempfile.gettempdir(), "research-brief-agent-demo_session.txt")
MY_ID = f"{os.getpid()}-{int(time.time())}"

os.chdir(ROOT)
sys.path.insert(0, ROOT)

_stop = threading.Event()


def _keep_on_top() -> None:
    """Windows：最大化控制台窗口并持续置顶；同时保证同一时刻只有一个演示窗口。"""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        kernel32.GetConsoleWindow.restype = wintypes.HWND
        HWND_TOPMOST = wintypes.HWND(-1)
        SWP_NOSIZE, SWP_NOMOVE, SW_MAXIMIZE = 0x0001, 0x0002, 3
    except Exception:
        return  # 非 Windows 或没有控制台，跳过置顶

    try:
        kernel32.SetConsoleTitleW(TITLE)
    except Exception:
        pass

    hwnd = kernel32.GetConsoleWindow()
    if not hwnd:
        return

    while not _stop.is_set():
        try:
            if SESSION.read_text(encoding="utf-8").strip() != MY_ID:
                os._exit(0)  # 有更新的演示实例接管了，本窗口立即让位
        except Exception:
            pass
        try:
            user32.ShowWindow(hwnd, SW_MAXIMIZE)
            user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE)
        except Exception:
            pass
        time.sleep(2)


def main() -> None:
    SESSION.write_text(MY_ID, encoding="utf-8")
    threading.Thread(target=_keep_on_top, daemon=True).start()

    try:
        FLAG.unlink()
    except FileNotFoundError:
        pass

    # 把命令行参数透传给目标脚本（demo.py 的第一个参数是主题）
    sys.argv = [TARGET] + sys.argv[1:]
    try:
        runpy.run_path(TARGET, run_name="__main__")
    except SystemExit:
        pass
    finally:
        try:
            FLAG.write_text("ok", encoding="utf-8")
        except Exception:
            pass
        print()
        print("=" * 72)
        print(f"  演示结束 —— 窗口保持 {KEEP_OPEN} 秒，可截屏或按 Ctrl+C 关闭")
        print("=" * 72)
        sys.stdout.flush()
        deadline = time.time() + KEEP_OPEN
        while time.time() < deadline and not _stop.is_set():
            time.sleep(0.5)
        _stop.set()


if __name__ == "__main__":
    main()

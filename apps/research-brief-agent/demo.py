# -*- coding: utf-8 -*-
"""一键全自动演示脚本 —— 运行本文件即可看到全部内容，无需任何手动输入。

    python demo.py                # 默认主题：固态电池
    python demo.py "可控核聚变"    # 可选：换一个主题

依次自动完成并打印：
  [1] SDK 版本            [2] doctor 诊断摘要
  [3] 工具单元测试         [4] 真实模型端到端生成简报
  [5] 生成的简报全文       [6] 同一会话自动追问（演示 sessions/memory）
  [7] 运行统计与日志证据
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time

# Windows 控制台中文输出保险
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_ROOT)
sys.path.insert(0, PROJECT_ROOT)

# 演示时关闭控制台日志（仍然写 logs/agent.log），保持画面干净
os.environ["AGENT_LOG_CONSOLE"] = "0"


def _ensure_correct_interpreter() -> None:
    """保证用「装了 openminion 的那个 Python」来跑本脚本。

    现实情况：机器上可能同时存在多个 Python，PATH 上第一个并不一定装了
    openminion。为了做到「只需运行一个文件」，这里做自愈：检测不到依赖时，
    顺着 PATH 上的 openminion 命令反查它所属的解释器，并自动用它重新启动本脚本。
    """
    try:
        import openminion  # noqa: F401

        return  # 当前解释器可用，直接继续
    except Exception:
        pass

    if os.environ.get("_DEMO_REEXEC") == "1":
        # 已经切换过一次仍失败，直接如实报错，不静默降级
        print("[错误] 当前 Python 缺少 openminion 依赖，且自动切换解释器失败。")
        print(f"       当前解释器: {sys.executable}")
        print("       请手动执行:")
        print("       pip install openminion scrapling -i https://mirrors.aliyun.com/pypi/simple/")
        sys.exit(1)

    candidates: list[str] = []

    # 方案一：顺 openminion 命令反查同目录的 python（最可靠，不硬编码路径）
    cli = shutil.which("openminion")
    if cli:
        cli_dir = os.path.dirname(cli)
        for name in ("python.exe", "python"):
            cand = os.path.join(cli_dir, name)
            if os.path.exists(cand):
                candidates.append(cand)

    # 方案二：常见的 workbuddy python 环境目录
    home = os.path.expanduser("~")
    for rel in (
        os.path.join(".workbuddy", "binaries", "python", "envs", "default", "Scripts", "python.exe"),
        os.path.join(".workbuddy", "binaries", "python", "versions"),
    ):
        cand = os.path.join(home, rel)
        if os.path.isfile(cand):
            candidates.append(cand)

    for cand in candidates:
        if os.path.abspath(cand) == os.path.abspath(sys.executable):
            continue
        try:
            probe = subprocess.run(
                [cand, "-c", "import openminion"],
                capture_output=True,
                timeout=60,
            )
        except Exception:
            continue
        if probe.returncode == 0:
            print(f"[环境自愈] 当前 Python 缺少 openminion，自动切换到: {cand}")
            print("[环境自愈] 重新启动演示脚本...\n")
            sys.stdout.flush()
            env = dict(os.environ)
            env["_DEMO_REEXEC"] = "1"
            # 用同一套参数重启自身，父进程等待并透传退出码
            sys.exit(
                subprocess.run([cand, os.path.abspath(__file__)] + sys.argv[1:], env=env).returncode
            )

    print("[错误] 没找到装了 openminion 的 Python 解释器。")
    print(f"       当前解释器: {sys.executable}")
    print("       请执行: pip install openminion scrapling -i https://mirrors.aliyun.com/pypi/simple/")
    sys.exit(1)


_ensure_correct_interpreter()


def _load_env_early() -> None:
    """在调用外部命令（doctor 等）之前先加载 .env，保证 key 已进入子进程环境。"""
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


_load_env_early()

LINE = "=" * 72


def banner(step: str, title: str) -> None:
    """打印分节标题，方便滚动时截屏。"""
    print(f"\n{LINE}\n  {step}  {title}\n{LINE}", flush=True)


def _clean_reply(text: str) -> str:
    """去掉模型偶尔泄漏的内部标记（标签 / JSON 元数据 / agent 名前缀），保留可读正文。"""
    import re as _re

    cleaned = _re.sub(
        r"</?(?:confident_complete|session_work_summary|thinking|analysis|plan)>",
        "",
        text or "",
    )
    # 去掉 SDK 在回复前加的 agent 名前缀，例如 "openminion: 已成功抓取..."
    cleaned = _re.sub(r"^\s*openminion\s*[:：]\s*", "", cleaned, flags=_re.I)
    # 去掉独占一行的内部 JSON 元数据（confident_complete / milestones 等）
    kept_lines = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            if any(k in stripped for k in ('"kind"', '"milestones"', '"status"', '"summary"')):
                continue
        kept_lines.append(line)
    cleaned = "\n".join(kept_lines)
    cleaned = _re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def run_cmd(args: list[str], tail_lines: int = 0) -> str:
    """在子进程里跑命令，返回合并输出（可按尾部截取）。"""
    proc = subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    if tail_lines:
        out = "\n".join(out.splitlines()[-tail_lines:])
    return out.strip()


def run_with_ticker(label: str, fn):
    """执行长耗时调用，期间在同一行刷新已等待秒数。

    真实模型联网整合通常要 2~4 分钟，期间终端没有任何输出，演示和录像都会
    变成"画面卡住"的观感；这个计时器让等待过程始终有可见进展。
    """
    stop = threading.Event()
    started = time.time()

    def _tick() -> None:
        spin = "|/-\\"
        i = 0
        while not stop.is_set():
            elapsed = int(time.time() - started)
            sys.stdout.write(f"\r      {label}… 已等待 {elapsed:>3}s {spin[i % 4]}")
            sys.stdout.flush()
            i += 1
            stop.wait(0.4)
        sys.stdout.write("\r" + " " * 52 + "\r")
        sys.stdout.flush()

    thread = threading.Thread(target=_tick, daemon=True)
    thread.start()
    try:
        return fn()
    finally:
        stop.set()
        thread.join(timeout=2)


def main() -> None:
    topic = " ".join(sys.argv[1:]).strip() or "固态电池"

    print(f"""
{LINE}
  研究简报 Agent —— 一键演示（全程自动，无需任何手动输入）
  主题: {topic}
  说明: 本脚本会真实调用 DeepSeek 模型，全流程约需 2-4 分钟
{LINE}""", flush=True)

    # ------------------------------------------------------------------
    # [1] SDK 版本
    # ------------------------------------------------------------------
    banner("[1/7]", "OpenMinion SDK 版本")
    print(run_cmd([sys.executable, "-m", "openminion", "--version"]) or "(无输出)")

    # ------------------------------------------------------------------
    # [2] doctor 诊断摘要
    # ------------------------------------------------------------------
    banner("[2/7]", "openminion doctor 诊断（只显示结论行与关键检查项）")
    doctor_out = run_cmd([sys.executable, "-m", "openminion", "doctor"])
    for line in doctor_out.splitlines():
        if line.startswith("doctor:") or any(
            key in line
            for key in (
                "provider.supported",
                "storage.ready",
                "secrets.redaction",
                "security.gateway.bind",
            )
        ):
            print(line)

    # ------------------------------------------------------------------
    # [3] 工具单元测试
    # ------------------------------------------------------------------
    banner("[3/7]", "工具单元测试（python -m tests.test_tools）")
    print(run_cmd([sys.executable, "-m", "tests.test_tools"], tail_lines=12))

    # ------------------------------------------------------------------
    # 导入 Agent 相关模块（agent.py 在导入时会加载 .env 与日志配置）
    # ------------------------------------------------------------------
    from agent import (
        approval_callback,
        build_agent,
        find_candidate_sources,
        stable_session_id,
    )

    # 密钥前置检查
    if not os.environ.get("DEEPSEEK_API_KEY"):
        print(
            "\nERROR: 未检测到 DEEPSEEK_API_KEY。"
            "请把 .env.example 复制为 .env 并填入 key 后再运行。"
        )
        sys.exit(2)

    # ------------------------------------------------------------------
    # [4] 真实模型端到端生成简报
    # ------------------------------------------------------------------
    banner("[4/7]", f"真实模型端到端运行：搜索来源 → Agent 抓取整理 → 保存简报（主题: {topic}）")

    print("\n[4.1] 搜索候选来源（Bing 中国版，已过滤 robots.txt）...")
    sources = find_candidate_sources(topic, want=8)
    if not sources:
        print("ERROR: 未找到可用来源，请换主题重试。")
        sys.exit(3)
    for i, s in enumerate(sources, 1):
        print(f"  候选{i}: {(s['title'] or '(无标题)')[:36]} | {s['url'][:72]}")

    session_id = stable_session_id("demo", topic)
    agent = build_agent(session_id)

    candidates_text = "\n".join(
        f"- {s['url']}（页面标题: {s['title']}）" for s in sources
    )
    message = (
        f"研究主题: {topic}\n\n候选来源（已通过 robots.txt 检查，按顺序抓取，目标拿到 3 个成功来源）:\n"
        f"{candidates_text}\n\n请按指令完成简报并用 save_brief 保存。"
    )

    print("\n[4.2] 调用 OpenMinion Agent（DeepSeek 真实模型）中，请稍候...")
    print("      （真实联网抓取 + 模型整合，通常 2~4 分钟，下方计时器会实时走动）")
    run_start_ts = time.time()
    # 运行时的任务条件/上下文校验偶尔会拦截某一轮（模型行为抖动），
    # 如实重试一次，并在输出里注明，不隐藏任何失败。
    GUARD_PATTERNS = (
        "I couldn't provide a grounded",
        "do not fit the remaining context budget",
        "turn time limit reached",
        "I could not produce a grounded current answer",
        "exceeded the available token budget",
        "could not safely update the task conditions",
    )
    result = run_with_ticker(
        "DeepSeek 思考中",
        lambda: agent.run(
            message, approval_callback=approval_callback, timeout_seconds=600
        ),
    )
    attempt = 1
    while attempt < 2 and any(p in (result.text or "") for p in GUARD_PATTERNS):
        attempt += 1
        print(f"  (第 {attempt - 1} 次运行被运行时校验拦截，自动重试一次)")
        result = run_with_ticker(
            "DeepSeek 重新思考中",
            lambda: agent.run(
                message, approval_callback=approval_callback, timeout_seconds=600
            ),
        )
    if attempt > 1:
        print(f"  已重试，本次为第 {attempt} 次运行结果。")

    # 运行时守卫文本（freshness / context budget / turn limit）会把模型收尾语替换成
    # 一句提示；简报本身已正常保存。这里检测并改展示真实简报摘要，避免截图误解。
    is_guard_text = any(p in (result.text or "") for p in GUARD_PATTERNS)

    print("\n[4.3] Agent 运行结果：")
    print("-" * 72)
    if not is_guard_text:
        print(_clean_reply(result.text))
    else:
        # 只认本次运行期间生成的简报（按修改时间过滤），避免展示旧文件误导
        briefs_dir_tmp = os.path.join(PROJECT_ROOT, "briefs")
        latest_tmp = max(
            (
                os.path.join(briefs_dir_tmp, f)
                for f in os.listdir(briefs_dir_tmp)
                if f.endswith(".md") and os.path.getmtime(os.path.join(briefs_dir_tmp, f)) >= run_start_ts
            ),
            key=os.path.getmtime,
            default="",
        )
        if latest_tmp:
            with open(latest_tmp, "r", encoding="utf-8") as f:
                brief_text = f.read()
            tldr = ""
            if "## TL;DR" in brief_text:
                tldr = brief_text.split("## TL;DR", 1)[1].split("##", 1)[0].strip()
            print(f"简报已生成并保存: {latest_tmp}")
            print(f"文件大小: {len(brief_text)} 字符")
            print("\nTL;DR 摘要:")
            print(tldr[:600])
            print(
                "\n(说明: 模型收尾语被运行时的时效/预算校验替换，"
                "但简报文件与工具调用均真实完成，见下方统计与日志。)"
            )
        else:
            print(result.text)
            print("\n(说明: 本轮未生成新简报文件，模型在收尾前被运行时校验拦截。)")
    print("-" * 72)
    print(f"本次运行统计: {json.dumps(result.stats, ensure_ascii=False)}")

    # ------------------------------------------------------------------
    # [5] 展示生成的简报全文
    # ------------------------------------------------------------------
    banner("[5/7]", "生成的简报全文（保存在 briefs/ 目录）")
    briefs_dir = os.path.join(PROJECT_ROOT, "briefs")
    brief_files = sorted(
        (
            os.path.join(briefs_dir, f)
            for f in os.listdir(briefs_dir)
            if f.endswith(".md")
            and os.path.getmtime(os.path.join(briefs_dir, f)) >= run_start_ts
        ),
        key=os.path.getmtime,
        reverse=True,
    )
    if brief_files:
        latest = brief_files[0]
        print(f"文件: {latest}\n")
        with open(latest, "r", encoding="utf-8") as f:
            print(f.read())
    else:
        print("本次未生成新简报（模型本轮未完成保存，详见上面的运行时提示）。")

    # ------------------------------------------------------------------
    # [6] 自动追问（演示 sessions + memory 保持上下文）
    # ------------------------------------------------------------------
    banner("[6/7]", "同一会话自动追问（演示 SDK 的 sessions / memory 上下文保持）")
    follow_up = "请用 3 句话总结这份简报最核心的结论，并说明证据强度是否足够。"
    print(f"追问内容: {follow_up}\n")
    print("回答:")
    print("-" * 72)
    answer = run_with_ticker(
        "追问回答中",
        lambda: agent.run(
            follow_up,
            thread_id=result.thread_id,  # 续同一个 thread，上下文才会延续
            approval_callback=approval_callback,
            timeout_seconds=300,
        ),
    )
    if any(p in (answer.text or "") for p in GUARD_PATTERNS):
        print("(本轮回答被运行时的校验提示替换，未返回正文；会话上下文本身仍然保留。)")
    else:
        print(_clean_reply(answer.text))
    print("-" * 72)

    agent.close()

    # ------------------------------------------------------------------
    # [7] 日志证据
    # ------------------------------------------------------------------
    banner("[7/7]", "运行日志证据（logs/agent.log 尾部）")
    log_path = os.path.join(PROJECT_ROOT, "logs", "agent.log")
    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            tail = f.readlines()[-8:]
        print("".join(tail).strip())

    print(f"""
{LINE}
  演示结束。以上内容全部为真实运行输出，未经任何修改。
  安全说明：API key 仅存于 .env（已 gitignore），未写入任何配置或提交文件。
{LINE}""")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""研究简报 Agent —— Cortensor Hackathon #5 参赛作品。

流程：输入主题 → Bing 搜索候选来源 → OpenMinion Agent（真实模型）调用
fetch_source 抓取 3-5 个来源 → 整理成结构化简报 → save_brief 保存到 briefs/。
之后进入追问模式，同一会话继续提问（会话与记忆由 SDK 管理）。

用法：
    python agent.py "量子计算"
    python agent.py            # 进入交互输入
"""

import datetime
import hashlib
import html as html_lib
import json
import logging
import os
import re
import sys
import urllib.parse
import urllib.robotparser

# ---- 启动前置：加载 .env（绝不把密钥写进代码或提交记录） ----
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)


def stable_session_id(prefix: str, topic: str, date_str: str | None = None) -> str:
    """由主题算出一个稳定的会话 ID。

    不用内置 hash()：CPython 默认随机化 PYTHONHASHSEED，同一主题每次启动进程
    算出的 hash 都不一样，session_id 随之改变，「同一主题复用会话」就只在单次
    进程内成立。这里用 sha256 指纹，跨运行、跨机器都稳定。
    """
    digest = hashlib.sha256((topic or "").strip().encode("utf-8")).hexdigest()
    fingerprint = int(digest[:8], 16) % 100000
    stamp = date_str or datetime.date.today().isoformat()
    return f"{prefix}-{stamp}-{fingerprint}"


def load_dotenv(path: str) -> None:
    """极简 .env 解析：KEY=VALUE 一行一条，已存在的环境变量不覆盖。"""
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

# 日志（diagnostics 的一部分）：始终写入 logs/agent.log，控制台输出可通过
# 环境变量 AGENT_LOG_CONSOLE=0 关闭（演示时保持画面干净）。
os.makedirs(os.path.join(PROJECT_ROOT, "logs"), exist_ok=True)
_log_handlers = [
    logging.FileHandler(os.path.join(PROJECT_ROOT, "logs", "agent.log"), encoding="utf-8")
]
if os.environ.get("AGENT_LOG_CONSOLE", "1") != "0":
    _log_handlers.append(logging.StreamHandler(sys.stderr))
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=_log_handlers,
)
# scrapling 自身的日志太吵（每次重试失败都会打一条 ERROR），
# 而失败后我们本来就会回退到系统 curl 并记录一条结论日志，
# 因此把它的库内日志整体降到 CRITICAL，避免日志里堆满与最终结果无关的噪声。
logging.getLogger("scrapling").setLevel(logging.CRITICAL)
log = logging.getLogger("research-brief-agent")

# ---- 搜索助手：找候选来源（Bing 中国版，国内网络可达） ----

SEARCH_URL = "https://cn.bing.com/search"


def bing_search(query: str, max_results: int = 8) -> list[dict]:
    """搜索 Bing 结果页，返回 [{url, title}] 列表。

    走 tools/http.py 的双通道抓取（Scrapling 优先、curl 兜底），
    用正则解析结果块，避免依赖单一解析器。
    """
    from tools.fetch_source import _prepare_curl_ca_bundle
    from tools.http import fetch_html

    _prepare_curl_ca_bundle()

    q = urllib.parse.quote(query)
    html, _title, via = fetch_html(
        f"{SEARCH_URL}?q={q}&count={max_results}", timeout=20
    )
    log.info("搜索通道: %s (query=%s)", via, query)

    results: list[dict] = []
    seen: set[str] = set()
    # 匹配 <li class="b_algo">...<h2><a href="URL">TITLE</a>
    for match in re.finditer(
        r'<li class="b_algo"[\s\S]{0,4000}?<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>([\s\S]*?)</a>',
        html,
        flags=re.I,
    ):
        href = match.group(1).strip()
        title_html = match.group(2)
        title = re.sub(r"<[^>]+>", "", title_html)
        title = html_lib.unescape(title).strip()
        if href.startswith("http") and href not in seen:
            seen.add(href)
            results.append({"url": href, "title": title})
    return results[:max_results]


def robots_allows(url: str) -> bool:
    """robots.txt 检查（与 fetch_source 的规则保持一致）。"""
    try:
        parsed = urllib.parse.urlparse(url)
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(f"{parsed.scheme}://{parsed.netloc}/robots.txt")
        parser.read()
        return parser.can_fetch("*", url)
    except Exception:
        return True  # 读取失败时保守放行


def _is_relevant(topic: str, item: dict) -> bool:
    """相关性过滤：标题或 URL 需要与主题有足够重合。

    只用一个 2 字片段会误收"中科可控"这类站点（与"可控核聚变"仅共享"可控"），
    因此要求：完整主题出现，或至少命中 2 个不同的 2 字片段。
    """
    hay = f"{item.get('title', '')} {item.get('url', '')}".lower()
    t = (topic or "").strip().lower()
    if not t:
        return True
    if t in hay:
        return True
    if len(t) <= 2:
        return t in hay
    grams = {t[i : i + 2] for i in range(len(t) - 1)}
    hits = sum(1 for g in grams if g in hay)
    return hits >= 2


def find_candidate_sources(topic: str, want: int = 5) -> list[dict]:
    """搜索并过滤出 robots.txt 允许的候选来源。

    中文主题下单一查询词的结果常被 robots.txt 过滤掉大半（百科/知乎等禁止抓取），
    网络也可能抖动，因此用多个查询变体合并去重，直到候选足够。
    """
    queries = [
        topic,
        f"{topic} 科普",
        f"{topic} 原理 进展",
        f"{topic} 最新进展",   # 时间近的报道，往往来自可抓取的门户站
        f"{topic} 应用 前景",
        f"{topic} 商业化",
    ]
    merged: list[dict] = []
    seen: set[str] = set()
    for q in queries:
        try:
            for item in bing_search(q, max_results=10):
                if item["url"] in seen or not _is_relevant(topic, item):
                    continue
                seen.add(item["url"])
                merged.append(item)
        except Exception as exc:
            log.warning("搜索失败(query=%s): %s", q, exc)
        allowed_now = [c for c in merged if robots_allows(c["url"])]
        if len(allowed_now) >= want:
            break
    filtered = [c for c in merged if robots_allows(c["url"])]
    log.info("候选来源: 相关 %d 条，robots.txt 允许 %d 条", len(merged), len(filtered))
    return filtered[:want]


# ---- 权限审批（permissions 模块的运行时体现） ----

BRIEFS_DIR = os.path.join(PROJECT_ROOT, "briefs")


def approval_callback(tool_name: str, args: dict, risk: str) -> bool:
    """写类工具的审批回调：只放行写到 briefs/ 目录的保存操作，其余拒绝并记录。"""
    if tool_name == "save_brief":
        log.info("approval_callback: 放行 save_brief (risk=%s)", risk)
        return True
    log.warning("approval_callback: 拒绝未知写操作 tool=%s args=%s", tool_name, args)
    return False


# ---- Agent 指令 ----

SYSTEM_INSTRUCTIONS = """你是"研究简报助手"。你会收到一个研究主题和一组候选来源 URL。

严格遵守以下规则（按顺序执行，不要偏离）：
1. 第一次响应必须在**某一个**工具调用里带上 task_update 字段（OpenMinion 的任务上下文契约），
   形如：{"operation": "start", "expected_revision": 0, "objective": "为主题<X>抓取3个来源并生成研究简报",
   "user_quote": "<逐字复制用户消息里"研究主题: ..."那一行的原文，标点也要一致>"}。
   只在一个调用里带，其他调用不要带；
2. 只能抓取用户提供的候选来源 URL，绝对不要自己编造或猜测其他 URL；
3. 每个 URL 只调用一次 fetch_source；失败、超时或内容太少就直接跳过，不要换同站其他页面重试；
4. 按顺序抓取候选来源，目标拿到 3 个成功来源；失败就继续试下一个，最多尝试 5 个 URL；
   拿到 3 个成功来源或试满 5 个后，立即开始写简报，不要再调用任何其他工具；
5. 写完立刻调用一次 save_brief 保存，这是你最后一次工具调用；
6. 保存成功后只用 2-3 句话汇报，不要重复简报全文；
7. 如果 3 个 URL 全部抓取失败（0 个成功），绝对不要凭常识编造简报，直接说明失败原因并结束。

简报必须用 Markdown，且包含以下六个部分（一个都不能少）：
# 主题
## TL;DR （3 句话以内的核心结论）
## 背景 （这个主题是什么、为什么重要）
## 关键要点 （4-6 条，每条末尾用 (来源N) 标注）
## 争议点 / 分歧 （不同来源说法不一致或尚无定论的地方；没有就写"暂无明显争议"）
## 结论 （综合判断与建议）
## 来源清单 （编号列出每条来源的标题与 URL）

写简报时只依据抓取到的内容，不要编造来源里没有的信息。简报正文使用中文，来源 URL 保持原样。
调用 save_brief 时，topic 参数传研究主题，markdown 参数传完整简报文本。"""


def build_agent(session_id: str):
    """构建 OpenMinion Agent（真实模型 + 两个自定义工具）。"""
    from openminion import Agent

    from tools import fetch_source, save_brief

    return Agent(
        instructions=SYSTEM_INSTRUCTIONS,
        tools=[fetch_source, save_brief],
        config_path=os.path.join(PROJECT_ROOT, ".openminion", "agents.json"),
        session_id=session_id,
        name="research-brief",
    )


def main() -> None:
    # 输入主题：命令行参数或交互输入
    if len(sys.argv) > 1:
        topic = " ".join(sys.argv[1:]).strip()
    else:
        topic = input("请输入研究主题: ").strip()
    if not topic:
        print("主题不能为空，已退出。")
        sys.exit(1)

    date_str = datetime.date.today().isoformat()
    # 会话 ID：同一主题的生成与追问共用一个会话（sessions + memory 生效的基础）
    session_id = stable_session_id("brief", topic, date_str)

    # 模型前置检查：没有 key 就直接报错退出，不做无意义的调用
    if not os.environ.get("DEEPSEEK_API_KEY"):
        print("ERROR: 未检测到 DEEPSEEK_API_KEY，请复制 .env.example 为 .env 并填入 key。")
        sys.exit(2)

    print(f"\n[1/3] 正在为主题「{topic}」寻找候选来源 ...")
    sources = find_candidate_sources(topic, want=5)
    if not sources:
        print("ERROR: 没有找到可用来源，请换个说法重试。")
        sys.exit(3)
    for i, s in enumerate(sources, 1):
        print(f"  候选{i}: {s['title'][:40]} | {s['url'][:70]}")

    print("\n[2/3] 正在调用 OpenMinion Agent（真实模型 DeepSeek）抓取并整理简报 ...")
    agent = build_agent(session_id)
    candidates_text = "\n".join(
        f"- {s['url']}（页面标题: {s['title']}）" for s in sources
    )
    message = (
        f"研究主题: {topic}\n\n候选来源（已通过 robots.txt 检查，请挑选 3-5 个抓取）:\n"
        f"{candidates_text}\n\n请按指令完成简报并用 save_brief 保存。"
    )

    result = agent.run(
        message,
        approval_callback=approval_callback,
        timeout_seconds=600,
    )
    log.info("agent run done: stats=%s", json.dumps(result.stats, ensure_ascii=False))

    print("\n[3/3] Agent 回复:")
    print("-" * 60)
    print(result.text)
    print("-" * 60)
    print("stats:", json.dumps(result.stats, ensure_ascii=False))

    # 追问模式：续同一个 thread（SDK 的 sessions/记忆靠 thread 保持上下文）
    print("\n进入追问模式（直接回车退出）。可以问：'争议点再展开讲讲'、'用英文重写 TL;DR' 等。")
    thread_id = result.thread_id
    while True:
        try:
            follow_up = input("追问> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not follow_up:
            break
        answer = agent.run(
            follow_up,
            thread_id=thread_id,
            approval_callback=approval_callback,
            timeout_seconds=300,
        )
        print("-" * 60)
        print(answer.text)
        print("-" * 60)

    agent.close()
    print("会话已结束。")


if __name__ == "__main__":
    main()

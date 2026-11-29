# Research Brief Agent — 研究简报 Agent

Cortensor Hackathon #5 参赛作品：输入一个主题，自动搜索并抓取 3–5 个公开来源，
用真实大模型整理成结构化 Markdown 研究简报并保存到 `briefs/` 目录，之后还支持追问。

**运行时的实质部分是 [OpenMinion](https://pypi.org/project/openminion/) SDK**：
`Agent` 门面 + `@tool` 自定义工具 + sessions 会话 + memory 记忆 + permissions 权限
（`min_scope` / `approval_callback`）+ diagnostics 诊断（doctor / 日志 / usage 统计）。

## 一键演示（推荐：只运行一个文件，全程自动，无需任何输入）

```bash
python demo.py                # 默认主题：固态电池
python demo.py "可控核聚变"    # 可选：自定义主题
```

脚本会自动依次完成并打印 7 个部分，直接滚动截屏即可：

1. OpenMinion SDK 版本
2. `openminion doctor` 诊断摘要（结论行 + 关键检查项）
3. 工具单元测试结果
4. 真实模型端到端运行：搜索候选来源 → Agent 抓取 3 个来源 → 生成并保存简报（含本次运行统计）
5. 生成的简报全文
6. 同一会话自动追问（演示 sessions / memory）
7. 运行日志证据（logs/agent.log 尾部）

> **只需运行这一个文件**：脚本启动时会自检依赖。如果当前 `python` 没装
> openminion（机器上常有多个 Python），它会顺着 PATH 上的 `openminion` 命令
> 反查出正确解释器并自动重启自己，因此 `python demo.py` 在任何解释器下都能跑通。

> 全程真实调用 DeepSeek，不伪造任何输出；若某轮被运行时的校验拦截，
> 脚本会如实提示并按需自动重试一次。

## 演示视频

演示视频（YouTube Unlisted，不公开链接）：https://www.youtube.com/watch?v=ycaOVdhzpcQ

标题：Research Brief Agent — OpenMinion Demo (Cortensor Hackathon #5)。
视频内容为一次完整实跑：搜索候选来源 → 抓取正文 → 生成并落盘简报 → 同会话追问，
全程无需人工输入。

## 工作流程

```
输入主题 → Bing 中国版搜索候选来源（Scrapling，过滤 robots.txt）
        → OpenMinion Agent（DeepSeek 真实模型）
            ├─ fetch_source 工具：抓取 3–5 个来源正文（READ_ONLY 权限）
            └─ save_brief  工具：保存简报（写入类，经审批回调放行）
        → 简报保存到 briefs/<日期>-<主题>.md
        → 追问模式（续同一个 thread_id，SDK 会话/记忆保持上下文）
```

## 环境要求

- Python 3.11+（开发时使用 3.13.14）
- 一个真实模型的 API key（本项目用 DeepSeek，OpenAI 兼容端点；echo 模式不算数）

## 安装与复现步骤

```bash
# 1. 安装依赖
pip install openminion scrapling

# 2. 初始化 OpenMinion 配置（生成 .openminion/agents.json）
openminion config init

# 3. 配置真实模型 provider（把 openai provider 指向 DeepSeek）：
#    编辑 .openminion/agents.json：
#      agents.openminion.provider = "openai"
#      providers.openai.base_url  = "https://api.deepseek.com/v1"
#      providers.openai.model     = "deepseek-chat"
#      providers.openai.api_key_env = "DEEPSEEK_API_KEY"

# 4. 配置密钥（.env 已被 .gitignore 排除，绝不提交！）
cp .env.example .env
#    然后编辑 .env 填入你的 DEEPSEEK_API_KEY

# 5. 跑通官方最小闭环（自检）
openminion --version
openminion doctor

# 6. 单元测试（不依赖模型）
python -m tests.test_tools

# 7. 端到端运行
python agent.py "量子计算"
```

## 目录结构

```
agent.py                 # 主入口：搜索来源 → Agent 运行 → 追问模式
demo.py                  # 一键演示（7 段，零输入）
run_visible.py           # 可见窗口包装器：录屏用，路径自动推导、参数透传
tools/
  fetch_source.py        # @tool：Scrapling 抓取网页正文（READ_ONLY + robots.txt 检查）
  save_brief.py          # @tool：保存 Markdown 简报（章节标题级校验）
briefs/                  # 生成的简报输出目录
notes/                   # Building Blocks Tested 与 What We Learned
demo/                    # 演示脚本与录屏指引
tests/test_tools.py      # 工具单元测试
logs/                    # 运行日志（diagnostics）
README.md                # 项目说明、安装、运行、演示
STATUS.md                # 状态、路线图、已知问题
RELEASE.md               # 变更日志（Keep a Changelog）
BUILDING_BLOCKS_TESTED.md # hackathon 交付物：验证过的 SDK 模块
WHAT_WE_LEARNED.md       # hackathon 交付物：踩坑与 SDK 改进建议
LICENSE                  # MIT
MANIFEST.txt             # 交付包内每个文件的 sha256 清单
requirements.txt         # 依赖（版本已锁定）
.env.example             # 环境变量模板（只有键名）
.openminion/             # SDK 本地状态（gitignore，不提交）
```

## 简报格式

每份简报固定包含六个部分：`TL;DR`、`背景`、`关键要点（带来源标注）`、
`争议点 / 分歧`、`结论`、`来源清单`。`save_brief` 会按**标题行**校验这六部分
（`^#{1,3}\s*<部分名>`），并要求每节至少有 10 个字符正文；缺少任何一个部分、
或某节只有标题没有内容，都会拒绝保存。

## 合规与安全

- 只抓取公开、免费可访问的页面；抓取前检查 robots.txt，被禁止即跳过；
- 不绕付费墙、不登录抓取（已知付费墙特征直接跳过）；
- API key 只存于本地 `.env`（gitignore），通过环境变量注入，不写进任何提交；
- 权限：抓取工具标记 `READ_ONLY`，写盘工具经 `approval_callback` 审批，
  非白名单写操作一律拒绝并记录日志。

## 已测试的构建模块与踩坑记录

- [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md) —— 逐个 SDK 构建模块的真实调用方式与验证结果，
  以及 9 个可复现问题（含处理方式）
- [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md) —— 对 Cortensor / OpenMinion 团队的具体反馈与改进建议
- 过程记录：[notes/01-building-blocks-tested.md](notes/01-building-blocks-tested.md)、
  [notes/02-what-we-learned.md](notes/02-what-we-learned.md)

## 环境适配说明（Windows / 国内网络）

- 国内网络直连 PyPI 官方源过慢，安装时可用镜像：
  `pip install openminion -i https://mirrors.aliyun.com/pypi/simple/`
- DuckDuckGo / 百度 / 搜狗 / 360 / 维基百科在大陆网络不可达或长期超时，
  来源搜索统一使用 Bing 中国版（cn.bing.com）；
- 用户目录含非 ASCII 字符时，`curl_cffi`（Scrapling 底层）加载 CA 证书会报
  错误码 77，`tools/fetch_source.py` 会在启动时把证书复制到 ASCII 路径并设置
  `CURL_CA_BUNDLE` 自动规避；
- **双通道抓取**：实测 Scrapling（curl_cffi）在连续请求后会整段超时，
  而系统 `curl` 仍正常，因此 `tools/http.py` 实现"Scrapling 优先 + curl 兜底"；
- **抓取缓存**：抓取成功过的页面会缓存在 `.cache/pages/`，实时抓取失败时
  自动回退到缓存副本，并在返回内容中**明确标注"缓存副本"与原始抓取时间**
  （不伪造内容、不隐瞒来源时间）；
- **每轮 LLM token 预算**：OpenMinion 运行时默认单轮 100k token（硬编码），
  因此单页正文截断到 1600 字符、每轮最多抓 3 个来源，避免触顶被守卫中断。

## License

MIT —— 见 [LICENSE](LICENSE)。

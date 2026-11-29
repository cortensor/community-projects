# Building Blocks Tested（测试过的 SDK 构建模块）

对 OpenMinion 0.1.24 的以下模块做了真实调用测试（Python 3.13.14 / Windows 11）：

| 模块 | 怎么用的 | 测试结果 |
|---|---|---|
| `Agent`（`openminion.api`） | `Agent(instructions=..., tools=[...], config_path=...)` + `agent.run(message, approval_callback=...)`，类型化门面，返回 `AgentRunResult`（含 text/stats/session_id） | ✅ 端到端 9 次 LLM 调用正常（2026-11-28 实录），stats 统计完整（input/output tokens、llm_calls、tool_calls、tool_errors） |
| `@tool` 装饰器（`openminion.tools`） | `fetch_source`（`min_scope="READ_ONLY"`）与 `save_brief`（`idempotent=True`）两个自定义工具；参数由函数签名 + `Annotated` 描述自动生成 pydantic 模型 | ✅ 9/9 单元测试通过（原有 6 个 + v0.1.1 新增 3 个覆盖校验绕过场景）；工具被运行时正确选择与调用（`tool_calls` 4–6，随重试次数浮动；`tool_errors: 2`，其中一轮被运行时守卫拦截后重试恢复） |
| permissions / action policy | 工具级 `min_scope` 分类 + 运行时 `approval_callback` 审批写操作（白名单外一律拒绝并记日志） | ✅ 写操作被正确拦截审批；READ_ONLY 工具免确认直接执行 |
| sessions | `session_id` 显式传入 `Agent`；追问时复用上一轮的 `thread_id`（`AgentRunResult.thread_id`）来续同一个 thread | ✅ 只传 session_id 时追问拿不到上下文；改为续 `thread_id` 后模型能准确复述前一轮内容 |
| memory | 运行时 `memory_v2`（默认开启），事实/会话摘要存 `.openminion/state/openminion.db`；跨轮上下文通过 `thread_id` 续接 | ✅ 会话状态持久化正常；`memory retention posture` doctor 检查通过；实测第二轮能准确回忆第一轮给出的数字 |
| diagnostics | `openminion doctor`（20 ok / 6 warn / 0 fail）+ 项目级日志（控制台 + `logs/agent.log`）+ `AgentRunResult.stats` 用量统计 | ✅ 三层诊断信息齐备，演示视频可直接展示真实调用证据（`openminion doctor` 实测 20 ok / 6 warn / 0 fail） |
| provider 体系 | openai 兼容 provider 指向 `https://api.deepseek.com/v1`（SDK 内部按域名识别 deepseek vendor），key 经 `api_key_env` 从进程环境注入 | ✅ 真实模型（deepseek-chat）完成全部 9 次调用，echo 模式未使用 |
| 工具结果信封 | 用运行时的标准 `{ok, verified, content, error, data}` 信封返回工具结果 | ✅ 错误原因能原样回到模型（见下方坑 3） |
| freshness 校验 | 工具 `data` 中带 `retrieved_at` 时间戳，满足运行时的"带日期证据"要求 | ✅ 未再被 freshness 守卫替换收尾语 |

## 测试中遇到的 Bug / 坑

1. **curl_cffi CA 证书错误（错误码 77）**：Windows 用户目录路径含非 ASCII 字符时，
   Scrapling 底层 curl_cffi 无法加载 `certifi` 的 `cacert.pem`（原生库读不了中文路径）。
   缓解：启动时把证书复制到 ASCII 路径并设置 `CURL_CA_BUNDLE` / `SSL_CERT_FILE`。
2. **DuckDuckGo 不可达（curl 错误 28 超时）**：大陆网络环境下 DDG 搜索端点连接超时；
   百度 / 搜狗 / 360 / 维基百科同样超时。缓解：来源发现改用 Bing 中国版 HTML 端点。
3. **工具返回 `status: "error"` 会被运行时吞成 "Tool execution failed"**：
   模型看不到真实原因（如"简报太短"），误判整条任务失败。
   缓解：改用运行时标准信封 `{ok, content, error, data}`，原因原样传给模型。
4. **每轮 LLM 总 token 预算默认 100k 且硬编码**：抓 5 个长页面后累计输入 token
   逼近上限，运行时会返回 "decision context exceeded the available token budget"。
   缓解：单页正文截断到 1600 字符、每轮最多 3 个来源。
5. **入口任务条件契约**：模型若跳过 `task_update(start)` 直接调工具，运行时会
   拒绝并返回 "could not safely update the task conditions"（模型行为抖动）。
   缓解：指令里明确"先提交任务条件再抓取"，并在演示脚本中对该情况如实重试一次。
6. **Scrapling 通道整段失效而系统 curl 正常**：连续请求后 curl_cffi 全部超时，
   `curl` 命令仍返回 200。缓解：`tools/http.py` 实现双通道（Scrapling 优先 + curl 兜底）。
7. **正文抽取被导航条污染**：直接取全页文本时前 1600 字符全是导航。
   缓解：标题锚点裁剪 + 跳过开头短行（<40 字符）从第一个长句开始取正文。
8. **追问拿不到上文**：仅复用 `session_id` 时，第二轮完全不知道第一轮做了什么。
   正确做法是续 `AgentRunResult.thread_id`（`agent.run(..., thread_id=...)`），
   文档里不显眼，但这是会话延续的关键。
9. **第三方抓取库的日志会污染"运行证据"**：Scrapling 每次重试失败都以 ERROR
   级别写一条完整错误，而它失败后我们本来就会回退到 curl 并成功。结果
   `logs/agent.log` 尾部堆满 ERROR，演示时看起来像整轮崩了，且每个失败站点
   白等一个完整超时（15s×7 ≈ 2 分钟）。缓解：① 导入 scrapling 后强制
   `setLevel(CRITICAL) + disabled`（它会在导入时重置日志级别，必须在导入之后设）；
   ② `tools/http.py` 记录"已被证伪的域名"，同一次运行内该域名直接走 curl；
   ③ 用一条 INFO 结论（"scrapling 在 X 不可用，改用系统 curl"）替代逐次重试噪声。

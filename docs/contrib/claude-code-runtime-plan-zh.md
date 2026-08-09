# 用 Claude Code 驱动仿真（替代直接调用模型 API）：分析与计划

> 目标：把 MatrAIx 里"人格代理（persona agent）"的推理后端，从**直连模型 HTTP API**
> 改为**通过 Claude Code 运行**（CLI 或 Claude Agent SDK），从而复用订阅额度、统一
> 轨迹/成本口径，并让 persona 具备工具与文件能力。

---

## 1. 现状分析

### 1.1 当前有两条完全不同的执行路径

| 路径 | 触发方式 | 谁在调模型 | 代码位置 |
|------|----------|-----------|----------|
| **A. Host-native（`--execution-mode auto`，默认）** | survey / chat 任务 | 进程内直接 HTTP 打 `api.anthropic.com` / OpenAI SDK / DashScope | `packages/playground/src/playground/model_client.py`、`user_sim/tool_client.py` |
| **B. Docker CLI harness（`--execution-mode force_docker`）** | `--agent-name persona-claude-code` | **已经是 Claude Code CLI**（`claude --print --output-format=stream-json`） | `environment/runtime/harbor/agents/installed/claude_code.py`、`environment/agents/matraix/agents/persona/claude_code.py` |

**关键结论：仓库里已经存在一条"用 Claude Code 跑仿真"的通路（路径 B），只是它只覆盖
survey / chat，且必须走 Docker。** 真正需要改造的是路径 A —— 也就是默认模式下的
host-native 人格代理。

### 1.2 路径 A 的模型调用面（要改的就是这两个接口）

整个 host-native 仿真只通过**两个窄 Protocol** 触达模型，这是最大的有利条件：

**接口 ①：一次性 JSON 输出**
```python
# packages/playground/src/playground/openai_client.py:44
class ChatClient(Protocol):
    def complete_json(self, system: str, user: str) -> Dict[str, Any]: ...
```
工厂：`model_client.py:149  build_json_client(model, *, temperature)`

调用方：
- `inprocess/survey_eval.py:105-106` —— 问卷一次性作答（核心 survey 仿真）
- `user_sim/runner.py:219, 342` —— 对话结束后的自评问卷（self-report）
- `post_run_feedback.py:237` —— 跑后反馈

**接口 ②：多轮工具调用**
```python
# packages/playground/src/playground/user_sim/tool_client.py:22
class ToolStepClient(Protocol):
    def complete_with_tools(self, messages: List[Dict[str, Any]]) -> List[ToolCall]: ...
```
工厂：`tool_client.py:186  build_tool_step_client(model, *, temperature, capabilities)`

调用方：`user_sim/session.py:70`（`UserSimSession.next_action`），驱动
`runner.py` 的 `run_playground` / `run_playground_async` 多轮对话循环。

现有实现：`AnthropicJSONClient`（urllib 裸调 Messages API）、`OpenAIChatClient`、
`OpenAIToolStepClient`、`AnthropicToolStepClient`。模型字符串按前缀分发：
`anthropic/` → `openai/` → `dashscope/` → `gpt-` → 兜底 Anthropic。

### 1.3 仓库里已有的 Claude Code 接入先例（可直接复用）

这是本次改造成本低的第二个关键原因 —— **不需要从零摸索**：

1. **`claude-agent-sdk>=0.1.17` 已是根依赖**（`pyproject.toml:8`），无需新增依赖。
2. **`environment/runtime/harbor/analyze/backend.py`** 已经封装好了 SDK 调用范式：
   - `query_agent()` 用 `ClaudeAgentOptions(output_format={"type": "json_schema", "schema": ...})`
     拿**结构化 JSON 输出**；
   - `query_llm()` 用 `tools=[]` 做**纯 LLM 调用、不给文件权限** —— 正是 persona
     仿真需要的形态；
   - 从 `ResultMessage.total_cost_usd` 取成本。
3. **`environment/runtime/harbor/utils/env.py:174  resolve_claude_sdk_auth()`**
   已经处理好全部鉴权分支：`ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` /
   `claude /login` 会话（含 macOS Keychain）/ Bedrock·Vertex·Foundry，以及
   `CLAUDE_FORCE_OAUTH=1` 强制走订阅。
4. **`packages/rewardkit/src/rewardkit/judges.py:56`** 已经在用订阅 OAuth token 做评审。

### 1.4 不在本次范围内的模型调用（需明确说明）

| 调用点 | 说明 | 建议 |
|--------|------|------|
| Chat SUT 侧（`MATRIX_CHATBOT_ENGINE`，默认 `gpt-4o-mini`，`harbor/chat_eval.py:110`） | 被测系统，不是 persona | **不改**。被测系统换后端会破坏实验对照 |
| Web / OS-app agent（`persona-browser-use`、`persona-computer-1`、`persona-openhands-sdk`） | 各自内部的 agent loop（截图/DOM 循环） | **不改**。Claude Code 无法驱动浏览器循环；如需统一计费可走 `ANTHROPIC_BASE_URL` 代理 |
| 报告聚合 LLM（`job_aggregation.py:2031  _reporting_llm_client`，仅支持 OpenAI） | 跑后报告生成 | 可作为 Phase 5 的可选扩展 |
| 容器内评分（`scoring.py:107  StdlibOpenAIChatClient`） | verifier 容器内，无 Claude Code 可用 | **不改** |

---

## 2. 三个方案选项

| 方案 | 做法 | 改动量 | 适用 |
|------|------|--------|------|
| **方案 0：零改动** | 直接用 `--execution-mode force_docker --agent-name persona-claude-code` | 0 | 立刻验证"Claude Code 当 persona"效果；但每 trial 起一个容器，population-scale 不可行 |
| **方案 1（推荐）：新增 Claude Code 后端客户端** | 在两个 Protocol 上各加一个 `ClaudeCode*` 实现，通过模型前缀 `claude-code/` 选用 | 中（~4 个新文件 + 2 处工厂分发） | 默认 auto 模式下 host-native 走 Claude Code，保留多厂商对照 |
| **方案 2：全量替换** | 删掉 Anthropic/OpenAI/DashScope 客户端，只留 Claude Code | 大 | **不建议**：会丢失跨厂商对照能力，而这正是 MatrAIx 作为评测基础设施的核心价值 |

**推荐方案 1**，理由：MatrAIx 的定位是"用异质仿真用户评测 AI 系统"，跨模型对照
（Claude / GPT / Qwen / DeepSeek）是方法学基础。Claude Code 应作为**新增后端**，
而非替换。

---

## 3. 实施计划（方案 1）

### Phase 1 — Claude Code JSON 客户端（接口 ①）

**新文件**：`packages/playground/src/playground/claude_code_client.py`

```python
class ClaudeCodeJSONClient:
    """通过 claude-agent-sdk 提供 complete_json，形状与 AnthropicJSONClient 一致。"""
    def __init__(self, model: str, *, temperature: float = 0.7,
                 max_turns: int = 1, timeout_seconds: float = 300.0): ...
    def complete_json(self, system: str, user: str) -> Dict[str, Any]: ...
```

实现要点：
- 内部复用 `harbor.analyze.backend.query_llm` 的形态：
  `ClaudeAgentOptions(allowed_tools=[], permission_mode="bypassPermissions", model=...)`。
- **系统提示词覆盖**：persona 身份必须放在 `system_prompt` 通道，且要**替换**而非
  追加 Claude Code 默认的"编码助手"人设 —— 否则 persona 会被编码助手身份污染。
  这一点需在 Phase 1 第一步实测确认 SDK 的 `system_prompt` 语义（见 §4 风险 R3）。
- **不给工具**（`allowed_tools=[]`）、不给文件访问，保证 survey 作答是纯推理。
- 输出用 `output_format={"type": "json_schema", "schema": ...}`；schema 从
  `survey_eval.py` 的 answer envelope 推导。若暂不接 schema，则回落到
  `openai_client.coerce_json()` 解析文本。
- 鉴权：调用 `resolve_claude_sdk_auth()`（从 `harbor.utils.env` 导入）。
- 成本：把 `ResultMessage.total_cost_usd` 通过 `AgentContext.cost_usd` 回写，
  与 `claude_code.py:1182` 现有口径对齐。

**⚠️ 同步/异步桥接（关键实现细节）**：
`claude_agent_sdk.query()` 是 async，而 `complete_json` 的调用方
`survey_eval.py` 是同步的，但 `runner.py:342` 的 `run_playground_async` **本身运行在
事件循环里**。因此**不能**简单写 `asyncio.run()` —— 在运行中的循环里调用会抛
`RuntimeError: asyncio.run() cannot be called from a running event loop`。

正确做法：
```python
def complete_json(self, system, user):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(self._acomplete(system, user))   # 无循环：直接跑
    # 有循环：丢到独立线程的新循环里跑
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, self._acomplete(system, user)).result()
```
同时新增 `async def acomplete_json(...)`，并在 `runner.py` 的 async 路径上优先使用它
（`self_report.py` / `self_report_runtime.py:35` 已经在做 `hasattr(client, "complete_json")`
的能力探测，扩展成先探 `acomplete_json` 即可）。

**工厂分发**（`model_client.py:149  build_json_client`）：在最前面加一个分支
```python
if value.startswith("claude-code/"):
    return ClaudeCodeJSONClient(value.split("/", 1)[1], temperature=temperature)
```

### Phase 2 — Claude Code 工具步进客户端（接口 ②）

**新文件**：`packages/playground/src/playground/user_sim/claude_code_tool_client.py`

`ClaudeCodeToolStepClient.complete_with_tools(messages) -> List[ToolCall]`

实现思路（**用结构化输出模拟工具调用**，比接 SDK 自定义工具简单得多）：
1. 把 `messages[]` 折叠成 `system` + 单个 user prompt（system 段取 `role == "system"`
   的合并，其余转成对话记录文本）—— 与 `AnthropicToolStepClient.complete_with_tools`
   的折叠逻辑一致（`tool_client.py:115-123`）。
2. 把 `user_sim/tools.py:anthropic_tool_definitions(capabilities)` 的工具集翻译成一个
   JSON Schema：`{"action": "send_message" | "end_conversation" | <capability>,
   "message": str, "reason": str, "arguments": {...}}`。
3. 用 `output_format={"type": "json_schema", ...}` 拿结果，映射回 `ToolCall(name, args)`。
4. 无输出时回落 `ToolCall("send_message", {...})`，与现有实现的兜底一致
   （`tool_client.py:81-83`、`166-169`）。

**注意**：Claude Code 会话是有状态的。`UserSimSession` 已经自己维护 `messages[]`
（`session.py:66`），所以**每轮用无状态的 `query()` 重发全量 messages** 是最安全的
选择；用 `ClaudeSDKClient` 复用会话虽能省 token，但会与 `messages[]` 形成双重记忆，
容易漂移 —— 留作 Phase 4 的性能优化项，且需单独验证。

**工厂分发**（`tool_client.py:186  build_tool_step_client`）：同样加 `claude-code/` 分支。

### Phase 3 — 模型注册与配置打通

| 文件 | 改动 |
|------|------|
| `application/playground/backend/service/config.py:33  PERSONA_MODEL_KNOB_META` | 新增 `claude-code/sonnet`、`claude-code/opus`、`claude-code/haiku` 三个条目（label + description 说明"经 Claude Code 运行，可用订阅额度"） |
| `application/playground/backend/tests/test_config.py` | 补断言 |
| `packages/playground/src/playground/persona_model.py:10` | `resolve_persona_model` 无需改（纯字符串透传），补测试即可 |
| `application/playground/frontend/src/lib/personaAgentCatalog.ts` | 前端模型下拉补对应项 |
| `docs/environment/agents.md` | 在"Persona model"与"Environment variables (host)"两节补 Claude Code 后端说明与鉴权矩阵 |
| `application/playground/.env.local.example` | `CLAUDE_CODE_OAUTH_TOKEN` 已存在（第 47 行），补 `CLAUDE_FORCE_OAUTH` 注释 |

### Phase 4 — 规模化与可观测性

- **并发闸门**：SDK 每次 `query()` 会拉起一个 Claude Code CLI 子进程，比 HTTP 请求重
  得多。新增 `MATRIX_CLAUDE_CODE_MAX_CONCURRENCY`（默认建议 4–8），用信号量限流。
- **重试**：订阅额度触发 429 时按指数退避重试；复用 `chat_eval.py:265` 已有的退避写法。
- **成本/Token 归集**：`ResultMessage` 的 `total_cost_usd`、turn 数写入 trial 事件流
  （`playground/harbor/trial_events.py:TrialEventWriter`），让 Playground 报告能显示
  Claude Code 路径的成本。
- **超时**：CLI 冷启动 + 长 system prompt（1290 维 persona + 问卷）可能显著慢于
  HTTP；`timeout_seconds` 默认给到 300s 并可配。

### Phase 5 — 验证

1. **单元测试**：`packages/playground/src/playground/tests/test_claude_code_client.py`
   —— 注入 fake SDK，断言 prompt 组装、schema 形状、事件循环桥接（含"已在循环内"分支）、
   `ToolCall` 映射。参考现有 `tests/test_model_client.py` 的注入式写法。
2. **烟测**：`persona_0042` + `application/tasks/example-survey_product-feedback`，
   `-m claude-code/haiku`，确认产出 `survey_result.json` 且答案完整（无 `max_tokens` 截断）。
3. **对照实验（必须做）**：同一批 persona（建议 ≥100）分别用
   `anthropic/claude-haiku-4-5`（API）与 `claude-code/haiku`（Claude Code）跑同一问卷，
   比较：**答案分布是否漂移、跨 persona 方差是否收缩、单 trial 时延、单 trial 成本**。
   这一步是决定能否把 Claude Code 设为默认后端的依据。
4. **回归**：`uv run pytest packages/playground application/playground/backend`。

---

## 4. 风险与需要提前决策的问题

| # | 风险 | 影响 | 缓解 |
|---|------|------|------|
| **R1** | **无 temperature 控制** —— Claude Code / SDK 不暴露采样温度，而当前 persona 客户端默认 `temperature=0.7` 来制造人群异质性 | **最严重**。人格多样性可能塌缩，直接动摇 population-scale 仿真的方法学根基 | Phase 5 第 3 步的方差对照是硬门槛；若方差显著收缩，只能把 Claude Code 定位为"高保真单体仿真"而非"人群仿真"后端 |
| **R2** | **仅限 Anthropic 模型** | 失去 GPT / Qwen / DeepSeek 对照 | 采用方案 1（新增而非替换）即可规避 |
| **R3** | **Claude Code 自带系统提示词**（编码助手人设 + 工具说明）污染 persona 身份 | persona 行为偏离画像 | Phase 1 首要验证项：确认 SDK `system_prompt` 是覆盖而非追加；无法覆盖则该方案的仿真效度存疑，需在文档中明示 |
| **R4** | **订阅额度限流** —— Pro/Max 计划的并发与速率远低于 Console API | 大规模跑批不可行 | 仓库自身的 `resolve_claude_sdk_auth()` 文档串已经写明此权衡：默认保留 `ANTHROPIC_API_KEY`，订阅需显式 `CLAUDE_FORCE_OAUTH=1`。沿用同一策略，并在 `docs/environment/large-scale-runs.md` 标注"Claude Code 后端不建议用于 1M 级跑批" |
| **R5** | **子进程开销** —— 每轮对话一个 CLI 进程 | 多轮 chat 任务时延放大 | Phase 4 并发闸门；后续可评估 `ClaudeSDKClient` 会话复用（注意与 `messages[]` 的双重记忆问题） |
| **R6** | **Windows 支持** —— `PersonaJsonSurvey` 标了 `SUPPORTS_WINDOWS = True`，需确认 Claude Code CLI 在 Windows 主机上的 SDK 行为 | 本机开发环境即为 Windows | Phase 1 在本机先验证 |

---

## 5. 建议的推进顺序

1. **先做方案 0（今天就能做）**：跑一次
   `--execution-mode force_docker --agent-name persona-claude-code`，
   拿到"Claude Code 扮演 persona"的真实产出，用来判断 R3（人设污染）严不严重。
2. R3 可控 → 进入 **Phase 1**（survey 单点，最小闭环，改动面最小、价值最直接）。
3. Phase 1 通过对照实验（尤其 R1 方差检验）→ 再做 **Phase 2**（多轮 chat）。
4. Phase 3–5 收尾。

**建议不要一次性做完 Phase 1+2**：survey 是一次性 JSON 调用，是验证 R1/R3 两个方法学
风险的最廉价探针；chat 的工具调用映射复杂度高一个量级，应当在 R1/R3 有结论之后再投入。

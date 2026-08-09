# 选择 persona agent 与模型

每次运行都要指定 agent、模型、persona 和任务 —— 通过 Playground、
`generate_application_job.py`，或手写的 Matraix Playground recipe。

## 执行模式（默认 **auto**）

Playground 里的 **Mode** 和 `generate_application_job.py --execution-mode` 共用同样的三个取值。
**没有特殊理由就用 `auto`。**

| 模式 | Survey / chat | Web / OS-app |
|------|---------------|--------------|
| **`auto`**（默认） | 宿主机：`persona-json-survey` / `persona-user-sim` | Docker（macOS/iOS CUA 走 use.computer）；agent 由任务路径推断 |
| **`force_docker`** | Docker CLI harness（未指定 `--agent-name` 时默认 `persona-claude-code`） | Docker |
| **`smoke`** | 冒烟档案 | — |

**重要：** 对 web/os-app 来说，`auto` 并**不**意味着"不用 Docker" ——
只有 survey/chat 跳过任务镜像。四种类型的 CLI 完整演练见
[quickstart.md §6–7](../quickstart.md#6-one-persona--cli-with-mode-auto-default)。

auto 模式下的 web agent（路径启发式）：

- `*browser-use*` → `persona-browser-use`
- `*cocoa*` → `persona-cocoa`
- `*cua*` / `*os-app*` / `*computer-use*` → `persona-computer-1`
- 其余 web → `persona-openhands-sdk`

## 参数

| 参数 | 含义 | 示例 |
|------|---------|---------|
| `-a` | persona agent（仅手动 `harbor run` 用） | `persona-browser-use` |
| `-m` | persona LLM（模拟用户） | `anthropic/claude-sonnet-4-6` |
| `-p` | 任务场景 | `application/tasks/example-survey_product-feedback` |
| `--ak persona_path` | persona YAML（**用哪份档案**） | `persona/datasets/matraix-persona-dev-sample/persona_0042.yaml` |
| `--model-name` | 等同 `-m`，用于 `generate_application_job.py` | `openai/gpt-4o-mini` |
| `--execution-mode` | `auto` / `force_docker` / `smoke` | `auto` |

默认冒烟 persona：`persona/datasets/matraix-persona-dev-sample/` 中的 **`persona_0042`**。

## persona 模型（`-m` / `--model-name`）

**persona LLM** 是扮演模拟用户的那个模型。它与对话侧的**被测系统（SUT）**后端
（`MATRIX_CHATBOT_ENGINE`、sidecar API 等）是两码事。

所有 persona agent —— 包括 auto 模式下宿主机原生的 survey/chat —— 解析模型的方式一致：

1. Matraix Playground 作业的 `agents[].model_name` 或 CLI 的 `-m` / `--model-name`（**优先**）
2. `MATRIX_CHATBOT_PERSONA_MODEL`（仅对话 auto，且 YAML 未指定模型时）
3. `MATRIX_PERSONA_MODEL` 或 `MATRIX_HARBOR_PERSONA_MODEL`
4. 默认值：`anthropic/claude-haiku-4-5`

web/CUA agent（`persona-browser-use`、`persona-computer-1`、…）和 auto agent
（`persona-json-survey`、`persona-user-sim`）都遵循 YAML 里的 `model_name`。
CLI 包装类 agent（`persona-claude-code`、…）把 `-m` 透传到同一字段。

Playground 支持的 persona 模型包括 Anthropic（`anthropic/claude-*`）、
OpenAI（`openai/gpt-4o*`），以及 DashScope 的 OpenAI 兼容模型
（`dashscope/qwen3.6-plus-2026-04-02`、`dashscope/qwen3.7-max`、
`dashscope/deepseek-v4-pro`、…）。使用 `dashscope/*` 时要设 `DASHSCOPE_API_KEY`
（以及可选的 `DASHSCOPE_API_BASE`）—— 同一个 `-m` 值对 auto 的 survey/chat 和
Docker 的 web/CUA agent 都适用。CLI harness agent
（`persona-claude-code`、`persona-gemini-cli`、`persona-codex`）则绑定特定厂商。
只要设置了对应的 API key，其他 LiteLLM 兼容的模型 id 也可能可用。

## persona agent 一览

| CLI 名称 | 应用类型 | 典型用途 | 示例任务 |
|----------|-------------|-------------|----------------|
| `persona-json-survey` | survey | **auto 模式（推荐）：** 宿主机上一次性 JSON 问卷；无需 Docker | [product-feedback](../../../../application/tasks/example-survey_product-feedback) |
| `persona-user-sim` | chat | **auto 模式（推荐）：** 宿主机上的多轮用户模拟器 + 任务 sidecar | [meal-planning](../../../../application/tasks/chat_meal-planning-nutrition)<br>[openbb-honesty](../../../../application/tasks/chat_openbb-corporate-action-honesty)<br>[acme-support-api](../../../../application/tasks/example-chat-api_support_chatbot) |
| `persona-claude-code` | survey<br>chat | Docker CLI harness —— 配合 `--execution-mode force_docker` 使用，不是 Mode auto | [product-feedback](../../../../application/tasks/example-survey_product-feedback)<br>[acme-support-api](../../../../application/tasks/example-chat-api_support_chatbot)<br>[acme-support-mcp](../../../../application/tasks/example-chat-mcp_support_chatbot) |
| `persona-gemini-cli` | survey<br>chat | 与 `persona-claude-code` 角色相同；Google Gemini CLI | [product-feedback](../../../../application/tasks/example-survey_product-feedback) |
| `persona-codex` | survey<br>chat | 与 `persona-claude-code` 角色相同；OpenAI Codex CLI | [product-feedback](../../../../application/tasks/example-survey_product-feedback) |
| `persona-openhands-sdk` | web | 终端里跑 Python Playwright（DOM 选择器）；快、CI 友好 | [quote-choice-playwright](../../../../application/tasks/example-web-playwright_quote-choice) |
| `persona-browser-use` | web | 在 Chromium 上跑 browser-use agent 循环 | [laptop-choice-browser-use](../../../../application/tasks/example-web-browser-use_laptop-choice) |
| `persona-cocoa` | web | 同一容器内的浏览器 + shell + 文件 | [plan-choice-cocoa](../../../../application/tasks/example-web-cocoa_plan-choice) |
| `persona-computer-1` | web<br>computer-use | 截图式 CUA；自动路由到 use.computer（macOS/iOS）或 Docker Linux | **computer-use：** [macos-calendar-reminder-handoff](../../../../application/tasks/example-computer-use-macos_calendar-reminder-handoff)<br>[ios-photo-access-review](../../../../application/tasks/example-computer-use-ios_photo-access-review)<br>[ios-news-subscription-decision](../../../../application/tasks/os-app-ios_news-subscription-decision)<br>[linux-note-to-csv](../../../../application/tasks/example-computer-use-linux_note-to-csv)<br>**web：** [bookshop-choice-cua](../../../../application/tasks/example-web-cua_bookshop-choice) |

`generate_application_job.py --execution-mode auto` 会按任务类型选择
`persona-json-survey` 或 `persona-user-sim`。用 `--agent-name` 覆盖，
或者用 `--execution-mode force_docker` 切换到上面那些 CLI agent。

真实网页的细节：[web-interaction.md](web-interaction.md)。

Playground 在 UI 中按任务选择 web agent 驱动 —— 这份元数据是给操作者看的，
不该写进 `instruction.md`。

### Web 模式速览

| 模式 | Agent | agent 如何"看到"页面 | 优势 | 代价 |
|------|-------|----------------------------|-----------|------------|
| **Playwright** | `persona-openhands-sdk` | 终端 agent **写并执行 Python**；通过 Playwright **DOM API**（`locator`、`goto`、…）读页面。没有内建截图循环。 | 最省钱的 Docker web 模式；可重复 | agent 必须写出能跑的脚本 |
| **browser-use** | `persona-browser-use` | 专用浏览器循环：每一步模型拿到**页面结构（DOM）**，选择 click/type/scroll 工具。截图是**可选的**，不是每轮都有。 | 为 web 而生的 agent | 比一份写得好的手工脚本慢 |
| **Cocoa** | `persona-cocoa` | 与上面相同的浏览器（**DOM 工具优先**），另有可选的 `browser_screenshot`，以及同一容器内的 **shell + 文件**。 | Docker 里的一体化数字 agent | 基础镜像更重 |
| **CUA** | `persona-computer-1` | 对真实远程桌面**每轮截图**，然后鼠标/键盘操作 —— 最接近"盯着屏幕看"。 | 最高的拟人保真度 | 最慢；LLM 成本更高 |

## 环境变量（宿主机）

persona agent 从**宿主机** shell（或作业的 `agents[].env`）读取 API key。变量名因 agent 而异：

| Agent | 宿主机上必需 | 说明 |
|-------|------------------|-------|
| `persona-json-survey` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY` 或 `DASHSCOPE_API_KEY` | 与 `-m` / YAML 的 `model_name` 匹配。auto 宿主机原生问卷。 |
| `persona-user-sim` | persona：`ANTHROPIC_API_KEY`、`OPENAI_API_KEY` 或 `DASHSCOPE_API_KEY`；SUT 常需 `OPENAI_API_KEY` | persona 模型走 `-m`；对话 sidecar 引擎走 `MATRIX_CHATBOT_ENGINE`（默认 `gpt-4o-mini`）。 |
| `persona-claude-code` | `ANTHROPIC_API_KEY`（或订阅 —— 见下文） | Anthropic 模型 |
| `persona-gemini-cli` | `GEMINI_API_KEY`（或订阅 —— 见下文） | Google 模型，如 `google/gemini-2.5-pro` |
| `persona-codex` | `OPENAI_API_KEY`（或订阅 —— 见下文） | OpenAI 模型，如 `openai/gpt-4o` |
| `persona-openhands-sdk` | **`LLM_API_KEY`**（`-m` 为 `dashscope/*` 时用 `DASHSCOPE_API_KEY`） | 不是 Anthropic/OpenAI 的原生变量名。运行前先映射，例如 `export LLM_API_KEY="$ANTHROPIC_API_KEY"`（与 `-m` 匹配）。DashScope 模型会自动把 `DASHSCOPE_API_KEY` → `LLM_API_KEY`。 |
| `persona-browser-use` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY`、`DASHSCOPE_API_KEY` 或 `LLM_API_KEY` | DashScope：设 `DASHSCOPE_API_KEY`（+ 可选 `DASHSCOPE_API_BASE`）。 |
| `persona-cocoa` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY`、`DASHSCOPE_API_KEY` 或 `LLM_API_KEY` | 任务镜像必须基于 AIO Sandbox。 |
| `persona-computer-1` | `ANTHROPIC_API_KEY` 或 `DASHSCOPE_API_KEY` | Docker Linux 的 web CUA 和 linux computer-use。**use.computer**（macOS/iOS）还需要 `USE_COMPUTER_API_KEY`。安装额外依赖：`uv sync --extra use-computer --extra computer-1`。 |

对话任务可能还需要 `OPENAI_API_KEY` 和 `MATRIX_CHATBOT_*` 导出变量 —— 作业生成器会打印它们。
可选的全局 persona 默认值：`export MATRIX_PERSONA_MODEL=anthropic/claude-sonnet-4-6`
（作业 YAML 设了 `model_name` 时会被覆盖）。

作业 YAML 可以按 agent 传 key，例如 `agents[].env.LLM_API_KEY: ${ANTHROPIC_API_KEY}`。

### 设置 API key

运行前在 shell 里导出（比如写进 `~/.zshrc` 或当前终端）：

```bash
export ANTHROPIC_API_KEY=sk-...
export GEMINI_API_KEY=...
export OPENAI_API_KEY=sk-...

# persona-openhands-sdk（挑一个与 -m 匹配的）
export LLM_API_KEY="$ANTHROPIC_API_KEY"
# export LLM_API_KEY="$GEMINI_API_KEY"
# export LLM_API_KEY="$OPENAI_API_KEY"

export USE_COMPUTER_API_KEY=...  # use.computer 上的 persona-computer-1（macOS/iOS）
```

各 agent 对应的变量名：见下方的 export 代码块。

### CLI 订阅认证（可选）

对 **`persona-claude-code`**、**`persona-codex`** 和 **`persona-gemini-cli`**，
默认路径是在 Matraix Playground runner（启动 Docker 试次的那台机器）上放 **API key**。
如果你已经通过**订阅**在用厂商 CLI，也可以改用订阅 ——
Matraix Playground 会把你本地的凭据文件上传进试次容器。

**Playground：** 把 `application/playground/.env.local.example` 复制成 `.env.local`，
取消对应块的注释，重启后端（`run_dev.sh` / `run_demo.sh`）。

| Harness | 宿主机一次性配置 | 在 `.env.local` 或 shell 中启用 |
|---------|-------------------|----------------------------------|
| `persona-codex` | `codex login` → `~/.codex/auth.json` | `CODEX_FORCE_AUTH_JSON=1` |
| `persona-claude-code` | `claude setup-token` → 粘贴 token | `CLAUDE_FORCE_OAUTH=1` 和 `CLAUDE_CODE_OAUTH_TOKEN=...` |
| `persona-gemini-cli` | Gemini CLI 登录 → `~/.gemini/oauth_creds.json` | `GEMINI_FORCE_OAUTH=1` |

可选的显式路径：`CODEX_AUTH_JSON_PATH`、`GEMINI_OAUTH_CREDS_PATH`。

如果同时设了 API key 和订阅标志，**API key 优先**，除非你设了
`CLAUDE_FORCE_OAUTH=1` 或 `CODEX_FORCE_AUTH_JSON=1`（此时 Claude/Codex 会丢弃 key 改用订阅）。
照例把 `-m` / Playground 的 persona 模型与 harness 的厂商对上。

Web 的 CLI 运行（Playground **Web → CLI family**）使用同一套 runner 凭据；见
[web-interaction.md](web-interaction.md) § web 任务上的 CLI harness。

## 示例

auto 模式（与 Playground 一致；四种类型都推荐）：

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --model-name anthropic/claude-sonnet-4-6 \
  --persona-ids 0042
# 执行打印出来的 harbor 命令 + export
```

生成的 YAML 里包含 `agents[].model_name`；直接编辑它，或者重新生成时传 `--model-name`
来更换 persona LLM。

手动的 Docker web 单行命令（当你已经知道用哪个 agent 时）：

```bash
uv run harbor run \
  -a persona-browser-use \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/example-web-browser-use_laptop-choice
```

对 survey/chat 强制使用 Docker CLI harness（可选；不是 Mode auto）：

```bash
uv run harbor run \
  -a persona-claude-code \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/example-chat-mcp_support_chatbot
```

批量运行：[quickstart.md §7](../quickstart.md#7-batch--sample-many-personas-job)、
[configuration.md](../configuration.md#batch-job-generation)。

## 给任务作者

在 `application/tasks/.../README.md` 里写 **Suggested setup（非强制）**；
不要在 `task.toml` 或 `instruction.md` 里硬性要求某个 agent。

Playground 的 web agent 选择器和本文档是给**操作者**看的。
`instruction.md` 里给模拟用户的 prompt 绝不应该提及是哪个 Matraix Playground agent 在跑这个任务。

## 相关

- [quickstart.md](../quickstart.md)
- [task-guide.md](../application/task-guide.md)
- [web-interaction.md](web-interaction.md)
- [configuration.md](../configuration.md#job-recipe-conventions)

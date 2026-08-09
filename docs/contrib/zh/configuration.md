# 配置

一次 MatrAIx 运行完全由一份 **job recipe** 描述 —— 这是一个 YAML 文件，指定任务、persona agent、语言模型，以及要实例化的 persona 档案。job recipe 放在 `configs/jobs/` 下。

## 推荐的 CLI 路径（Mode **auto**）

对 survey、chat、web 和 os-app，生成一份与 Playground **Mode → auto** 对齐的 recipe，然后运行它：

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --persona-ids 0042   # 或者用 --sample-size N 做批量

uv run harbor run -c configs/jobs/application-task-job-recipe/<generated>.yaml
```

四种类型的完整演练：[quickstart.md §6–7](quickstart.md#6-one-persona--cli-with-mode-auto-default)。
agent 对照表：[environment/agents.md](environment/agents.md)。

只有当你确实想跑 Docker harness 冒烟（survey/chat 通常是 `force_docker` 风格）时，
才用 `-c` 手动指向**仓库里已有的** recipe：

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-survey-local.yaml
```

## job recipe 结构解剖

一份 recipe 有四个主要部分 —— 运行设置、环境、persona agent、任务：

```yaml
job_name: example-survey-product-feedback-auto-n1
jobs_dir: jobs
n_attempts: 1
n_concurrent_trials: 1
timeout_multiplier: 1.0
quiet: false

environment:
  type: host                             # auto 模式的 survey/chat；web/os-app 用 docker
  delete: true

agents:
  - name: persona-json-survey            # survey 在 auto 下会选它
    model_name: anthropic/claude-sonnet-4-6
    kwargs:
      persona_path: persona/datasets/matraix-persona-dev-sample/persona_0042.yaml

tasks:
  - path: application/tasks/example-survey_product-feedback
```

## YAML 字段参考

### Job 元数据

| 字段 | 类型 | 含义 |
|-------|------|---------|
| `job_name` | string | 本次运行的标签。输出产物出现在 `jobs/<job_name>/`。 |
| `jobs_dir` | string | Matraix Playground 写结果的基础目录（默认 `jobs/`）。 |
| `n_attempts` | int | 每个试次重复 N 次。用于测量方差或 pass@k。 |
| `n_concurrent_trials` | int | 并行运行的试次数。1 表示串行；批量跑时调大加速。 |
| `timeout_multiplier` | float | 所有单任务超时乘以这个系数。1.0 为标准值。 |
| `quiet` | bool | 为 `true` 时抑制执行期间的详细日志。 |

### 环境

| 字段 | 类型 | 含义 |
|-------|------|---------|
| `environment.type` | string | Mode **auto** 的 survey/chat 用 `host`；web/os-app（以及 force_docker 的 survey/chat）用 `docker`；macOS/iOS CUA 用 `use-computer`。 |
| `environment.delete` | bool | 为 `true` 时在运行结束后删除 Docker 容器。 |

### Agent

| 字段 | 类型 | 含义 |
|-------|------|---------|
| `agents[].name` | string | persona agent 名称（如 `persona-claude-code`、`persona-browser-use`）。 |
| `agents[].model_name` | string | 带供应商前缀的模型标识（如 `anthropic/claude-sonnet-4-6`、`openai/gpt-4o-mini`、`dashscope/qwen3.7-max`）。 |
| `agents[].kwargs.persona_path` | string | persona YAML 档案路径（如 `persona/datasets/matraix-persona-dev-sample/persona_0042.yaml`）。 |
| `agents[].env` | object | 可选的环境变量覆盖（如 `agents[].env.ANTHROPIC_API_KEY`）。 |

### 任务

| 字段 | 类型 | 含义 |
|-------|------|---------|
| `tasks[].path` | string | `application/tasks/` 下的任务目录路径（如 `application/tasks/example-survey_product-feedback`）。 |

## persona agent 与模型

每次运行都要指定一个 **persona agent**（自动化框架）、一个 **persona LLM**（哪个模型扮演模拟用户），以及可选的 persona 档案本身。

### agent 与模型的搭配

| Agent | 应用类型 | persona 模型 | 示例 recipe | 宿主机上的 API key |
|-------|-------------|---------------|-----------------|-----------------|
| `persona-json-survey` | Survey（**auto**） | 任意 | 生成的 `*-auto-n*.yaml` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY` 或 `DASHSCOPE_API_KEY` |
| `persona-user-sim` | Chatbot（**auto**） | 任意 | 生成的 `*-auto-n*.yaml` | persona 的 key + SUT 常需 `OPENAI_API_KEY` |
| `persona-claude-code` | Survey、Chatbot（`force_docker`） | `anthropic/claude-*` | `appSim-example-survey-local.yaml`、`appSim-example-chat-local.yaml` | `ANTHROPIC_API_KEY` |
| `persona-gemini-cli` | Survey、Chatbot（`force_docker`） | `google/gemini-*` | `appSim-example-survey-local.yaml` | `GEMINI_API_KEY` |
| `persona-codex` | Survey、Chatbot（`force_docker`） | `openai/gpt-*` | `appSim-example-survey-local.yaml` | `OPENAI_API_KEY` |
| `persona-openhands-sdk` | Web（Playwright） | 任意 | `appSim-example-web-playwright-local.yaml` | `LLM_API_KEY`（DashScope 模型用 `DASHSCOPE_API_KEY`） |
| `persona-browser-use` | Web（浏览器自动化） | 任意 | `appSim-example-web-browser-use-local.yaml` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY`、`DASHSCOPE_API_KEY` 或 `LLM_API_KEY` |
| `persona-cocoa` | Web（浏览器 + shell） | 任意 | `appSim-example-web-cocoa-local.yaml` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY`、`DASHSCOPE_API_KEY` 或 `LLM_API_KEY` |
| `persona-computer-1` | Web / Computer-use（macOS、iOS、Linux） | `anthropic/claude-*` 或 `dashscope/*` | `appSim-example-computer-use-macos-local.yaml` | `ANTHROPIC_API_KEY`、`DASHSCOPE_API_KEY`，macOS/iOS 另需 `USE_COMPUTER_API_KEY` |

### persona 模型的解析顺序

**persona LLM** 与对话 sidecar 后端（如 `MATRIX_CHATBOT_ENGINE`）是两码事。Matraix Playground 按以下顺序解析模型：

1. **Job YAML 的 `agents[].model_name`**（优先级最高）
2. **CLI 参数 `-m` 或 `--model-name`**（生成 recipe 时）
3. 环境变量（按 agent 检查；见下表）
4. 默认值：`anthropic/claude-haiku-4-5`

### 支持的模型供应商

- **Anthropic：** `anthropic/claude-haiku-4-5`、`anthropic/claude-sonnet-4-6` 等
- **OpenAI：** `openai/gpt-4o-mini`、`openai/gpt-4o` 等
- **Google Gemini：** `google/gemini-2.5-pro`（配合 `persona-gemini-cli`）
- **DashScope（阿里）：** `dashscope/qwen3.7-max`、`dashscope/deepseek-v4-pro` 等

### API key 与环境变量

跑 job 之前在 shell 里设好。各 agent 读取 key 的方式不同：

#### auto 模式 agent（最灵活）

| Agent | 宿主机上必需的 key |
|-------|----------------------|
| `persona-json-survey` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY` 或 `DASHSCOPE_API_KEY`（与 `-m` 匹配） |
| `persona-user-sim` | persona：`ANTHROPIC_API_KEY`、`OPENAI_API_KEY` 或 `DASHSCOPE_API_KEY`；对话 sidecar：常需 `OPENAI_API_KEY` |

#### CLI harness agent（绑定特定厂商）

| Agent | 宿主机上必需的 key | 示例模型 |
|-------|---------------------|----------------|
| `persona-claude-code` | `ANTHROPIC_API_KEY` | `anthropic/claude-sonnet-4-6` |
| `persona-gemini-cli` | `GEMINI_API_KEY` | `google/gemini-2.5-pro` |
| `persona-codex` | `OPENAI_API_KEY` | `openai/gpt-4o` |

#### web 与 computer-use agent

| Agent | 宿主机上必需的 key |
|-------|----------------------|
| `persona-openhands-sdk` | `LLM_API_KEY`（或 `ANTHROPIC_API_KEY`/`OPENAI_API_KEY`/`DASHSCOPE_API_KEY`；必要时映射到 `LLM_API_KEY`） |
| `persona-browser-use` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY`、`DASHSCOPE_API_KEY` 或 `LLM_API_KEY` |
| `persona-cocoa` | `ANTHROPIC_API_KEY`、`OPENAI_API_KEY`、`DASHSCOPE_API_KEY` 或 `LLM_API_KEY` |
| `persona-computer-1` | `ANTHROPIC_API_KEY` 或 `DASHSCOPE_API_KEY`（macOS/iOS 走 use.computer 时另加 `USE_COMPUTER_API_KEY`） |

### 设置 API key

启动运行前在 shell 里导出：

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
export OPENAI_API_KEY="sk-..."
export GEMINI_API_KEY="..."
export DASHSCOPE_API_KEY="..."

# 使用 persona-openhands-sdk 时，映射到 LLM_API_KEY
export LLM_API_KEY="${ANTHROPIC_API_KEY}"

# 在 macOS 或 iOS 上使用 persona-computer-1 时
export USE_COMPUTER_API_KEY="..."
```

也可以把这些加进 shell 配置（`~/.zshrc`、`~/.bashrc`）让它们持久化。

或者，在 job YAML 里通过 `agents[].env` 按 agent 单独设置：

```yaml
agents:
  - name: persona-claude-code
    model_name: anthropic/claude-sonnet-4-6
    env:
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY}
    kwargs:
      persona_path: persona/datasets/matraix-persona-dev-sample/persona_0042.yaml
```

## Web 交互模式

web 任务支持四种基于 Docker 的执行模式，外加 computer-use（CUA）：

| 模式 | Agent | agent 如何"看到"页面 | 最适合 | 代价 |
|------|-------|----------------------------|----------|-----------|
| **Playwright** | `persona-openhands-sdk` | 终端 agent 写 Python，通过 Playwright DOM API 读取 | 成本低、CI 友好、可重复 | agent 必须写出能跑的脚本 |
| **browser-use** | `persona-browser-use` | 专用浏览器循环，带页面结构（DOM）；可选截图 | 为 web 而生的 agent | 比手写 Playwright 脚本慢 |
| **Cocoa** | `persona-cocoa` | 与 browser-use 相同的浏览器循环；同一容器内还有 shell + 文件 | 不需要 CUA 授权的一体化数字 agent | Docker 基础镜像更重 |
| **CUA（computer-use）** | `persona-computer-1` | 每轮对真实远程桌面截图；鼠标/键盘操作 | 最高的拟人保真度（基于屏幕） | 最慢，LLM 成本最高 |

### 示例：Playwright web 任务

```bash
export LLM_API_KEY="${ANTHROPIC_API_KEY}"

uv run harbor run \
  -a persona-openhands-sdk \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/example-web-playwright_quote-choice
```

或者用仓库里已有的 recipe：

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-playwright-local.yaml
```

### 示例：browser-use web 任务

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-browser-use-local.yaml
```

模式详细对比、web 提交契约、以及如何编写新的 web 任务，见
[web-interaction.md](environment/web-interaction.md)。

<a id="persona-profile-and-default-sample"></a>
## persona 档案与默认样本

persona 通过 `agents[].kwargs.persona_path` 里的 YAML 路径实例化。推荐用于测试的冒烟档案是：

```
persona/datasets/matraix-persona-dev-sample/persona_0042.yaml
```

这份轻量档案不依赖任何外部数据，适合冒烟测试、演示和开发。

要做更大规模的研究，用 Hugging Face 上的
[公开 1M coreset](https://huggingface.co/datasets/MatrAIx2026/MatrAIx_Persona_1M_Public_Release)，
或仓库内的样本数据集 `persona/datasets/matraix-persona-dev-sample/`。

<a id="job-recipe-conventions"></a>
## job recipe 约定

所有 job recipe 都放在 `configs/jobs/` 下，遵循以下准则：

- 使用本仓库中确实存在的路径。
- persona 引用自仓库内的样本数据集，或者在 recipe 的 README 里说明外部数据依赖。
- 不要提交生成的 `jobs/` 输出；它们已被 gitignore。
- 把生成的或批量的 recipe 与手工精选的示例分开存放。

<a id="recipe-directories"></a>
### recipe 目录

- `example-job-recipe/` —— 基于 `application/tasks/` 和样本 persona 数据集的本地应用任务示例；包含无需 API key 的冒烟 recipe `harbor-smoke-local.yaml`。
- `application-task-job-recipe/` —— 由 Playground UI 启动和 `application/scripts/generate_application_job.py` 生成的应用 job recipe；多数文件被 gitignore，少量精选 fixture 入库。
- `persona-job-recipe/` —— 由 `persona/scripts/generate_persona_job.py` 生成的 persona job YAML（gitignore）。

<a id="example-recipes"></a>
### 示例 recipe

在仓库根目录运行任意示例 recipe：

```bash
uv run harbor run -c configs/jobs/example-job-recipe/<recipe>.yaml
```

示例 recipe 使用仓库内的样本 persona `persona/datasets/matraix-persona-dev-sample/persona_0042.yaml`。
**注意：** `appSim-example-survey-local.yaml` / `appSim-example-chat-local.yaml` 使用
Docker CLI harness（`persona-claude-code`）—— 它们**不是** Mode auto。日常的
survey/chat 请优先用 `generate_application_job.py --execution-mode auto`。

- `harbor-smoke-local.yaml` —— 无需 API key 的冒烟检查，使用通用 `hello-world` 任务和内置 `oracle` agent（推荐的快速检查）。
- `appSim-example-survey-local.yaml` —— Docker CLI 问卷冒烟（`force_docker` 风格）
- `appSim-example-chat-local.yaml` —— Docker CLI 对话冒烟
- `appSim-example-debug-local.yaml`
- `appSim-example-web-playwright-local.yaml`
- `appSim-example-web-browser-use-local.yaml`
- `appSim-example-web-cocoa-local.yaml`
- `appSim-example-web-linux-cua-local.yaml`
- `appSim-example-computer-use-linux-local.yaml`
- `appSim-example-computer-use-macos-local.yaml`
- `appSim-example-computer-use-ios-local.yaml`

部分 recipe 需要 API key、本地 Docker、use-computer、Apple 容器运行时支持，或者特定于浏览器/Cocoa 的任务镜像。

<a id="batch-job-generation"></a>
## 批量 job 生成

要一次性为多个 persona 或任务生成 job recipe，用 job 生成脚本：

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --model-name anthropic/claude-sonnet-4-6 \
  --persona-ids 0042,0100,0200
```

脚本会输出一份 YAML recipe 和用于运行它的 Matraix Playground 命令。recipe 会钉死
`agents[].model_name`，所以你可以直接编辑它，或者重新生成时传 `--model-name` 来换 persona LLM。

生成的 recipe 落在 `configs/jobs/application-task-job-recipe/`（见上文 [recipe 目录](#recipe-directories)）。

## 示例

### Mode auto 下的 survey / chat（推荐）

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --persona-ids 0042 \
  --model-name anthropic/claude-sonnet-4-6
# 按打印的 export + harbor run -c … 执行
```

### Web（browser-use）单行命令

```bash
export ANTHROPIC_API_KEY="sk-ant-..."

uv run harbor run \
  -a persona-browser-use \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/example-web-browser-use_laptop-choice
```

### 宿主机 auto 的 chatbot（生成 recipe 之后，或手动）

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
export OPENAI_API_KEY="sk-..."  # sidecar / SUT 需要时

uv run harbor run \
  -a persona-user-sim \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/chat_recai
```

### 强制 Docker CLI 跑问卷（可选）

```bash
export ANTHROPIC_API_KEY="sk-ant-..."

uv run harbor run \
  -a persona-claude-code \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/example-survey_product-feedback
```

### Computer-use 任务（macOS）

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
export USE_COMPUTER_API_KEY="..."

uv run harbor run \
  -a persona-computer-1 \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/example-computer-use-macos_calendar-reminder-handoff
```

或者用预配置的 recipe：

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-computer-use-macos-local.yaml
```

### 无需 API key（冒烟测试）

```bash
uv run harbor run -c configs/jobs/example-job-recipe/harbor-smoke-local.yaml
```

它使用 `oracle` 参考 agent（不是真的 LLM），适合在动用 API key 之前验证环境是否配好。

## 相关

- [手册](README.md) —— 文档首页
- [项目 README](../../../README.md) —— 安装与简要概览
- [快速上手](quickstart.md) —— 终端 → 批量 → Playground
- [Agents](environment/agents.md) —— agent、模型与 API key 对照表
- [Web 交互](environment/web-interaction.md) —— 浏览器模式与 web 契约

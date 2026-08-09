# 快速上手

从零开始，一步步跑通第一个多 persona 问卷任务，然后进入 **Playground** 交互式地玩任务。
不需要任何 Matraix Playground 使用经验。更多文档见 [MatrAIx 手册](README.md)。

**你在做的事：** 加载一份合成用户档案（persona），把这个用户放进一个产品场景
（问卷、对话、网页……），然后查看他们"说"了什么 —— 全程在可复现的沙箱里。

**耗时：** 第一次约 30–60 分钟（大部分时间花在 web/CUA 任务的 Docker 镜像构建上）。

---

## 你需要准备

| 前置条件 | 用途 |
|-------------|-----|
| **[Docker](https://docs.docker.com/get-docker/)** | web、CUA 以及部分冒烟 recipe 需要容器 |
| **uv** | Python + `harbor` CLI —— [第 2 步安装](#2-install-uv-clone-and-sync) |
| **Node.js 20+** | Playground 前端（可选，但推荐） |
| **Anthropic API key** | persona agent（第 6 步起）。没有的话[去申请一个](https://console.anthropic.com/) |
| **OpenAI API key** | 部分对话任务和备选 LLM 后端 |

本地运行用的 persona 池：`persona/datasets/matraix-persona-dev-sample/`（200 份档案；
冒烟用 persona 是 **`0042`**）。要做人群规模的评测，请导入公开的 **Persona 1M**
coreset —— [手册 § Persona 1M](README.md#3-persona-1m-optional) ·
[Persona 配置](persona/README.md#setup-and-usage)。

---

## 1. 安装 Docker 并确认可用

1. 安装 [Docker Desktop](https://docs.docker.com/get-docker/)（Linux 上装 Docker Engine）。
2. **启动 Docker**，等它显示 "running"。
3. 在终端里：

   ```bash
   docker run --rm hello-world
   ```

   应该看到 "Hello from Docker!"。如果失败，先把 Docker 修好再继续。

---

<a id="2-install-uv-clone-and-sync"></a>
## 2. 安装 uv、克隆仓库、同步依赖

**安装 [uv](https://docs.astral.sh/uv/)**：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

打开一个**新终端**（或按安装器提示执行 `source $HOME/.local/bin/env`）。检查：

```bash
uv --version
```

macOS 上也可以用 Homebrew：`brew install uv`。

**克隆仓库并安装依赖：**

```bash
git clone https://github.com/matraix-ai/matraix.git   # 或你自己的 fork
cd matraix
uv sync
```

检查 CLI：

```bash
uv run harbor --help
```

---

## 3. 冒烟测试（不需要 API key）

用上游的 **hello-world** 任务确认 Docker 和 Matraix Playground 正常
（走参考解，不调用 LLM）：

```bash
uv run harbor run -c configs/jobs/example-job-recipe/harbor-smoke-local.yaml
```

首次运行会构建 Docker 镜像（数分钟）。

**成功标志：** 命令无错误结束，并在 `jobs/harbor-smoke-local/` 下写出输出。

---

## 4. 设置 API key

**auto** 模式下的问卷 / 对话 / 大多数 web agent 会从你的 **shell** 读取供应商 key
（不会提交到 git）。Anthropic persona 模型：

```bash
export ANTHROPIC_API_KEY="sk-ant-..."   # 换成你自己的 key
```

对话任务的 **sidecar** 需要时还要设 `OPENAI_API_KEY`；Playwright
（`persona-openhands-sdk`）需要 `LLM_API_KEY="$ANTHROPIC_API_KEY"`。
macOS/iOS 的 computer-use 还需要 `USE_COMPUTER_API_KEY`。

想让 key 跨终端会话保留，把同样几行加进 `~/.zshrc` 或 `~/.bashrc`，然后开个新终端。

完整的 agent ↔ key 对照表：[choosing-an-agent.md](environment/agents.md)。

---

## 5. 看一眼 persona（可选，但推荐）

一个 **persona** 就是一份 YAML 档案 —— 人口统计、偏好、沟通风格等等。
agent 读取它，然后尝试**以这个人的身份**回答。

```bash
head -40 persona/datasets/matraix-persona-dev-sample/persona_0042.yaml
```

你会在命令行上以 `persona_path=...` 传这个文件路径。把 `persona_0042` 换成数据集里
任意 `persona_XXXX.yaml` 就能模拟另一个人。

---

## Matraix Playground 术语（Application 运行）

| 术语 | 在本指南中的含义 |
|------|----------------|
| **Task（任务）** | 场景本身 —— 例如 [example-survey_product-feedback](../../../application/tasks/example-survey_product-feedback/)（产品简介 + 问卷题目 + verifier）。所有 persona 跑同一个任务。 |
| **Trial（试次）** | 一次完整运行：**一个 persona** + **一个任务** → agent 行动 → verifier 打分。第 6 步就是单个试次。 |
| **Job（作业）** | 批处理容器：Matraix Playground 从一份 YAML 跑**很多试次**（第 7 步）。输出落在 `jobs/<job_name>/`，每个试次一个子目录。 |
| **Agent** | 模拟用户是怎么被驱动的 —— **auto** 模式下是 `persona-json-survey` / `persona-user-sim`（宿主机），或者 web/os-app 的 Docker agent。 |
| **Model（模型）** | 哪个 LLM 来扮演 persona —— 例如 `anthropic/claude-sonnet-4-6`。与 agent 框架无关。 |
| **Persona** | 用哪份合成用户档案 —— `persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml`。 |
| **Execution mode（执行模式）** | Playground 里的 **Mode** / `generate_application_job.py --execution-mode`。默认 **`auto`**。 |

**第 6 步 vs 第 7 步：** 第 6 步 = **单个 persona**（`--persona-ids`）。第 7 步 =
`generate_application_job.py` **采样 N 个 persona**（seed + 池）写进一份 job YAML，
然后你 `harbor run -c` 跑一次这个文件。

**终端 vs Playground：** 第 6–9 步走终端（适合 CI 和冒烟）。
[第 10 节](#10-playground-play-tasks-visually)走 Playground UI —— 同样的 Matraix Playground
契约，更适合探索轨迹和迭代新任务。

---

<a id="6-one-persona--cli-with-mode-auto-default"></a>
## 6. 单个 persona —— CLI，Mode **auto**（默认）

**四种应用类型都推荐走这条路。** 它与 Playground 的 **Mode → auto** 等价。

```bash
uv run python application/scripts/generate_application_job.py \
  --task <task_path> \
  --execution-mode auto \
  --persona-ids 0042 \
  --model-name anthropic/claude-sonnet-4-6
# 然后执行打印出来的 export 行，再：
# uv run harbor run -c configs/jobs/application-task-job-recipe/<generated>-auto-n1.yaml
```

| 类型 | auto 选中 | 运行在 | `--task` 示例 |
|------|------------|---------|------------------|
| **Survey** | `persona-json-survey` | **宿主机**（不构建任务镜像） | `application/tasks/example-survey_product-feedback` |
| **Chat** | `persona-user-sim` | **宿主机**（+ 脚本打印的 sidecar 环境变量） | `application/tasks/chat_meal-planning-nutrition` |
| **Web** | 按路径启发式（OpenHands / browser-use / Cocoa / computer-1） | **docker** | `…/example-web-playwright_quote-choice`、`…/example-web-browser-use_laptop-choice`、… |
| **OS-app** | `persona-computer-1` | Linux 走 **docker**；macOS/iOS 走 **use-computer** | `…/example-computer-use-linux_note-to-csv`、`…/example-computer-use-macos_calendar-reminder-handoff` |

auto 模式下的 web agent 选择（与 Playground 一致）：`*browser-use*` → `persona-browser-use`；
`*cocoa*` → `persona-cocoa`；`*cua*` / `*os-app*` / `*computer-use*` →
`persona-computer-1`；其余 → `persona-openhands-sdk`。

### Survey（auto）

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --persona-ids 0042

export ANTHROPIC_API_KEY="sk-ant-..."
export MATRIX_SURVEY_TASK_PATH=application/tasks/example-survey_product-feedback
uv run harbor run -c configs/jobs/application-task-job-recipe/example-survey-product-feedback-auto-n1.yaml
```

### Chat（auto）

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/chat_meal-planning-nutrition \
  --execution-mode auto \
  --persona-ids 0042

export ANTHROPIC_API_KEY="sk-ant-..."
# 用脚本打印出来的 MATRIX_CHATBOT_* export 行，然后：
uv run harbor run -c configs/jobs/application-task-job-recipe/<generated>-auto-n1.yaml
```

### Web / OS-app（auto 仍然用 Docker 或 use.computer）

```bash
# Playwright web
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-web-playwright_quote-choice \
  --execution-mode auto \
  --persona-ids 0042

export LLM_API_KEY="$ANTHROPIC_API_KEY"
uv run harbor run -c configs/jobs/application-task-job-recipe/example-web-playwright-quote-choice-auto-n1.yaml

# Linux computer-use（macOS/iOS 需要 USE_COMPUTER_API_KEY）
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-computer-use-linux_note-to-csv \
  --execution-mode auto \
  --persona-ids 0042
```

生成器总会打印出准确的 `export` 行和 recipe 路径。
脚本参考：[Job 生成脚本](application/README.md)。
agent / key 细节：[choosing-an-agent.md](environment/agents.md)。

**背后发生了什么**

1. 问卷/对话 **auto**：宿主机原生 agent（不构建应用镜像）。
2. web/os-app **auto**：Matraix Playground 首次会构建任务的 Docker 镜像
   （macOS/iOS 则启动 use.computer 沙箱）。
3. agent 读取 persona + 任务材料，写出 `/app/output/…`。
4. verifier 运行；Matraix Playground 在 `jobs/` 下写出一个试次。

**成功标志：** 命令无错误结束；你能看到 `jobs/` 下的路径。

### 可选：仓库里现成的 Docker recipe（`force_docker` 风格）

`configs/jobs/example-job-recipe/appSim-*-local.yaml` 下手写的 YAML 是
**冒烟 / Docker harness** 示例（问卷/对话常用 `persona-claude-code`）。
它们**不是** Mode auto。除非你确实想在 Docker 里跑 CLI harness，否则优先用上面的生成器：

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-survey-local.yaml
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-playwright-local.yaml
```

要让生成器强制用 Docker CLI agent：`--execution-mode force_docker`。

---

<a id="7-batch--sample-many-personas-job"></a>
## 7. 批量 —— 采样多个 persona（job）

和第 6 步同一个生成器；把 `--persona-ids` 换成 **`--sample-size N`**
（或者保留 strategy 过滤条件）。**survey、chat、web、os-app** 都适用 ——
auto 仍按同样规则选择宿主机还是 Docker。

**`generate_application_job.py`** 采样 persona，钉死 **agent**、**model** 和 **seed**，
在 `configs/jobs/application-task-job-recipe/` 下写出一份 **job YAML**
（除精选示例外均被 gitignore）。

批量 ≠ 并行：N 个 persona = N 个试次。改 YAML 里的 `n_concurrent_trials` 才能并行跑
（生成器通常写 `1`；Playground 默认更高）。

### 生成你自己的批量作业

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --sample-size 10 \
  --seed 42 \
  --dataset persona/datasets/matraix-persona-dev-sample
```

**Persona 1M 池**（先[导入公开 coreset](README.md#3-persona-1m-optional)）：

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --dataset persona/datasets/matraix-persona-1m \
  --sample-size 10 \
  --seed 42
```

**与 Playground 对齐的检索**（来源 / 维度过滤 / 任务 strategy / cohort）：

```bash
# 默认使用 <task>/persona_strategy.json（过滤 + 分层 + sampleSize）。
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto

# 显式过滤（语义与 Persona World Filters 一致）。
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --sample-size 6 \
  --sources wiki amazon \
  --filter age_bracket=25-34,35-44 \
  --filter economic_motivation=Cost-sensitive \
  --no-strategy
```

当你需要在某个 persona 字段上取得均衡代表性时，用**分层采样**：

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --sample-size 10 \
  --seed 42 \
  --stratify dimensions.age_bracket
```

| 参数 | 默认值 | 含义 |
|------|---------|---------|
| `--sample-size` | strategy / `1` | 采多少个 persona（= job 里有多少个试次） |
| `--persona-ids` | （无） | 显式指定 ID，跳过检索采样 |
| `--seed` | strategy / `42` | 随机种子 —— 同 seed + 同池 → 同一批 persona ID |
| `--dataset` | strategy / `matraix-persona-dev-sample` | persona 池（也支持 `matraix-persona-1m`） |
| `--sources` | strategy | 限定来源标签（`wiki`、`amazon`、…） |
| `--filter DIM=VAL` | strategy | 维度过滤；可重复；`a,b` 表示多值 |
| `--filters-json` | （无） | 维度过滤的 JSON 对象写法 |
| `--strategy` / `--no-strategy` | 自动加载任务文件 | 应用或跳过 `persona_strategy.json` |
| `--cohort-id` | strategy | 已保存的 Playground cohort |
| `--execution-mode` | `auto` | 与 Playground 一致；用 `force_docker` 强制在 Docker 中运行 |
| `--stratify` | strategy | 在某字段上做均衡，例如 `dimensions.age_bracket` |
| `--name` | （推导） | job 基础名 |

运行生成的 job（路径也写在 YAML 头部）：

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
export MATRIX_SURVEY_TASK_PATH=application/tasks/example-survey_product-feedback
uv run harbor run -c configs/jobs/application-task-job-recipe/example-survey-product-feedback-auto-n10.yaml
```

**这里的 job 意味着什么：** 一个**任务**、**N 个试次** —— 每个试次用 YAML 里不同的
`persona_path`。所有试次共享同一个 agent 和模型。

每个试次是一次 Matraix Playground 运行。改 YAML 里的 `n_concurrent_trials` 可以并行跑试次。

**成本提示：** 10 个试次 ≈ 10 次 LLM 调用。调试期间用 `--sample-size 3`。

---

## 8. 在磁盘上找到输出

job 跑完后：

```text
jobs/<job_name>/
├── result.json           # 汇总统计
├── job.log
└── <trial_name>/
    ├── results.json      # 奖励 / verifier 结果
    ├── persona_meta.json # 用了哪个 persona（persona agent 才有）
    └── artifacts/
        └── app/output/   # agent 提交的 JSON
```

打开提交的 JSON 就能读到那个模拟用户选了什么。

刷新批量报告：

```bash
uv run python application/scripts/report_job.py jobs/<job_name>
```

如果是**任务 PR**，还要在 Playground 的 **Runs** 里打开该 job，用 **Download PDF**
下载 persona-task 批量报告。把这份 UI 导出的 PDF 附到 PR 上 ——
不是服务端文本导出的 `…/report.pdf`。见
[tasks/README.md —— PR 批量证据](../../../application/tasks/README.md#pr-batch-evidence-required)。

---

## 9. 在 viewer 里浏览运行结果

```bash
uv run harbor view jobs --build
```

会打开一个本地 web UI，列出所有 job 和试次 —— 对话记录、artifact、verifier 日志。
用它可以并排对比不同 persona。

想不花 API 额度就探索的话，如果 `jobs/` 下有仓库自带的示例就直接浏览，
或者跑第 3 步那个不需要 key 的冒烟 recipe。

job recipe 结构：[configuration.md](configuration.md#job-recipe-conventions)。

---

<a id="10-playground-play-tasks-visually"></a>
## 10. Playground —— 可视化地玩任务

冒烟通过之后，用 **Playground** 挑任务、采样 persona、启动 Matraix Playground job、
实时查看轨迹 —— 不必每次手写 job YAML。

### 启动 UI

**终端 A —— API**

```bash
VENV=.venv bash application/playground/backend/run_dev.sh
```

**终端 B —— 前端（热重载）**

```bash
cd application/playground/frontend && npm ci && npm run dev
```

打开 **http://localhost:5173**（会把 `/api` 代理到 `:8765`）。

怪任务之前先看页脚的 **Preflight** 标记。绿色表示 key、Docker（如需要）和目录索引都就绪。

一体化方式（API 直接托管构建好的前端，不用 Vite）：

```bash
cd application/playground/frontend && npm ci && npm run build
cd ../../.. && application/playground/run_demo.sh
# → http://127.0.0.1:8765
```

更多细节：[docs/application/README.md § Playground App](application/README.md)、
[rest-api.md](application/playground-api.md)。

### 在 Playground 里

1. 打开 **Playground** 标签页。
2. 切换任务类型：**Survey** · **Chat** · **Web** · **OS app**。
3. 选一张任务卡片；在右侧面板读 instruction/context。
4. 采样 persona —— **Quick pick**（`0042` 是默认冒烟 id）、**Random** 或 **Stratified**。
5. 保持 **Mode → auto**（默认），点 **Run eval**。
6. 观察实时进度；打开某个试次的 debrief 查看轨迹、评分卡和 verifier 输出。
7. 顶栏的 **Runs** 可以重新打开历史 job。

| 任务类型 | 首次运行注意事项 |
|-----------|-----------------|
| Survey | 快 —— 宿主机 auto 模式，不构建任务镜像 |
| Chat | 宿主机 auto；如果任务卡片显示 sidecar 未启动，打开 **Start sidecar** |
| Web | 首次运行会构建 Docker 镜像；选与任务技术栈匹配的 web agent 驱动 |
| OS app | 视平台走 Docker 或 use.computer |

Playground 启动的 Matraix Playground job 与
`generate_application_job.py --execution-mode auto` 完全相同。
对话相关的环境变量（`MATRIX_CHATBOT_*`）由 UI 自动注入。

### 把新任务注册进 Playground

新任务必须先被索引才会出现在任务选择器里。见
[task-guide.md § Playground 注册](application/task-guide.md#playground-registration)。

---

## 11. 创建一个新的 application 任务

### 1. 理解任务结构

读 [task-guide.md](application/task-guide.md) —— `task.toml`、`instruction.md`、`input/`、
`environment/task-environments/application/` 下的共享运行时、`tests/`。

### 2. 看看其他场景类型

Survey 只是其中一种**形态**。对话、web 和 computer-use 使用不同的运行时和 agent ——
在 Mode **auto** 下由生成器自动选择
（[choosing-an-agent.md](environment/agents.md)）。

浏览 [task-guide.md § 参考场景](application/task-guide.md#reference-scenarios)里的示例表，
用建议的 agent 跑任意一个示例，然后用 Playground 或 `harbor view` 检查结果。

Web 技术栈选择：[web-interaction.md](environment/web-interaction.md)。

### 3. 搭建新任务骨架

复制最接近的**示例**任务，把副本放到 **`application/tasks/<your-task-name>`**：

```bash
# survey
cp -R application/tasks/example-survey_product-feedback application/tasks/<your-task-name>

# chat（REST API sidecar）—— persona 通过 HTTP /v1/messages 对话
cp -R application/tasks/example-chat-api_support_chatbot application/tasks/<your-task-name>

# chat（MCP sidecar）—— persona 直接调用 MCP chat 工具
cp -R application/tasks/example-chat-mcp_support_chatbot application/tasks/<your-task-name>

# 正式 benchmark 任务请改名为 survey_* / chat_<sut>（见 tasks/README.md）。
# 在内部 MCP 数据层之上做 HTTP 适配的仍然用 chatbot-api-sidecar_*
#（例：chat_openbb-corporate-action-honesty → chatbot-api-sidecar_openbb）。

# web —— 从 example-web-* 中选一种技术栈（见 web-interaction.md）
cp -R application/tasks/example-web-playwright_quote-choice application/tasks/<your-task-name>

# computer-use（macOS / iOS / Linux —— 复制对应的示例）
cp -R application/tasks/example-computer-use-macos_calendar-reminder-handoff application/tasks/<your-task-name>
```

### 4. 编辑任务

1. **`task.toml`** —— 元数据（`type`、`domain`、`tags`）、超时、`[environment].definition`。
2. **`instruction.md`** —— 场景说明和 `/app/output/` 的格式要求（**只面向 persona** —— 不出现 agent 名称）。
3. **`input/`** —— 上下文、schema、问卷（survey）、chatbot 配置（chat）。
4. **`tests/`** —— verifier；用于指标的轨迹 / 提交字段。
5. **`reporting.json`** —— 批量报告策略。

运行时 Dockerfile 放在 `environment/task-environments/application/`
（执行模型匹配时优先用 `shared-*`）。

### 5. 用单个 persona 冒烟（终端）

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/<your-task-name> \
  --execution-mode auto \
  --persona-ids 0042
# 执行打印出来的 harbor 命令 + export
```

按你的形态从 [choosing-an-agent.md](environment/agents.md) 里挑 agent。

### 6. 在 Playground 里迭代

注册任务（[task-guide.md](application/task-guide.md)），重启后端，
先用 Quick pick 的 persona 玩一玩，再放大采样规模。

### 7. 批量 persona

与[第 7 步](#7-batch--sample-many-personas-job)相同，换成你的任务路径。

### 8. 查看输出

Playground 的 **Runs** 标签页，或者：

```bash
uv run harbor view jobs/<job_name> --build
```

完整任务检查清单：[tasks/README.md](../../../application/tasks/README.md)。

---

## 速查表

| 目标 | 工具 | 输出 |
|------|------|--------|
| 可视化探索 / 调试 | Playground（Mode **auto**） | `jobs/` |
| 四种类型任意一种（终端，单个或批量） | `generate_application_job.py --execution-mode auto` + `harbor run -c` | `jobs/<job_name>/` |
| 只验证 Docker/Matraix Playground | `harbor-smoke-local.yaml` | 冒烟任务镜像 |
| Docker CLI harness（survey/chat） | `--execution-mode force_docker` 或 `appSim-*-local.yaml` | Docker 试次 |
| 浏览轨迹 | `harbor view` 或 Playground **Runs** | 本地 viewer |
| 新场景 | 复制 `example-*` + 注册到 Playground | `application/tasks/<name>/` |

---

## 相关文档

| 文档 | 用途 |
|-----|---------|
| [task-guide.md](application/task-guide.md) | 任务目录结构与参考场景 |
| [web-interaction.md](environment/web-interaction.md) | Playwright vs browser-use vs Cocoa vs CUA |
| [choosing-an-agent.md](environment/agents.md) | agent ↔ 形态映射与 API key |
| [tasks/README.md](../../../application/tasks/README.md) | 任务编写检查清单与报告 |
| [docs/application/README.md § Job 生成脚本](application/README.md) | job 生成器与报告脚本 |
| [unified-runtime.md](environment/runtime.md) | Matraix Playground vs 远程执行平面 |

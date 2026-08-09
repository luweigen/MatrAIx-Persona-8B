# Application 任务结构

一个 Playground application 任务就是 `application/tasks/` 下的一个 Matraix Playground 任务目录。
按你的形态（survey、chat、web、computer-use）复制最接近的 `example-*` 任务到
`application/tasks/<your-task-name>/`，然后改写下面这些部分。

## 目录结构

```text
application/tasks/example-survey_product-feedback/
├── task.toml           # Matraix Playground 配置（超时、元数据、artifact 路径）
├── instruction.md      # agent 该做什么（场景 + 输出格式）
├── input/              # 任务自有内容（问卷、对话、web 文档）
│   ├── context.md
│   ├── questionnaire.yaml    # survey（askRationale / askConfidence）
│   ├── self_report_schema.yaml  # chatbot / web / os-app（放在 input/ 下）
│   └── chatbot.yaml          # chat（放在 input/ 下）
├── tests/              # verifier —— agent 之后运行；给输出 / 轨迹打分
│   ├── test.sh
│   └── test_*.py       # 可选辅助
├── reporting.json      # 批量报告策略（contextRules、judge 指令）
├── persona_strategy.json  # 目标 cohort + Playground 采样默认值
├── solution/           # 可选 —— 供 CI 冒烟用的参考解
└── README.md           # 可选说明（冒烟命令、建议 agent）
```

**运行时构建上下文**单独放在 `environment/task-environments/application/` 下 ——
不在任务目录内。Matraix Playground 会把 `task.toml` 里的 `[environment].definition`
解析到那边的某个目录。

survey 任务复用 `shared-survey-form`；web agent 技术栈复用 `shared-web-*`，
任务自托管站点可通过 `[environment].local_compose` 搭配可选的 `web-sidecar_<sut>`；
chat 任务同样复用 `shared-chat-persona`，可选搭配
`chatbot-api-sidecar_*` / `chatbot-mcp-sidecar_*`（或在 `chatbot.yaml` 里填外部 URL）。
macOS/iOS 的 os-app 任务复用 `shared-os-app-mac-ios`（use.computer 桩，不用 Docker）；
Linux 桌面 computer-use 沿用 `shared-os-app-linux`。
只有当 agent 镜像本身确实是全新的时候，才创建任务专属环境。

survey 任务**不要**创建 `application/tasks/<your-task>/environment/`。
Matraix Playground 会把任务本地的 `environment/` 当作完整运行时，
这会遮蔽共享的 survey 运行时，而不是扩展它。

## 各文件说明

### `task.toml`

Matraix Playground 从这里读取**超时**、**CPU/内存**、**元数据**（`type`、`domain`、`tags`），
以及运行后**要收集哪些路径**：

```toml
artifacts = ["/app/output"]
```

survey/chat/web 的 Docker 任务通常声明 `/app/output`。computer-use 任务可能使用
`/tmp/matraix-.../` 下的路径 —— 参照最接近的 `example-computer-use-*` 任务。

真实网页任务还需要：

```toml
[environment]
network_mode = "public"

[agent]
network_mode = "public"
```

### `instruction.md`

**场景**：agent 看到什么产品或界面、要产出什么、写到哪里（`/app/output/...`）。

persona 特质**不**写在这里 —— 它们在运行时从 `persona_path` 来。

agent 名称、Playground 标签和操作者配置提示也**不**属于这里。
把这些放进任务的 `README.md`，写在 **Suggested setup（非强制）** 之下。

### `input/`

agent 会读取的任务自有材料：

- **Survey：** `context.md`、`questionnaire.yaml`（`askRationale` / `askConfidence`）
- **Chat：** `context.md`、`protocol.md`、`chatbot.yaml`、`self_report_schema.yaml`
  （都在 `input/` 下）
- **Web / OS-app：** `context.md`（可选）、`input/` 下的 `self_report_schema.yaml`；
  优先做轨迹/状态验证（可选的提交 schema 直接写在 `instruction.md` 里）

这些文件由共享运行时复制或挂载进 `/app/input/`。

### `tests/`

Matraix Playground 在 agent 完成**之后**运行的脚本：

- **`test.sh`** —— 入口；通常调用 pytest，并把 `reward` 写到 `/logs/verifier/reward.txt`。
- **`test_*.py`** —— 检查提交的 JSON/schema，也可以检查**轨迹**字段
  （`/logs/agent/` 下的日志、artifact、对话记录）。

设计测试时要围绕你需要**打分**的东西，以及之后想放进**报告**的东西。
verifier 把结构化事实抽取到 `verifier/structured_output.json`；
报告语义属于 `reporting.json`。

### `reporting.json`

每个任务都应该在这里定义批量报告策略（哪怕很简单）：

```json
{
  "schemaVersion": "1.0",
  "contextRules": []
}
```

见 [tasks/README.md](../../../../application/tasks/README.md) 和
[task-spec/](../../../../application/task-spec/) 下的任务规范。

### `persona_strategy.json`

目标 cohort 和 Playground 采样默认值（模式、`dimensionFilters` 和/或 `cohortId`、
可选的 `sampleSize`）。其他字段可以用默认值。

仓库内的 `matraix-persona-dev-sample` 池只有约 200 个 persona —— 过窄的过滤条件经常会不够用。
要获得真实覆盖，请从 `persona/datasets/matraix-persona-1m` 采样、放宽过滤条件，
或使用已保存的 cohort。
见 [Ensuring pool coverage](../../../../application/task-spec/docs/authoring-bundle.md#ensuring-pool-coverage)。

## 约定

| 容器内路径 | 用途 |
|-------------------|---------|
| `/app/input/` | 任务材料（由共享运行时从任务的 `input/` 提供） |
| `/app/output/` | agent 的提交（收集到宿主机 `jobs/.../artifacts/`） |
| `/logs/agent/` | agent 轨迹 / CLI 日志 |

## 示例 —— 该复制哪个

| 形态 | 从这里复制 |
|------|-----------|
| survey | `application/tasks/example-survey_product-feedback/` |
| chat（REST） | `application/tasks/example-chat-api_support_chatbot/` |
| chat（MCP） | `application/tasks/example-chat-mcp_support_chatbot/` |
| chat（推荐 / 真实 SUT 样例） | `application/tasks/chat_recai/`（还有 `chat_openbb`、`chat_multi-agent-medical-assistant`） |
| web（Playwright） | `application/tasks/example-web-playwright_quote-choice/` |
| web（browser-use） | `application/tasks/example-web-browser-use_laptop-choice/` |
| web（Cocoa） | `application/tasks/example-web-cocoa_plan-choice/` |
| web（CUA） | `application/tasks/example-web-cua_bookshop-choice/` |
| computer-use | `application/tasks/example-computer-use-macos_calendar-reminder-handoff/`（macOS / iOS / Linux） |

agent 的选择取决于形态 —— [agents.md](../environment/agents.md)。
web 技术栈细节 —— [web-interaction.md](../environment/web-interaction.md)。

<a id="reference-scenarios"></a>
## 参考场景

| 形态 | 路径 | auto agent（默认） |
|------|------|----------------------|
| survey | `application/tasks/example-survey_product-feedback/` | `persona-json-survey`（宿主机） |
| chat（API） | `application/tasks/example-chat-api_support_chatbot/` | `persona-user-sim`（宿主机） |
| chat（MCP） | `application/tasks/example-chat-mcp_support_chatbot/` | `persona-user-sim`（宿主机） |
| chat（推荐） | `application/tasks/chat_recai/` | `persona-user-sim`（宿主机） |
| chat（OpenBB / MCP 数据之上的 HTTP） | `application/tasks/chat_openbb/` | `persona-user-sim`（宿主机） |
| chat（医疗） | `application/tasks/chat_multi-agent-medical-assistant/` | `persona-user-sim`（宿主机） |
| web（Playwright） | `application/tasks/example-web-playwright_quote-choice/` | `persona-openhands-sdk` |
| web（browser-use） | `application/tasks/example-web-browser-use_laptop-choice/` | `persona-browser-use` |
| web（Cocoa） | `application/tasks/example-web-cocoa_plan-choice/` | `persona-cocoa` |
| web（CUA） | `application/tasks/example-web-cua_bookshop-choice/` | `persona-computer-1`（Docker Linux） |
| computer-use（macOS） | `application/tasks/example-computer-use-macos_calendar-reminder-handoff/` | `persona-computer-1` |
| computer-use（iOS） | `application/tasks/example-computer-use-ios_photo-access-review/` | `persona-computer-1` |
| computer-use（Linux） | `application/tasks/example-computer-use-linux_note-to-csv/` | `persona-computer-1` |

真实的应用问卷任务（`survey_*`）与参考示例采用相同结构；
只有 **`example-survey_product-feedback`** 是用来复制的参考。
真实的应用 chatbot 任务（`chat_*`）与 `example-chat-*` 结构相同；
目录按被测系统（SUT）命名，并根据面向 persona 的协议在
`chatbot-api-sidecar_*` 和 `chatbot-mcp-sidecar_*` 之间选择
（见 [tasks/README.md](../../../../application/tasks/README.md)）。

<a id="playground-registration"></a>
## Playground 注册

任务只有被索引后才会出现在 Playground 里。搭好骨架后，往这个文件加一条：

`application/playground/backend/service/playground_task_registry.py`

```python
"<your-task-folder>": PlaygroundTaskEntry(application_type="survey"),  # 或 chatbot / web / os-app
```

**web 任务**还需要 `site_name`、`site_url`、`output_artifact` 和 `submission_profile`
（从最接近的 `example-web-*` 条目复制字段）。

**survey 任务**还需要在
`packages/playground/src/playground/survey_task_content.py` 里加一条问卷 id 映射：

```python
SURVEY_TASK_FOLDER_BY_QUESTIONNAIRE_ID = {
    ...
    "<questionnaire_id>": "<your-task-folder>",
}
```

问卷 id 必须与 `input/questionnaire.yaml` 里的 `id` 一致。

改完注册表后重启 Playground 后端。

## Job recipe

| 配置路径 | 用途 |
|-------------|-----|
| [`configs/jobs/example-job-recipe/`](../../../../configs/jobs/example-job-recipe/) | 手写的冒烟作业（`appSim-*`，1 个 persona） |
| [`configs/jobs/application-task-job-recipe/`](../../../../configs/jobs/application-task-job-recipe/) | 由 `generate_application_job.py` 或 Playground 生成的多 persona 运行 |

**冒烟** —— 优先用 Mode **auto**
（[quickstart §6](../quickstart.md#6-one-persona--cli-with-mode-auto-default)）。
下面这些入库的 Docker recipe 是可选的 harness 冒烟（`force_docker` 风格）：

```bash
# Matraix Playground hello-world（不需要 API key）
uv run harbor run -c configs/jobs/example-job-recipe/harbor-smoke-local.yaml

# Docker 问卷 harness（不是 Mode auto）
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-survey-local.yaml

# web 示例
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-playwright-local.yaml
```

完整列表：[`docs/configuration.md`](../configuration.md#example-recipes)。

**多 persona 批量：** [quickstart.md §7](../quickstart.md#7-batch--sample-many-personas-job)。

## 相关

- [quickstart.md](../quickstart.md) —— 从安装一路到在 Playground 里玩
- [web-interaction.md](../environment/web-interaction.md) —— 真实网页模式
- [agents.md](../environment/agents.md) —— agent 与 API key
- [task-spec/](../../../../application/task-spec/) —— 共享的指标与 artifact 契约

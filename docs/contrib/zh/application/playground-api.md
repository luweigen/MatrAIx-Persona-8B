# Playground REST API

本文档描述由 `backend.api.app:app` 暴露的 Playground HTTP API。
所有应用端点都挂载在 `/api` 下。

后端运行时，`/docs` 还提供交互式 OpenAPI 文档。

## 约定

- JSON 使用 camelCase 字段名。
- 本地开发环境下 API 不要求认证。
- 长耗时任务通过 `POST /api/harbor/jobs` 启动。客户端轮询
  `GET /api/harbor/jobs/{job_name}`，直到 `launch.status` 变为 `completed` 或 `failed`。
- 常见的 Matraix Playground 启动状态有 `queued`、`running`、`completed`、`failed`。
- 请求格式错误或校验失败时 FastAPI 可能返回 `422`。
- 对未知的 job、trial、persona、cohort、截图、录屏或任务，应用处理器返回 `404`。

## 运行时边界

Playground 通过 Matraix Playground 批量作业启动评测。Playground 和
`POST /api/harbor/jobs` 共享 `jobs/` 下同一套产物布局。

执行可以留在 API 主机上，也可以派发给 Remote Runner worker：

```bash
MATRIX_EXECUTION_PLANE=harbor    # 默认 —— 本地 harbor run
MATRIX_EXECUTION_PLANE=remote    # HTTP 派发给 Remote Runner
REMOTE_RUNNER_API_URL=http://127.0.0.1:9100
REMOTE_RUNNER_API_KEY=...        # worker API 的可选 bearer token
```

不论用哪个平面，survey、chatbot、web 和 os-app 作业共享同一套 API。
worker 配置和远程 payload 字段见 [unified-runtime.md](../environment/runtime.md)。

可选的按请求覆盖：在 `POST /api/harbor/jobs` 上传 `"plane": "harbor"` 或 `"plane": "remote"`。

## 端点索引

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/health` | 后端存活检查。 |
| `GET` | `/api/preflight` | 环境与资源就绪检查。 |
| `GET` | `/api/chatbot-sidecars` | 列出对话 sidecar 状态。 |
| `POST` | `/api/chatbot-sidecars/{application_id}/start` | 启动某个对话 sidecar。 |
| `GET` | `/api/config/options` | 可编辑的配置项、默认值和运行时信息。 |
| `GET` | `/api/playground/personas` | 列出 persona 档案（可搜索）。 |
| `GET` | `/api/playground/personas/{persona_id}` | 读取一份完整 persona 档案。 |
| `GET` | `/api/harbor/jobs` | 列出 Matraix Playground 批量作业。 |
| `POST` | `/api/harbor/jobs` | 启动一个 Matraix Playground 批量作业。 |
| `GET` | `/api/harbor/jobs/{job_name}` | 读取单个作业详情视图。 |
| `DELETE` | `/api/harbor/jobs/{job_name}` | 删除一个作业及其产物。 |
| `GET` | `/api/harbor/jobs/{job_name}/aggregation` | 读取刷新后的作业聚合 JSON。 |
| `GET` | `/api/harbor/jobs/{job_name}/live` | 供 Playground 使用的作业/试次实时进度。 |
| `GET` | `/api/harbor/jobs/{job_name}/trials/{trial_name}/events` | 增量的试次事件流。 |
| `GET` | `/api/harbor/jobs/{job_name}/trials/{trial_name}/debrief` | 单个试次的运行后 debrief。 |
| `GET` | `/api/harbor/jobs/{job_name}/trials/{trial_name}/instruction` | 单个试次面向 persona 的指令。 |
| `GET` | `/api/harbor/jobs/{job_name}/trials/{trial_name}/trace` | 单个试次的 web trace 数据。 |
| `GET` | `/api/harbor/jobs/{job_name}/trials/{trial_name}/screenshots/{filename}` | 获取一张 web trace 截图。 |
| `GET` | `/api/harbor/jobs/{job_name}/trials/{trial_name}/recording` | 获取一段 os-app 屏幕录像。 |
| `GET` | `/api/persona-pool/catalog` | persona 池的维度目录。 |
| `POST` | `/api/persona-pool/sample` | 从池中采样 persona。 |
| `GET` | `/api/persona-pool/personas` | 列出池中的 persona 卡片。 |
| `GET` | `/api/persona-pool/personas/{persona_id}` | 读取池中某个 persona 的卡片/详情。 |
| `GET` | `/api/persona-pool/cohorts` | 列出已保存的 persona cohort。 |
| `POST` | `/api/persona-pool/cohorts` | 保存一个 persona cohort。 |
| `GET` | `/api/persona-pool/cohorts/{cohort_id}` | 读取一个已保存的 cohort。 |
| `GET` | `/api/tasks/detail` | 供 Playground 配置用的任务详情（`taskPath` 查询参数）。 |
| `GET` | `/api/survey-eval/instruments` | 列出由任务提供的问卷。 |
| `GET` | `/api/survey-eval/harbor-tasks` | 列出供 Playground 使用的 survey Harbor 任务。 |
| `GET` | `/api/chatbot-eval/tasks` | 列出供 Playground 使用的 chatbot Harbor 任务。 |
| `GET` | `/api/web-eval/tasks` | 列出供 Playground 使用的 web Harbor 任务。 |
| `GET` | `/api/os-app-eval/tasks` | 列出供 Playground 使用的 os-app Harbor 任务。 |

## 健康检查

### `GET /api/health`

返回进程存活状态。

```json
{
  "status": "ok"
}
```

### `GET /api/preflight`

返回面向用户的就绪检查：凭据、目录索引、可选 sidecar 和评测界面。

```json
{
  "ready": true,
  "checks": [
    {
      "group": "Core",
      "name": "OpenAI credentials",
      "ok": true,
      "detail": "Configured.",
      "optional": false
    }
  ]
}
```

`ready` 会忽略标记为 `optional` 的检查项。

### `GET /api/chatbot-sidecars`

返回受支持对话应用的 sidecar 容器状态。

### `POST /api/chatbot-sidecars/{application_id}/start`

当某个受支持的 `application_id` 的 sidecar 尚未运行时启动它。
未知 application id 返回 `404`。

## 配置

### `GET /api/config/options`

返回可用的配置项、规范默认值，以及 Playground 使用的固定运行时环境元数据。

## Persona

### `GET /api/playground/personas`

查询参数：

- `q` —— 可选的子串搜索
- `limit` —— 可选的结果数量上限
- `domain` —— 为向后兼容而保留；不会返回领域相关的简介

### `GET /api/playground/personas/{persona_id}`

返回完整的 persona 记录（`id`、`name`、`source`、`context`）。

## Matraix Playground 批量作业

Matraix Playground 作业是权威的启动路径。产物写在 `jobs/{job_name}/` 下。

### `GET /api/harbor/jobs`

返回作业摘要列表（`jobName`、试次计数、状态、时间戳）。

### `POST /api/harbor/jobs`

从一个应用任务启动多试次的 Matraix Playground 作业。

请求体：

```json
{
  "taskPath": "application/tasks/example-survey_product-feedback",
  "sampleSize": 3,
  "seed": 42,
  "personaPool": "persona/datasets/matraix-persona-dev-sample",
  "personaIds": ["0042"],
  "mode": "auto",
  "plane": "harbor",
  "personaModel": "anthropic/claude-haiku-4-5",
  "nConcurrentTrials": 2
}
```

常用可选字段：

| 字段 | 用途 |
|---|---|
| `agentName` | 覆盖解析出来的 Matraix Playground agent |
| `jobName` | 显式的作业基础名；省略时默认为 `pg-{task_slug}-{8 位十六进制}` |
| `cohortId` | 从已保存的 persona cohort 启动 |
| `personaSources` / `personaFilters` | 池采样过滤条件 |
| `chatDomain`、`chatApplicationId`、`chatApplicationContext`、`chatMaxTurns` | chatbot / user-sim 任务 |
| `osAppSubmissionProfile`、`osAppBackend` | os-app / CUA 任务 |

`mode` 必须是 `auto`、`force_docker` 或 `smoke` 之一。
`plane` 必须是 `harbor` 或 `remote`。

响应：

```json
{
  "jobName": "pg-example-survey-product-feedback-abc123",
  "configPath": "configs/jobs/application-task-job-recipe/pg-example-survey-product-feedback-abc123.yaml",
  "jobsDir": "jobs",
  "agentName": "persona-json-survey",
  "taskType": "survey",
  "trialProfile": "json_survey",
  "mode": "auto",
  "plane": "harbor"
}
```

轮询 `GET /api/harbor/jobs/{job_name}`，直到 `launch.status` 到达终态。

### `GET /api/harbor/jobs/{job_name}`

返回作业详情视图：启动元数据、生成的配置路径、试次列表，
以及（如有）每个试次的结果摘要。

### `DELETE /api/harbor/jobs/{job_name}`

删除作业目录，以及生成的配置（如存在）。

### `GET /api/harbor/jobs/{job_name}/aggregation`

返回 `jobs/{job_name}/aggregation.json`，必要时先刷新。

### `GET /api/harbor/jobs/{job_name}/live`

返回供 Playground 使用的实时进度：启动状态、试次阶段和基础 persona 标签。

### 试次检查路由

| 路由 | 用途 |
|---|---|
| `GET .../trials/{trial_name}/events?after=0` | 增量事件流 |
| `GET .../trials/{trial_name}/debrief` | 结构化的运行后 debrief |
| `GET .../trials/{trial_name}/instruction` | 面向 persona 的指令文本 |
| `GET .../trials/{trial_name}/trace` | web 轨迹 / trace JSON |
| `GET .../trials/{trial_name}/screenshots/{filename}` | 二进制截图 |
| `GET .../trials/{trial_name}/recording` | 二进制屏幕录像（mp4） |

## Persona 池

供 Playground 配置侧栏做采样和 cohort 管理使用。

### `GET /api/persona-pool/catalog?pool=...`

返回某个 persona 池的维度元数据。

### `POST /api/persona-pool/sample`

从池中采样 persona，支持可选的过滤和分层。

### `GET /api/persona-pool/personas`

列出 persona 卡片。支持 `limit`、`offset`、`seed`、`personaIds`、`detail` 和 `all`。

### `GET /api/persona-pool/personas/{persona_id}?pool=...`

从指定池返回某个 persona 的卡片或详情记录。

### `GET /api/persona-pool/cohorts`

列出已保存的 cohort。

### `POST /api/persona-pool/cohorts`

从显式的 persona id 或采样/过滤后的选择保存一个 cohort。

### `GET /api/persona-pool/cohorts/{cohort_id}`

返回一个已保存的 cohort 定义。

## 任务目录

供 Playground 任务选择器使用的只读目录。每个路由返回一个 `tasks` 数组，
包含任务元数据，以及（如有）可选的 profile markdown。

| 路由 | 界面 |
|---|---|
| `GET /api/tasks/detail?taskPath=...` | 单个任务详情记录（包含来自 `persona_strategy.json` 的 `personaStrategy`） |
| `GET /api/survey-eval/instruments` | 问卷 |
| `GET /api/survey-eval/harbor-tasks` | survey 类 Matraix Playground 任务 |
| `GET /api/chatbot-eval/tasks` | chatbot 类 Matraix Playground 任务 |
| `GET /api/web-eval/tasks` | web 类 Matraix Playground 任务 |
| `GET /api/os-app-eval/tasks` | os-app 类 Matraix Playground 任务 |

## 相关文档

- [unified-runtime.md](../environment/runtime.md) —— Matraix Playground vs 远程执行平面
- [quickstart.md](../quickstart.md) —— 终端冒烟与 Playground 配置
- OpenAPI `/docs` —— 由 `backend/api/schemas.py` 中的 FastAPI 模型生成

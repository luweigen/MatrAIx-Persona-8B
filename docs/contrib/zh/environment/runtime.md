# Playground 运行时手册

Playground 通过 **Matraix Playground 批量作业**启动评测。Playground 和
`POST /api/harbor/jobs` 始终使用 `jobs/` 下同一套产物布局。

## 执行平面

| 平面 | 含义 |
|-------|---------|
| `harbor`（默认） | API 机器或本地开发环境直接跑 `harbor run` |
| `remote` | API 把 `taskType=harbor_job` 派发给一个 **Remote Runner** HTTP worker |

配置默认平面：

```bash
export MATRIX_EXECUTION_PLANE=harbor   # 或 remote
```

可选的按请求覆盖：在 `POST /api/harbor/jobs` 上传 `"plane": "harbor"` 或 `"plane": "remote"`。

## 方案 A：本地 Matraix Playground（默认）

**终端 A —— API**

```bash
bash application/playground/backend/run_dev.sh
```

**终端 B —— 前端**

```bash
cd application/playground/frontend && npm run dev
```

打开 http://localhost:5173，用 **Mode → auto** 启动。

## 方案 B：Remote Runner worker

当 API 不应在本地执行 `harbor run` 时使用这个方案。

**终端 A —— Remote Runner**

```bash
PYTHONPATH=.:environment/runtime:packages/playground/src:application/playground:src \
  uvicorn playground.remote_runner.server:app \
  --host 127.0.0.1 --port 9100
```

**终端 B —— Playground API**

```bash
export REMOTE_RUNNER_API_URL=http://127.0.0.1:9100
export MATRIX_EXECUTION_PLANE=remote
bash application/playground/backend/run_dev.sh
```

worker 必须能访问同一份仓库检出（任务、persona、`jobs/` 输出目录）。
生产部署通常会挂载一个共享的 `jobs/` 路径，或者在每次运行后同步产物。

### Remote Runner API

- `GET /health`
- `POST /v1/runs`，body 为 `{"taskType": "harbor_job", "payload": {...}}`
- `GET /v1/runs/{id}`
- `GET /v1/runs/{id}/artifacts/{name}`

`harbor_job` 的主要 payload 字段：

- `jobName`
- `configYaml` —— 生成的 Matraix Playground 作业 recipe
- `repoRoot`
- `jobsDir`
- `env` —— 只包含可选的 `PYTHONPATH` 加上 `MATRIX_*` 任务导出变量（不含 API key）

API key 和其他机密必须配置在 **worker** 进程上，而不是从 Playground API 主机发过去。

可选的、仅用于开发的 `taskType=web` 在未设置 `REMOTE_RUNNER_WEB_COMMAND` 时返回确定性的 mock。

## 环境变量

| 变量 | 用途 |
|----------|---------|
| `MATRIX_EXECUTION_PLANE` | 默认 `harbor` 或 `remote` |
| `REMOTE_RUNNER_API_URL` | remote runner 基础 URL（`remote` 时必需） |
| `REMOTE_RUNNER_API_KEY` | 可选的 bearer token |
| `REMOTE_RUNNER_INLINE` | 在 API 进程内联跑作业（测试用） |
| `REMOTE_RUNNER_HARBOR_COMMAND` | 覆盖 worker 上的 `harbor` CLI 命令 |

## 任务类型

Matraix Playground 按任务的 `metadata.type` 解析执行方式：

- `survey` / `chatbot` → `auto` 模式下的宿主机原生 agent
- `web` / `os-app` → docker 或 `use-computer` 后端

终端下 `harbor run` 的示例见 [quickstart.md](../quickstart.md)。

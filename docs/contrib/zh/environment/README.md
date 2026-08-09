# Environment

本页介绍仿真是怎么运行起来的 —— Matraix Playground 作业、试次执行、persona agent、
共享任务环境，以及可选的远程 worker。

---

## 工作原理

MatrAIx 把**要仿真什么**（persona 档案与任务场景）和**怎么执行**（运行时与 agent）分开：

```text
  persona/datasets/          application/tasks/           environment/
  (YAML profiles)            (scenario + verifier)        (runtime + agents)
        │                            │                            │
        └──────── persona_path ──────┴──── task path ─────────────┘
                                     │
                              Matraix Playground job YAML
                                     │
                         trial → agent → artifacts
                                     │
                              jobs/<job_name>/
```

| 层 | 路径 | 职责 |
|-------|------|------------------|
| persona 输入 | `persona/datasets/matraix-persona-dev-sample/` | 模拟用户是*谁* |
| 任务定义 | `application/tasks/<name>/` | 他们*做什么*（`instruction.md`、verifier、`reporting.json`） |
| 任务环境 | `environment/task-environments/application/` | Docker 镜像、sidecar、浏览器栈 |
| 运行时 | `environment/runtime/harbor/` | 作业/试次循环，各后端（host、docker、use-computer、…） |
| Agent | `environment/agents/matraix/agents/` | `persona-claude-code`、`persona-browser-use`、`persona-computer-1`、… |
| Job recipe | `configs/jobs/` | 多试次批量、并发、agent/模型默认值 |
| 输出 | `jobs/` | 每试次产物、verifier 结果、可选的聚合 |

任务目录定义场景；Matraix Playground + agent 执行它们。persona 数据是被**引用**的
（`persona_path=…`），绝不复制进任务目录。

---

## 执行入口

同一套 Matraix Playground 契约有三种启动方式：

| 入口 | 何时使用 | 入口点 |
|---------|-------------|-------|
| **Matraix Playground CLI** | 脚本、CI、调试 | `uv run harbor run -c configs/jobs/…` |
| **Playground** | 交互式玩任务、persona 采样 | [quickstart.md §10](../quickstart.md#10-playground-play-tasks-visually) |
| **Playground API** | 自动化、外部工具 | `POST /api/harbor/jobs` —— [rest-api.md](../application/playground-api.md) |

三条路径共享：

- `application/tasks/` 下同样的任务目录
- `jobs/<job_name>/` 下同样的产物布局
- 同样的 agent 与后端解析规则

### 执行平面

| 平面 | 含义 | 配置 |
|-------|---------|-----------|
| `harbor`（默认） | API 或笔记本本地跑 `harbor run` | `MATRIX_EXECUTION_PLANE=harbor` |
| `remote` | API 通过 HTTP 派发给 Remote Runner worker | `MATRIX_EXECUTION_PLANE=remote` + `REMOTE_RUNNER_API_URL` |

远程平面细节：[unified-runtime.md](runtime.md)。

**安全提示：** 远程平面通过 HTTP 只发送 `PYTHONPATH` 和 `MATRIX_*` 任务导出变量。
API key 必须放在 **worker** 上，不能放进派发负载里。

---

## 目录结构

```text
environment/
  adapters/                 可选的外部 benchmark 适配器（由 manifest 驱动）
  agents/matraix/      persona 条件化的 agent 实现
  runtime/harbor/           Matraix Playground CLI、试次循环、模型、verifier、viewer 后端
  task-environments/
    application/            persona 侧 shared-* + 被测系统 *-sidecar_*（shared-chat-persona、
                            chatbot-api-sidecar_*、chatbot-mcp-sidecar_*、
                            web-sidecar_*、shared-web-*、shared-os-app-*、…）

configs/jobs/
  example-job-recipe/       冒烟 + 小型本地演示
  application-task-job-recipe/  生成的多 persona 应用作业

packages/
  playground/             Playground Python 包（remote runner、harbor 辅助）
  rewardkit/                verifier / LLM judge 工具包

apps/viewer/                与 `harbor view` 配套的前端
```

Python 导入名保持稳定：`harbor.*`、`matraix.agents.*`、`playground.*`。

---

## 环境变量

### 执行平面

| 变量 | 用途 |
|----------|---------|
| `MATRIX_EXECUTION_PLANE` | `harbor`（默认）或 `remote` |
| `REMOTE_RUNNER_API_URL` | remote runner 基础 URL（`remote` 时必需） |
| `REMOTE_RUNNER_API_KEY` | worker API 的可选 bearer token |
| `REMOTE_RUNNER_HARBOR_COMMAND` | 覆盖 worker 上的 `harbor` CLI |
| `REMOTE_RUNNER_INLINE` | 开发/测试：在 API 进程内联跑作业 |

### 任务导出变量（本地 + 远程 worker）

在 `harbor run` 前设置，或者让 `generate_application_job.py` 打印出来：

| 变量 | 何时用 |
|----------|------|
| `MATRIX_SURVEY_TASK_PATH` | survey / json-survey 试次 |
| `MATRIX_CHATBOT_TASK_PATH` | chatbot / user-sim 试次 |
| `MATRIX_CHATBOT_DOMAIN` | 推荐领域（遗留兼容） |
| `MATRIX_CHATBOT_APPLICATION_ID` | 对话 sidecar 的 application id |
| `MATRIX_CHATBOT_APPLICATION_CONTEXT` | 对话 sidecar 的上下文 |
| `MATRIX_CHATBOT_MAX_TURNS` | user-sim 的轮次上限 |

### 模型凭据（本地进程 / worker）

不会经远程平面发送。按 agent 区分：

| Agent | 常用 key |
|--------|----------------|
| `persona-claude-code`、`persona-json-survey`、浏览器/CUA persona | `ANTHROPIC_API_KEY` |
| user-sim / OpenAI 后端 | `OPENAI_API_KEY` |
| `persona-browser-use`、OpenHands SDK | `LLM_API_KEY` 或供应商专属 |
| use.computer 上的 `persona-computer-1` | `USE_COMPUTER_API_KEY` |

完整对照表：[choosing-an-agent.md](agents.md)。

### Playground 报告（可选）

| 变量 | 用途 |
|----------|---------|
| `PLAYGROUND_REPORTING_ENABLE_LLM` | 在聚合中启用 LLM judge 汇总 |
| `PLAYGROUND_REPORTING_LLM_MODEL` | 覆盖 judge 模型 |

---

## 一次试次的端到端过程

```mermaid
flowchart LR
  subgraph inputs
    P[persona YAML]
    T[task.toml + instruction]
  end
  subgraph harbor
    J[job YAML]
    TR[trial]
    A[persona agent]
    V[verifier]
  end
  subgraph outputs
    O[jobs/.../artifacts]
    R[reward + aggregation]
  end
  P --> TR
  T --> TR
  J --> TR
  TR --> A
  A --> O
  O --> V
  V --> R
```

1. **Job recipe** 选定任务路径、agent、模型和 N 个 persona 路径。
2. **试次**取其中一个 persona，物化 instruction，运行 agent。
3. **verifier**（`application/tasks/.../tests/`）在 `/logs/verifier/` 下给输出打分。
4. **聚合**（`report_job.py` 或 Playground）依据 `reporting.json` 汇总批量指标。

---

## Benchmark 适配器

适配器把外部 benchmark 转换成 Matraix Playground 兼容的任务目录，放在
`environment/adapters/<adapter-name>/` 下。

### 适配器结构

每个适配器把自己的代码和生成产物都保留在自己的目录里：

```text
environment/adapters/
  manifest.schema.json
  <adapter-name>/
    README.md
    manifest.toml
    pyproject.toml
    src/<package-name>/
    _generated/       被忽略的本地输出
```

生成的任务、下载的数据集、轨迹、截图、视频和历史作业输出都不该进 git。
开发期间把它们放在适配器本地的 `_generated/` 目录，之后把选定的产物上传到外部存储，
并从文档里链接过去。

### 适配器 manifest

每个适配器都必须包含 `manifest.toml`，其中说明：

- 源仓库、路径和 commit
- 在 Playground 中的目标路径
- 包名和 Python 包导入名
- 拥有者或原作者
- 外部数据和凭据需求
- 不写入共享路径即可验证适配器的冒烟命令
- 排除的源路径，尤其是 lockfile 和生成产物
- 状态：`enabled`、`experimental` 或 `archived`

以 `manifest.schema.json` 作为必填字段的契约。

### 当前适配器

- `simpleqa/`：实验性的 OpenAI SimpleQA 适配器，从 MatrAIx-ai/MatrAIx/adapters/simpleqa 迁移而来。

---

## Docker 片段

`environment/docker-snippets/` 存放 Playground 任务镜像共用的 Docker 辅助脚本。
由于 Matraix Playground 是从每个任务自己的 `environment/` 目录构建的，
任务 Dockerfile 无法可靠地从这个共享位置 `COPY`，
所以权威脚本放在这里，再同步成任务本地的副本：

```bash
python scripts/sync_docker_snippets.py --write    # 同步副本（CI 用 --check）
```

主要片段是 `install-claude-code.sh`，它为 `persona-claude-code` 的 survey/chat 任务镜像
安装 Claude Code、`uv` 和基础运行时目录。

---

## Singularity / Apptainer（HPC）

`environment/runtime/harbor/environments/singularity/` 提供了一个 Matraix Playground 环境后端，
用 [Singularity/Apptainer](https://apptainer.org/) 容器而非 Docker 在 HPC/SLURM 集群上跑任务。
宿主机侧的 `singularity.py` 把 Docker 镜像转成 `.sif`、启动容器，
并通过 HTTP 驱动由 `bootstrap.sh` 启动的一个小型 FastAPI 服务（`server.py`）。
特性包括带文件锁的镜像缓存、内存看门狗、端口冲突重试，以及 dpkg overlay 兼容性修复。

```bash
harbor trials start -p /path/to/task \
  --environment-type singularity \
  --environment-kwarg singularity_image_cache_dir=/path/to/sif/cache
```

在 `task.toml` 里，把 `[environment].docker_image` 设为 Docker 镜像名（会自动转成 `.sif`），
或设为预构建的 `.sif` 路径。其他 kwarg：`singularity_image_cache_dir`、
`singularity_force_pull`、`singularity_no_mount`。

---

## 排行榜提交（CLI）

`environment/runtime/harbor/leaderboard/` 增加了向 Matraix Playground Hub 排行榜提交运行结果
并进行校验的 CLI 支持。`harbor leaderboard submit` 会执行静态校验加 Hub RPC。
动态校验在一个独立可部署的 worker 中运行（其 Docker 镜像和部署流程不在本仓库内）。

---

## 相关文档

| 文档 | 主题 |
|-----|-------|
| [手册](../README.md) | 文档首页 |
| [Agents](agents.md) | agent ↔ API key 对照表 |
| [Runtime](runtime.md) | Matraix Playground vs 远程平面 |
| [Web 交互](web-interaction.md) | Playwright / browser-use / Cocoa / CUA |
| [Application](../application/README.md) | 任务与 Playground |
| [Playground API](../application/playground-api.md) | HTTP API 参考 |

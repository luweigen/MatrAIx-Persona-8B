# Web 交互模式

Playground 支持 **四种基于 Docker / 不依赖 use.computer** 的方式，让 persona 在
**真实公开 URL** 上跑 web 场景，另外还可以通过 `persona-computer-1` 在 Docker 里跑 **CUA**。
按研究需要挑模式 —— 没有哪一种是全局默认。

## 快速选型

| 模式 | 任务示例 | Agent | 环境 | 何时使用 |
|------|----------------|-------|-------------|-------------|
| **Playwright** | `application/tasks/example-web-playwright_quote-choice/` | `persona-openhands-sdk` | `docker` + `network_mode = "public"` | 终端 + Python Playwright；CI 友好、成本较低 |
| **browser-use** | `application/tasks/example-web-browser-use_laptop-choice/` | `persona-browser-use` | `docker` + `network_mode = "public"` | 专用浏览器 agent 循环；persona 通过 `extend_system_message` 注入 |
| **Cocoa** | `application/tasks/example-web-cocoa_plan-choice/` | `persona-cocoa` | `docker` + AIO Sandbox 镜像 + `network_mode = "public"` | 同一容器内统一的浏览器 + shell + 文件 |
| **CUA** | `application/tasks/example-web-cua_bookshop-choice/` | `persona-computer-1` | `docker`（Linux Xvfb） | Linux 桌面里的截图循环；以 **done** 动作收尾 |
| **CLI（实验性）** | 上述任意真实网页任务 | `persona-claude-code` / `persona-codex` / `persona-gemini-cli` | `application/shared-web-cli`（Playground 覆盖） | 终端 CLI + Playwright；任务指令/verifier 不变 |

仓库内的冒烟 recipe：[`configs/jobs/example-job-recipe/`](../../../../configs/jobs/example-job-recipe/)
（`appSim-example-web-playwright-local.yaml`、`…-browser-use-local.yaml` 等）。

## 共享的提交契约

本仓库中"浏览并选择"的真实网页任务共用一套 **persona 决策** JSON 结构。
每个任务在 `/app/output/` 下给出自己的输出文件名：

| 任务 | 输出文件 | 真实 URL |
|------|-------------|----------|
| Playwright quote | `quote_choice.json` | https://quotes.toscrape.com/ |
| browser-use laptop | `laptop_choice.json` | https://webscraper.io/test-sites/e-commerce/static/computers/laptops |
| Cocoa plan | `plan_choice.json` | https://www.pythonanywhere.com/pricing/ |
| CUA bookshop | `book_interest.json` | https://books.toscrape.com/ |

结构示例（各任务字段略有差异 —— 以各任务的 `instruction.md` 为准）：

```json
{
  "decision_subject_id": "<stable slug or site id>",
  "decision_subject_label": "<title exactly as shown on the site>",
  "decision_outcome": "selected",
  "basis_primary": "<price|quality|features|convenience|taste|trust|familiarity|novelty|fit|other>",
  "exploration_style": "<quick_pick|compared_multiple|deep_research|hesitant>",
  "reason": "<why this matched you as this persona>"
}
```

verifier 检查的是 **schema** 和任务特定的必填字段，不检查与真实商品目录的语义匹配（页面会变）。

在 **use.computer macOS** 上（仅 computer-use 任务），Matraix Playground 会在 shell 命令中
把 `/app` 重映射为 `/Users/lume`。verifier 会自动处理这一点；
**指令里一律写 `/app/output/`**。

完整的指标契约：[task-spec/web/README.md](../../../../application/task-spec/web/README.md)。

## Playwright 模式

**工作方式：** 通过 **Playwright API**（DOM 选择器）控制 Chromium。
agent（经由 OpenHands 终端）运行调用 `page.goto()`、`locator()` 等的 Python 代码。

**优点：** 比 CUA 更快、更便宜、更可重复；JavaScript 渲染的页面也能处理。

**缺点：** 不是字面意义上"人在看屏幕"；反爬 / 复杂交互可能需要额外处理。

**API key：** `persona-openhands-sdk` 需要宿主机上的 **`LLM_API_KEY`**（不是 `ANTHROPIC_API_KEY`）。
如果你只配了 Anthropic：

```bash
export LLM_API_KEY="${ANTHROPIC_API_KEY}"
```

```bash
uv run harbor run \
  -a persona-openhands-sdk \
  -m anthropic/claude-sonnet-4-6 \
  --ak persona_path=persona/datasets/matraix-persona-dev-sample/persona_0042.yaml \
  -p application/tasks/example-web-playwright_quote-choice
```

或者用仓库里的冒烟 recipe：

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-playwright-local.yaml
```

Oracle（不用 LLM）：

```bash
uv run harbor run -p application/tasks/example-web-playwright_quote-choice -a oracle
```

**task.toml：** 设置 `[environment].network_mode = "public"` 和
`[agent].network_mode = "public"`。运行时：
`environment/task-environments/application/shared-web-playwright/`。

## browser-use 模式

**工作方式：** [browser-use](https://github.com/browser-use/browser-use) 库在 Chromium 上
跑一个 agent 循环（DOM 工具 + 可选视觉）。persona 映射到 **`extend_system_message`**；
任务指令留在 `task` 字段里。

**优点：** 为 web 而生的 agent；MIT 许可；不产生 `use-computer` 费用。

**缺点：** 比手写 Playwright 慢；不如完整终端访问灵活。

**API key：** `ANTHROPIC_API_KEY`、`OPENAI_API_KEY` 或 `LLM_API_KEY`（按模型供应商映射）。

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-browser-use-local.yaml
```

Oracle：

```bash
uv run harbor run -p application/tasks/example-web-browser-use_laptop-choice -a oracle
```

运行时：`environment/task-environments/application/shared-web-browser-use/`。

## Cocoa 模式（AIO Sandbox）

**工作方式：** 任务 Docker 镜像是
[`agent-infra/sandbox`](https://github.com/agent-infra/sandbox)（浏览器 + shell + 文件，
监听 `localhost:8080`）。[CocoaAgent](https://github.com/cocoabench/cocoa-agent)
以 `skip_docker` 在进程内连接。persona 被并入 **instruction**
（与 OpenHands / computer-1 相同的位置）。

**优点：** 不依赖 `use-computer` 的一体化数字 agent；无需挂载 Docker socket。

**缺点：** 基础镜像比纯 Playwright 任务更重。

```bash
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-cocoa-local.yaml
```

运行时：`environment/task-environments/application/shared-web-cocoa/`。

## CUA 模式（Chromium + computer-use）

**工作方式：** Docker 里一个真实的桌面浏览器窗口（Xvfb + XFCE）；每一轮模型收到一张
**截图**，返回动作（`navigate`、`click`、`scroll`、…）。agent 以一个 **done** JSON 动作结束；
必要时任务 verifier 会从镜像出来的最终答案 / 轨迹中恢复
`/app/output/book_interest.json`。

**优点：** 在 Docker web 模式中最接近真实终端用户行为；**Docker Linux** 的 web CUA
不需要 `USE_COMPUTER_API_KEY`。

**缺点：** 比 Playwright/browser-use 更慢更贵；首次运行要构建桌面镜像。

```bash
uv sync --extra computer-1
export ANTHROPIC_API_KEY=...
uv run harbor run -c configs/jobs/example-job-recipe/appSim-example-web-linux-cua-local.yaml
```

Oracle：

```bash
uv run harbor run -p application/tasks/example-web-cua_bookshop-choice -a oracle
```

运行时：`environment/task-environments/application/shared-web-cua-linux/`。

**macOS / iOS** 的截图式 CUA（面向系统设置，不是真实网页）请用
`application/tasks/example-computer-use-*` 配合 `-e use-computer` —— 见
[agents.md](agents.md)。

## 我们*不*视为 web 模式的做法

| 做法 | 状态 |
|----------|--------|
| [Skyvern](https://github.com/Skyvern-AI/skyvern) | 本仓库没有 `persona-skyvern`；需要视觉优先的浏览就用 browser-use 或 CUA。 |
| 只用 `curl` / `wget` | 不算 web 交互模式 —— 没有 JS、没有布局。冒烟可以，persona 网页浏览不行。 |
| Mock HTML sidecar | 在这里的 web 示例中已废弃；请用 `application/tasks/example-web-*` 下的真实 URL 任务。 |

## web 任务上的 CLI harness（实验性）

浏览器 harness 任务保留各自的 `shared-web-*` Docker 镜像。当 Playground
（或某个 Matraix Playground 作业）为一个 **web** 任务选择了 **CLI harness**
（`persona-claude-code`、`persona-codex`、`persona-gemini-cli`）时，
启动器会暂存一份把 `[environment].definition` 改为 `application/shared-web-cli` 的任务副本。

该镜像包含：

- **Playwright + Chromium** —— 与 `shared-web-playwright` 同一基线，
  这样 CLI agent 可以写终端 Python 去浏览真实 URL。
- **终端 CLI 依赖** —— `curl`、`python3`、`uv`，以及预装的 Claude Code
  （Codex / Gemini 在试次开始时通过 Matraix Playground 的 `install()` 安装，与 survey/chat 一致）。

它**不**包含 browser-use、Cocoa 或 CUA 技术栈 —— 那些是独立的浏览器产品，CLI harness 不用它们。

任务的 `instruction.md`、verifier 和输出契约都不变；只有运行时镜像切换了。

**凭据：** API key 或 CLI 订阅认证配置在 Matraix Playground runner 上 —— 见
[agents.md](agents.md) § CLI 订阅认证 和
`application/playground/.env.local.example`。

## 编写一个新的真实网页应用

1. 从上面的表里挑一种模式。
2. 复制最接近的 `example-web-*` 任务；复用决策 JSON 契约，
   或者在 `instruction.md` 和任务 README 里就地记录一套新 schema。
3. agent 需要访问互联网的地方设置 `network_mode = "public"`。
4. 把 `[environment].definition` 指向匹配的 `shared-web-*` 运行时
   （只有技术栈确实全新时才创建任务专属环境）。
5. 把任务注册进 Playground —— [task-guide.md § Playground 注册](../application/task-guide.md#playground-registration)。
6. 在 `tasks/.../README.md` 里写 **Suggested setup（非强制）** ——
   不要把 agent 名字放进 `instruction.md`。
7. 在 README 的 **Known limitations** 里说明 URL 稳定性和登录要求。

## 参考任务

| 任务 | 模式 |
|------|------|
| `application/tasks/example-web-playwright_quote-choice/` | Playwright + 真实 URL |
| `application/tasks/example-web-browser-use_laptop-choice/` | browser-use + 真实 URL |
| `application/tasks/example-web-cocoa_plan-choice/` | Cocoa + 真实 URL |
| `application/tasks/example-web-cua_bookshop-choice/` | CUA + 真实 URL（Docker Linux） |

另见 [task-guide.md](../application/task-guide.md) 和 [agents.md](agents.md)。

在 Playground 里玩任务：[quickstart.md §10](../quickstart.md#10-playground-play-tasks-visually)。

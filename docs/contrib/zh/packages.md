# 扩展包

MatrAIx 是模块化的。除了核心 Playground 运行时之外，packages 目录还提供了一批可选库，用来扩展 Matraix Playground 作业以及给 agent 输出打分。本页介绍这些可选包，以及与 `harbor view` 配套的 viewer 应用。

---

## 概览

所有包的安装方式一致 —— 在仓库根目录执行：

```bash
uv pip install -e packages/playground
uv pip install -e packages/rewardkit
uv pip install -e packages/harbor-langsmith
```

你可以只装其中任意一部分；基础的 Matraix Playground 任务执行不需要它们中的任何一个。

---

## Playground Core

Playground 核心库（`packages/playground/`）同时驱动 Playground UI 后端和进程内的
Matraix Playground 运行时适配器。它是一个共享基础层，提供：

- **persona 加载** —— 从 coreset 数据实例化 persona
- **用户模拟** —— 把 persona 嵌入 agent 以执行任务
- **进程内 runner**（`playground.inprocess`）—— 不需要单独的服务器就能运行 Matraix Playground 作业
- **打分辅助** —— 定义和计算任务分数的工具

这个包通常作为其他包或主应用后端的依赖被安装。它与应用层的后端源码树共享部分模块（`backend.*` 模块）。

---

## Rewardkit

**Matraix Playground Rewardkit** 是一个轻量的评分工具包，用于定义和运行 verifier。
它会在 agent 的工作区里发现并运行基于文件夹的奖励标准，产出结构化的 JSON 分数。
Rewardkit 既可以独立使用，也可以配合 Matraix Playground 任务格式使用。

### 它做什么

Rewardkit 扫描 `tests/` 目录，识别两种形式的奖励定义：

1. **程序化标准** —— 直接检查输出的 Python 函数
2. **judge 评估** —— 由 LLM 或 agent CLI 担任 judge，按标准评估工作成果

两种方式并发运行，合并成每个奖励项的单一分数。

### 安装

```bash
python -m pip install -e packages/rewardkit
```

### 程序化示例

在你的 tests 目录里创建 Python 标准函数：

```python
# tests/check.py
from rewardkit import criteria

criteria.file_exists("output.txt")
criteria.file_contains("output.txt", "hello")
```

### judge 示例

在 TOML 文件里定义 LLM 或 agent 评估：

```toml
# tests/quality.toml
[judge]
judge = "anthropic/claude-sonnet-4-6"
files = ["/app/main.py"]

[[criterion]]
description = "Is the code correct?"
type = "binary"
```

### 运行 verifier

把 Rewardkit 加进测试脚本：

```bash
# tests/test.sh
uvx harbor-rewardkit@0.1 /tests
```

Rewardkit 会把结果写到 `/logs/verifier/reward.json`，包含每项奖励的分数和详细拆解。

### 了解更多

见 [Rewardkit 文档](https://harborframework.com/docs/rewardkit) 和 GitHub 上的
[完整可运行示例](https://github.com/harbor-framework/harbor/tree/main/examples/tasks/reward-kit-example)。

---

## harbor-langsmith

**harbor-langsmith** 把 LangSmith 的追踪和数据集管理与 Matraix Playground 作业集成起来。
用它可以记录作业执行轨迹、对比 agent 行为、管理测试数据集。

### 安装

```bash
python -m pip install -e packages/harbor-langsmith
export LANGSMITH_API_KEY=your-api-key
```

### 基本用法

运行 Matraix Playground 作业时传入插件：

```bash
harbor run -c config.yaml --plugin langsmith
```

或者用完整导入路径：

```bash
harbor run -c config.yaml --plugin harbor_langsmith:LangSmithPlugin
```

### 配置

插件通过环境变量或 CLI 参数接受配置。环境变量：

- `LANGSMITH_API_KEY` —— LangSmith API key（必需）
- `HARBOR_LANGSMITH_DATASET` —— 轨迹写入的数据集名
- `HARBOR_LANGSMITH_EXPERIMENT` —— 用于组织运行的实验名
- `LANGSMITH_ENDPOINT` —— 自定义 LangSmith 端点（可选）
- `LANGSMITH_WORKSPACE_ID` —— 工作区标识（可选）
- `HARBOR_LANGSMITH_SYNC_DATASET` —— 作业结束后自动同步数据集（默认 true）
- `HARBOR_LANGSMITH_FAIL_FAST` —— 首个轨迹错误即停止（默认 false）

也可以通过 CLI 传参：

```bash
harbor run -c config.yaml --plugin langsmith \
  --pk dataset_name=my-dataset \
  --pk experiment_name=my-run
```

或者写在 job 配置的 `kwargs:` 下。

### 会记录什么

每次带 LangSmith 插件运行的 Matraix Playground 作业都会记录：
- 所有 agent 交互和工具调用
- 逐步的轨迹
- 环境观察与动作
- 最终分数与结果

这些内容会出现在你的 LangSmith 工作区里，供分析和对比。

---

## PersonaBench Viewer

**PersonaBench Viewer**（`apps/viewer/`）是一个 web UI，用于浏览和检查仿真作业结果、试次和 agent 轨迹。它由 `harbor view` 命令提供服务。

### 启动 viewer

查看一个已完成的作业及其结果：

```bash
harbor view ./jobs/my-job-name
```

这会同时启动后端 API 服务器（读取作业输出）并在 `http://localhost:5173` 提供 viewer 前端。

### 开发模式

前端开发（热重载）：

```bash
npm ci
npm run dev
```

前端会在 `http://localhost:5173` 提供。要连接到运行中的 Matraix Playground 后端，
在仓库根目录执行完整命令：

```bash
harbor view ./jobs/my-job-name --dev
```

### 功能

viewer 支持两种模式：

- **Jobs 模式** —— 跨多次作业浏览评测结果、过滤试次、对比任务结果
- **Tasks 模式** —— 浏览任务定义并通过 AI 对话与之交互

导航包括：
- 作业列表与跨运行对比
- 作业内的任务结果，支持过滤和排序
- 试次轨迹查看器，逐步展示 agent 执行痕迹
- 任务定义浏览器，内嵌 AI 对话

### 构建部署产物

构建生产包：

```bash
npm run build
```

输出写到 `build/client/`。提 PR 前先做类型检查：

```bash
npm run typecheck
```

### 部署

`harbor view` 从 `environment/runtime/harbor/viewer/static/` 提供静态文件，
**不是**直接从 `apps/viewer/build/client/` 提供。所以改完前端代码后，构建和拷贝两步都要做：

```bash
# 方式 1：交给 harbor 处理（推荐）
harbor view ./jobs/my-job-name --build

# 方式 2：手动构建 + 拷贝
cd apps/viewer
npm run build
rm -rf ../../environment/runtime/harbor/viewer/static
cp -r build/client ../../environment/runtime/harbor/viewer/static
```

两种方式做完之后，都要重启 `harbor view` 服务器才能生效。

### 技术栈

- React 19 + React Router 7
- TanStack Query 做数据获取
- TanStack Table 做可排序表格
- Tailwind CSS v4 做样式
- shadcn/ui 组件
- Shiki 做语法高亮

### 环境要求

使用 Node.js 20.19.0 或更新版本。仓库内的 `.node-version` 和 `.nvmrc` 指定了经过测试的运行时版本。

---

## 相关

- [手册](README.md) —— 文档首页
- [快速上手](quickstart.md) —— 首次运行
- [Environment](environment/README.md) —— Matraix Playground 运行时
- 把 Rewardkit 集成进 Matraix Playground 任务实现自动评分
- 用 harbor-langsmith 追踪 agent 行为并管理评测数据集
- 用 `harbor view` 探索作业结果

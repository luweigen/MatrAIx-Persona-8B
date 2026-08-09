# MatrAIx 手册

MatrAIx 的文档 —— 用模拟用户在 **Survey（问卷）**、**Chatbot（对话）**、**Web（网页）**、
**App（应用）** 四种场景下评测产品。安装方式与仓库概览见项目根目录的
[README](../../../README.md)。

```bash
uv run --with mkdocs-material mkdocs serve   # http://127.0.0.1:8000
```

> **关于本中文版**：这是 `docs/` 下英文文档的中文翻译，目录结构与英文版一一对应
> （`docs/<路径>` → `docs/contrib/zh/<路径>`），因此译文之间的相对链接与英文版完全一致。
> 指向仓库其他位置的链接已按新的目录深度补足 `../`，仍指向同一个文件。
> 正文中以反引号标注的相对路径统一改写为**相对仓库根目录**的形式，避免因文档层级变化产生歧义。
> 代码块、命令、文件名、配置键、标识符一律保持原文。
> 英文原版是唯一权威来源；两者出现分歧时以英文版为准。

---

## 1. 从这里开始

**[快速上手](quickstart.md)** —— 安装 → 冒烟测试 → 单 persona → 批量 → Playground。

| 另见 | 页面 |
|------|------|
| Job YAML | [配置](configuration.md) |
| Agent 与 API key | [Environment → Agents](environment/agents.md) |

---

## 2. 三大支柱

| 支柱 | 路径 | 涵盖内容 |
|--------|------|----------------|
| **Persona** | [`persona/`](persona/README.md) | schema、1M coreset、采样、[流水线](persona/pipeline.md)、[验证](persona/validation.md) |
| **Application** | [`application/`](application/README.md) | 任务、Playground；**契约**见 [`application/task-spec/`](../../../application/task-spec/README.md) |
| **Environment** | [`environment/`](environment/README.md) | Matraix Playground 运行时、[agents](environment/agents.md)、[web 模式](environment/web-interaction.md)、[扩展](environment/large-scale-runs.md) |

可选扩展包：[packages.md](packages.md)。

贡献者向：[仿真内部机制](contrib/sim-internal.md)。

---

<a id="3-persona-1m-optional"></a>
## 3. Persona 1M（可选）

```bash
huggingface-cli download MatrAIx2026/MatrAIx_Persona_1M_Public_Release \
  --repo-type dataset \
  --local-dir persona/datasets/matraix-persona-1m/release
```

Playground：Dataset → **`matraix-persona-1m`**。CLI：`--dataset persona/datasets/matraix-persona-1m`。  
详情：[Persona](persona/README.md#setup-and-usage)。

---

## 4. 编写一个任务

先看 [`application/task-spec/README.md`](../../../application/task-spec/README.md)
（契约与类型图），再看[任务编写指南](application/task-guide.md)。
复制 `application/tasks/` 下任意一个 `example-*` 任务，用[快速上手](quickstart.md)跑通冒烟测试。

---

## 目录地图

```text
docs/
├── README.md              本页
├── quickstart.md          安装 → 首次运行 → Playground
├── configuration.md       job recipe
├── persona/               schema · 1M · 流水线 · 验证
├── application/           任务概览 · 任务指南 · Playground API
├── environment/           Matraix Playground · agents · web 模式 · 扩展
├── contrib/               贡献者向内部机制说明
└── packages.md

application/task-spec/     任务契约与深入说明
application/tasks/         可运行的场景
persona/ · environment/    数据/schema · 运行时代码
```

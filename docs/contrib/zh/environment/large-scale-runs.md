# 大规模运行

如何把一个 Matraix Playground 作业从单个冒烟 persona 扩展到成百上千个试次 ——
只使用公开的 persona 数据源和本地产物。

第一次端到端跑，请先看 [quickstart.md](../quickstart.md)。本页假设你已经有了 API key、
Docker（如需要），以及一个能跑通的单 persona 作业。

---

## 这里说的"大规模"指什么

| 环节 | 小规模 / 冒烟 | 大规模 |
|-------|---------------|-------------|
| Persona | 单个 YAML（例如 `persona_0042`） | 分层采样，或导入的 1M 子集 |
| 启动 | 一次 `harbor run` 或一个 Playground 试次 | 带多试次和并发的 job recipe |
| 输出 | `jobs/<job>/` 下的单个试次 | 完整作业目录树 + 可选的批量 PDF |

任务在 [`application/tasks/`](../../../../application/tasks/) 下。选任意一个入库的任务，
匹配你的场景（survey、chat、web、OS app）。

---

## Persona cohort

用下面这几种来源之一 —— 除非你自己管理那份存储，否则**不要**为 persona 自创私有上传目的地。

### 1. 任务 strategy（推荐的起点）

大多数任务自带 `persona_strategy.json`。用 Playground 或 `generate_application_job.py`
生成 cohort，这样过滤条件、分层和 `sampleSize` 都来自任务本身：

```bash
# 示例：构建一个从任务 strategy 采样的作业
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/<task-name> \
  --help
```

使用分层采样时，把 `sampleSize` 设成你想要的**精确总数**。不要同时设
`sampleSizePerValueGroup`：这两个字段互斥，而且 `sampleSizePerValueGroup` 设的是
每个分层的配额，不是精确总数。

### 2. 公开的 Persona 1M coreset

做人群规模的研究时，导入
[`MatrAIx2026/MatrAIx_Persona_1M_Public_Release`](https://huggingface.co/datasets/MatrAIx2026/MatrAIx_Persona_1M_Public_Release)
并把作业指向本地镜像。见
[Persona 配置](../persona/README.md#setup-and-usage)和
[configuration.md](../configuration.md#persona-profile-and-default-sample)。

### 3. 仓库内的样本数据集

用于开发和 CI 规模的批量：

```text
persona/datasets/matraix-persona-dev-sample/
```

把 persona 来源（路径、Hugging Face 的 revision、数量）记录在作业 README 或 recipe 注释里，
这样运行才保持可复现。

---

## 运行作业

1. 按任务场景选择 agent 和模型 —— 见 [agents.md](agents.md) 和
   [web-interaction.md](web-interaction.md)。
2. 通过 `configs/jobs/` 下的 recipe 启动，或者用 Playground /
   `generate_application_job.py` 生成一份。
3. 并发只提升到你的机器、Docker 和 API 配额能承受的程度。
4. 把作业固定在本仓库的某个稳定 git 版本上，这样任务 + verifier 与你归档的产物才对得上。

大致形态（路径和参数因任务而异）：

```bash
uv run harbor run -c configs/jobs/<your-recipe>.yaml
```

远程或多机派发：[runtime.md](runtime.md)。

---

## 产物落在哪里

Matraix Playground 写在仓库本地的 `jobs/` 目录（已 gitignore）：

```text
jobs/<job_name>/
├── <task>__<trial>/
│   ├── agent/          轨迹、截图、…
│   ├── verifier/       分数 / 报告
│   └── result.json
├── job.log
└── result.json         存在时为作业级汇总
```

运行所用的生成 persona YAML 通常放在任务或作业的 `_generated/` 目录
（或 Playground 的物化目录）里；如果之后还要复现这个 cohort，
请在清理工作区**之前**把它们打包或复制出来。

归档由你自己负责：把 `jobs/<job_name>/`（以及你生成的任何 persona cohort）
拷贝到你所在组织使用的存储中。本手册不规定共享的外部上传数据集。

---

## 批量 PDF 报告（可选但有用）

对多 persona 作业，Playground 可以在运行详情视图上通过 **Download PDF** 导出一份
**Persona-Task 批量报告** PDF。这份导出由
`application/playground/frontend/src/lib/exportBatchReportPdf.ts` 产生（前端的
`jspdf` + `html-to-image`），不是服务端那个精简的 `report_pdf` 辅助工具。

```bash
cd application/playground/frontend
npm install
npm run build
```

试次跑完后：

1. 确认作业有预期数量的已完成试次（没有你还在意的 pending / running / errored 试次）。
2. 用 `application/scripts/report_job.py` 构建或刷新聚合结果
   （只要确定性汇总时加 `--no-llm`）。
3. 在 Playground 的 **Runs** 里打开该作业，等批量报告 UI 加载完，然后 **Download PDF**。
4. 如果需要一份可分享的交付物，就在你自己的归档结构里把这份 PDF 和 `aggregation.json` 放在一起。

预期的文件名模式：`<job_name>-persona-task-batch-report.pdf`。

---

## 相关

- [Environment 概览](README.md)
- [快速上手](../quickstart.md)
- [Persona 1M](../persona/README.md#public-coreset-matraix-persona-1m)
- [配置](../configuration.md)
- [Playground API](../application/playground-api.md)

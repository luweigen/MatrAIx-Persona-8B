# Persona

MatrAIx 的 persona 使用一套 1,290 维的人物档案 schema，配套属性抽取流水线、grounding 验证，
以及一份面向 persona 感知评测的百万行公开 coreset。

> **流水线内部：** 语料端到端是怎么构建的 —— 数据策展、真人抽取、合成生成，以及后处理链
> （质量过滤 → 去重 → 统一数据集 → 1M coreset → 统计）—— 见 [Persona 流水线](pipeline.md)。

## 概览

一个 **persona** 是对某个人的丰富结构化刻画，由 1,290 个分类属性表示，涵盖核心人口统计
（年龄、地区、性别认同、城乡）、职业领域、技能、兴趣、价值观和心理特质。
MatrAIx Persona 系统支持：

- **Schema**：一套完整的 1,290 维分类体系，组织在 `persona/schema/dimensions.json`
- **抽取**：用 regex + LLM 混合流水线（Treiver）从自由文本描述中自动抽取属性
- **验证**：通过结构化探针验证 AI 的 persona 感知行为的 grounding 任务
- **公开数据集**：MatrAIx Persona 1M —— 一份经过均衡、质量过滤、去重的 1,000,000 条 persona coreset（60% 源自真人，40% 合成）

<a id="the-1290-dimension-schema"></a>
## 1,290 维 Schema

persona schema 定义了 1,290 个分类维度，按层级组织：

- **核心人口统计**：年龄段、地区、性别认同、城乡
- **职业领域**：143 项技术熟练度（编程、数据科学、云平台等）
- **技能与专长**：沟通、领导力、分析推理，使用通用刻度值
- **兴趣与价值观**：爱好、关切议题、偏好
- **心理特质**：价值取向、人格维度

每个维度有各自的分类取值（例如年龄："Under 5"、"5-12"、……、"85+"；熟练度："Expert"、
"Proficient"、"Intermediate"、"Familiar"、"No knowledge"）。一个 persona 在每个维度上
恰好取一个值，不过抽取过程可能只能从源文本中发现其中一部分赋值。

完整的分类体系、校准目标和类别映射见 `persona/schema/`。

## 属性抽取：Treiver

**Treiver**（trait-retriever）把一段关于某人的自由文本描述转换成 schema 中的结构化
`(dimension_id, value)` 属性。它是一条轻量的 RAG 流水线，分两个阶段：

```
prompt ──▶ [1] regex retrieval ──▶ candidate dimensions ──▶ [2] LLM judge ──▶ attributes
                │                                               │
                └──────────────── regex attributes ─────────────┘
```

### 阶段 1：正则检索
对每个维度，用其允许取值加别名构造的模式去匹配 prompt。命中的维度成为*候选*。这一阶段：
- **完全离线**运行，确定性，不需要 API key
- 对通用维度施加**主题门控**：光有 "expert" 并不能说明*擅长什么*，因此 143+ 个
  "Proficient/Expert" 维度还要求主题词（例如 "Data science"）同时命中
- 输出高精确率、低召回率的候选
- 可以单独用于确定性的属性抽取

### 阶段 2：LLM judge
Claude（配合结构化输出）看到 prompt 以及仅有的候选维度及其允许取值。对每个候选，它会：
- 选出唯一最佳取值，或在证据不足时返回 `null`
- 从 prompt 中引用证据
- 给出置信度（如 "high"、"medium"、"low"）

两个阶段都产出带 `(dimension_id, value, evidence, method, confidence)` 字段的记录，
直接进入抽取质量报告。

### 用法

Python：
```python
from persona.extraction import Treiver

t = Treiver()  # 加载内置 schema

# 只跑阶段 1 —— 离线、确定性：
result = t.match("a retired nurse in rural Kentucky")
for a in result.attributes:
    print(a.dimension_id, "=", a.value, f"[{a.method} {a.confidence}]")

# 阶段 1 + 2 —— 带 Claude judge：
result = t.match("a retired nurse in rural Kentucky", use_llm=True)
```

命令行：
```bash
python -m persona.extraction "a retired nurse in rural Kentucky, born 1950"
python -m persona.extraction --llm "senior python developer who loves astronomy"
echo "young woman, expert in data science" | python -m persona.extraction --json
```

抽取模块（`persona/extraction/`）包含：
- `schema.py` —— 加载并索引 `dimensions.json`
- `regex_matcher.py` —— 正则检索与主题门控
- `embed_retriever.py` —— 语义检索（本地 embedding，可选）
- `llm_judge.py` —— 带结构化输出的 LLM judge
- `treiver.py` —— 编排器，合并 regex 与 LLM 结果
- `__main__.py` —— CLI 接口

实现位于 `persona/extraction/`（`treiver.py`、`llm_judge.py`、`regex_matcher.py`）。

## 策展与数据来源

1M coreset 融合了多个源自真人的数据源：

- **维基百科抽取**（323,438 行）—— 从 190 万份抽取档案中校准采样
- **Amazon Reviews 2023**（97,915 行）—— 评论抽取中保留的全部档案
- **Stack Overflow 调查**（113,120 行）—— 保留的全部受访者档案
- **GSS / 世界价值观调查**（63,532 行）—— 映射后的调查受访者
- **PRISM Alignment**（1,487 行）—— 对齐过的真人访谈
- **真人问卷**（508 行）—— 直接收集的受访者
- **Full-DAG 合成**（400,000 行）—— 从 84 亿行合成池中校准采样

"源自真人"指的是从真实档案、历史记录或调查记录派生而来。它**不**意味着每一条抽取出来的
属性都是经过核实的事实 —— 模型抽取会出错，调查映射也依赖 crosswalk 的质量。

策展流水线笔记、schema 决策和属性池构建见 `persona/curation/`。

<a id="public-coreset-matraix-persona-1m"></a>
## 公开 coreset：MatrAIx Persona 1M

一份生产可用、经过均衡、确定性策展的 1,000,000 行 coreset，发布在 Hugging Face：
[`MatrAIx2026/MatrAIx_Persona_1M_Public_Release`](https://huggingface.co/datasets/MatrAIx2026/MatrAIx_Persona_1M_Public_Release)。

### 内容

每一行包含：
- **来源信息**：source、源行号、源记录 ID
- **属性**：1,290 个分类属性（打包成 645 字节的向量）
- **缺失值**：空属性的位图（从不插补）
- **描述**：自然语言文本（仅源自真人的 persona 有）
- **grounding**：稀疏证据、置信度、抽取方法
- **元数据**：各数据源特有的上下文

Parquet 文件是 10 个分片，每片 10 万行，用 Zstandard 压缩。

### 校准

coreset 使用带约束的、无放回的校准来平衡边缘分布目标：
1. 应用上游矛盾过滤和 0.95 MinHash 去重
2. 纳入五个较小数据源的全部行（PRISM、GSS、问卷、Stack Overflow、Amazon）
3. 针对全局边缘目标校准维基百科部分
4. 计算合成数据的残差目标，让合成行补足真人数据覆盖不到的部分
5. 确定性的指数竞速采样，保证可复现且与输入顺序无关

`age_bracket`、`region`、`gender_identity` 和 `urbanicity` 的校准目标基于
联合国《世界人口展望 2024》和世界银行数据。缺失值保持缺失 —— **不做任何插补**。
由于存在缺失属性和不相容约束，实际达成的样本可能与预期边缘分布略有偏差；
`audit.json` 记录了达成值 vs 目标值以及任何不可行的情况。

<a id="setup-and-usage"></a>
### 配置与使用

本地配置：
```bash
# 方式 1：指向一个外部镜像
export MATRIX_PERSONA_1M_DIR=/path/to/MatrAIx_Persona_1M_Public_Release

# 方式 2：下载到 Hugging Face 缓存（Playground 会自动发现）
huggingface-cli download MatrAIx2026/MatrAIx_Persona_1M_Public_Release \
  --repo-type dataset --local-dir persona/datasets/matraix-persona-1m/release
```

`MATRIX_PERSONA_1M_DIR` 指向的目录必须包含 `data/persona-1m-*.parquet` 和
`persona_codes.schema.json`。在 `persona/datasets/matraix-persona-1m/` 下，
`release/` 存放 Parquet 源数据（在 Dataset 下拉框里显示为 `matraix-persona-1m`），
`indexes/` 存放用于快速过滤/分层采样的倒排 posting，
`cohorts/` 是本地启动缓存（不出现在下拉框里），采样时会把 cohort YAML 写到这里供
Matraix Playground 运行。

可以选择下载采样索引（`postings.sqlite` + `manifest.json`，约 2.5GB）以加速分层采样；
它们随公开发布版一同提供，与 `release/` 并列。只有当你改动了 Parquet 分片时才需要本地重建：

```bash
PYTHONPATH=.:application/playground:src:environment/runtime:packages/playground/src \
  .venv/bin/python -m backend.service.build_persona_1m_indexes   # --enrich-source 只刷新 source posting
```

在 Playground 里：
1. Dataset → `matraix-persona-1m`（完整 1M 根节点上 `All` 是禁用的 —— 请采样一个 cohort）
2. 随机或分层采样 → 最多 10,000 行
3. 可选：**Save as dataset…** 把 cohort 提升为 `persona/datasets/<name>/`，之后就会出现在
   Dataset 下拉框里，可跨任务复用

索引存在时会自动使用；不存在则扫描 Parquet。

## Grounding 与验证任务

persona 遵从性探针放在 `persona/validation/tasks/`，runner 和报告辅助脚本在
`persona/validation/scripts/`。产品场景（问卷、对话、web、computer-use）请用
`application/tasks/`。

## Grounding 报告

多 persona 的 Matraix Playground 作业跑完后：
```bash
uv run python persona/reporting/eval_grounding_job.py jobs/<job_name> \
  --meta configs/jobs/persona-job-recipe/<name>.meta.json
```

输出 `persona_grounding_report.json`，包含：
- `dim_grounding_mean` —— 各维度的探针成功率
- `pass_rate` —— 通过验证的试次占比
- `counterfactual_rate` —— agent 回答泄漏了无依据偏见的试次占比

`--meta` 旁挂文件由 `persona/scripts/generate_persona_job.py` 自动生成。

## 采样与作业

### 生产采样：1M 池
任何 Playground 或作业启动都用 `persona/datasets/matraix-persona-1m`。这是权威的公开 coreset。

### 开发 / 实验池
生成轻量的离线 cohort：
```bash
uv run python persona/scripts/generate_dev_personas.py
# → persona/datasets/_generated/bench-dev-2000/
```

可选参数：
- `--task <path>` —— 补足 Matraix Playground grounding 单元格覆盖
- `--stratum-min <N>` —— 每个探针分层的最小行数
- `--strategy <path>` —— 把任务的 `persona_strategy.json` 展开成本地实验池

### 作业生成
把一个 application 或 validation 任务路径传给 `persona/scripts/generate_persona_job.py`，
即可从任务 + persona 池生成 Matraix Playground 作业 YAML。

它会读取 `grounding.toml` 来采样分层 cohort，并在存在混杂因素时进行过滤。
用 `--controlled-probe` 得到基于锚点的 cohort（catalog 任务的默认行为）；
`--no-controlled-probe` 关闭它。

完整选项见 `persona/scripts/` 下的脚本。

## Docker 集成

使用 Claude Code（`persona-claude-code` agent）的 persona bench 任务会从
`environment/docker-snippets/install-claude-code.sh` 拉取安装脚本。
改动这个文件或新增 Claude Code 任务后，把副本同步到各任务的 Dockerfile：

```bash
python scripts/sync_docker_snippets.py --write
```

## 后处理与去重

1M coreset 是通过一条多阶段后处理流水线构建的：

- **矛盾检测** —— 发现逻辑上不自洽的属性
- **0.95 MinHash 去重** —— 在校准之前移除近似重复
- **质量过滤** —— 执行一致性和覆盖度阈值
- **统一数据集构建** —— 合并所有数据源并做去重
- **校准与采样** —— 平衡边缘分布并做确定性选择

实现与审计工具在 `persona/post_process/`。每个阶段都会产出详细日志和诊断信息；
完整构建过程与可复现性说明见 [Persona 流水线 → 1M coreset](pipeline.md#1m-coreset)。

## 项目结构

```
persona/
├── schema/                          # 1,290 维分类体系（dimensions.json）
├── extraction/                      # Treiver：regex + LLM 属性抽取
├── curation/                        # 数据源流水线、schema 决策、属性池
│   ├── attribute_pool/              # 维度构建与验证
│   └── existing_data/               # 维基百科、Amazon、问卷处理
├── validation/                      # persona 遵从性验证探针
│   ├── tasks/                       # 探针任务
│   └── scripts/                     # matrix runner 与报告辅助
├── scripts/                         # 作业生成与 persona 采样
│   ├── generate_dev_personas.py     # 离线 cohort 生成
│   ├── generate_persona_job.py      # 由任务 + 池生成 Matraix Playground 作业 YAML
│   └── README.md
├── reporting/                       # grounding 评估
│   └── eval_grounding_job.py        # 汇总作业级指标
├── datasets/
│   ├── matraix-persona-1m/          # 公开 1M coreset（HF 镜像 + 索引）
│   └── _generated/                  # 本地开发 cohort（gitignore）
└── post_process/                    # 构建流水线：去重、质量、校准
    ├── coreset_1m/                  # 1M 构建、校准、审计
    ├── deduplication/               # MinHash + 矛盾检测
    ├── quality_filter/              # 一致性与覆盖度关卡
    └── dataset_statistics/          # 边缘分布审计
```

## 快速开始

**从人物描述中抽取属性：**
```python
from persona.extraction import Treiver
t = Treiver()
result = t.match("senior software engineer in Silicon Valley with ML expertise")
```

**为开发采样 persona：**
```bash
uv run python persona/scripts/generate_dev_personas.py
```

**启动一次 grounding 评测：**
```bash
uv run harbor run -a persona-claude-code \
  --ak persona_path=persona/datasets/matraix-persona-1m/persona_0001.yaml \
  -p persona/validation/tasks/probe-survey_register
```

**汇总结果：**
```bash
uv run python persona/reporting/eval_grounding_job.py jobs/my_job \
  --meta configs/jobs/persona-job-recipe/my_job.meta.json
```

更多细节见 `persona/` 下各目录的 README 和 docstring。

## 相关

| 文档 | 作用 |
|-----|------|
| [手册](../README.md) | 文档首页 |
| [Persona 流水线](pipeline.md) | 策展 → coreset 构建 |
| [验证](validation.md) | persona 遵从性探针 |
| [快速上手](../quickstart.md) | 用 persona 跑任务 |
| [Application](../application/README.md) | 产品场景 |

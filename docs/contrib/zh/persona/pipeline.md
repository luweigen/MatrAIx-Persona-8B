# Persona 流水线

本页是 MatrAIx persona 语料构建过程的技术参考 —— 从 1,290 维 schema 出发，
经过数据源策展与抽取、合成生成，最后到产出已发布的 84 亿语料和 1M 公开 coreset 的后处理链。

它把此前散落在各目录 README 里的分阶段工程笔记整合到了一起。下面每个阶段都链接到实际的代码目录；
除非另有说明，命令都在仓库根目录执行。schema、Treiver 抽取器、grounding 任务和公开数据集的
面向用户的概览，见 [Persona](README.md)。

体积较大的生成产物（原始 dump、`outputs/`、`results/`、`generated/`、SQLite 库、
worker 归档、Parquet 快照）在每个阶段都被刻意 git-ignore；只有脚本、小型 fixture 和 manifest 入库。

## 流水线全景

```text
schema (1,290 dims)
  │
  ├─ curation ──────────────  attribute pool (schema construction)
  │                           existing-data sources (Wiki, Amazon, surveys)
  │
  ├─ human_extraction ──────  1,290-dim personas from real profiles (vLLM)
  │
  ├─ synthesis ─────────────  Full-DAG graph → 10B synthetic personas
  │                           visualization of the graph/schema
  │
  └─ post_process
        quality_filter ─────  contradiction rules → reject bitmaps
        deduplication ──────  human MinHash + synthetic projection dedup
        unified_dataset ────  materialize retained rows to Parquet (Persona8B)
        coreset_1m ─────────  calibrated 1M public coreset
        dataset_statistics ─  aggregate profiling for paper tables/figures
```

## Schema

1,290 维分类体系是每个阶段都要读取的契约。它位于
[`persona/schema/`](../../../../persona/schema/)：

- `dimensions.json` —— 分布在 43 个类别中的 1,290 个属性，每个都带有允许取值。
- `dimension_categories.json`、`persona_taxonomy.json`、`persona_taxonomy_mapping.csv`
  —— 类别分组和官方分类表映射（9 组 / 35 个子类别 / 1,290 个属性）。
- `render_persona_schema_taxonomy.py` —— 渲染分类体系图。

抽取、合成、去重和校准都会针对这套 schema 校验取值。概念层面的说明见
[Persona → schema](README.md#the-1290-dimension-schema)。

## 策展（Curation）

源码：[`persona/curation/`](../../../../persona/curation/)。

### 属性池

目录：[`persona/curation/attribute_pool/`](../../../../persona/curation/attribute_pool/)

把候选 persona 属性聚合、归一化、并借助 LLM 去重，最终并入 schema。
`scripts/` 存放流水线（聚合 → 归一化 → 去重 → 图准备 → 最终合并）；
`docs/` 存放方法笔记（其中 `industry_related_persona_attributes.md` 把应用领域映射到有用的
schema 属性）；`sources/` 存放小型源数据说明。

只有高置信度的 `duplicate_of` / `alias_of` 合并决策会被折叠；
相关、反向、上位/下位、冲突以及待复核的属性对仍保留为独立属性，以图的边来表示。
脚本按相对于 `attribute_pool/` 目录解析路径：输入在 `sources/`，生成的输出在被 git-ignore 的
`outputs/`（大产物策略见 `OUTPUTS.md`）。

### 既有数据策展

目录：[`persona/curation/existing_data/`](../../../../persona/curation/existing_data/)

仓库内的工具，用于从外部数据集（维基百科人物页、Amazon Reviews 2023，以及问卷/参考登记表）
构建 persona 记录，并为人工协作者打包工作。

结构：`manifests/`（源元数据）、`protocols/`（prompt/schema 契约）、`scripts/`（策展 CLI）、
`wiki_collab/` + `worker_kit/`（协作契约与拥有者侧 runner）、`samples/`/`examples/`（小型 git fixture）。

典型流程：

```bash
# 把一小份源样本拉取到被忽略的 raw/ 目录
python persona/curation/existing_data/scripts/fetch_sources.py \
  --source literature_references \
  --target-dir persona/curation/existing_data/raw

# 从清洗过的维基百科人物页 JSONL 构建本地 SQLite 档案库
python persona/curation/existing_data/scripts/build_wiki_profile_db.py \
  --clean-dir /path/to/person_pages_clean \
  --out-db /tmp/wiki-profiles.sqlite \
  --manifest /tmp/wiki-profiles.manifest.json \
  --dataset-id personabench_wiki_profiles_v1

# 构建面向 worker 的协作包（统一入口；--source wiki|amazon）
python persona/curation/existing_data/scripts/make_package.py \
  --source wiki --db /tmp/wiki-profiles.sqlite \
  --dimensions persona/schema/dimensions.json \
  --range 0:100 --out-dir /tmp/pkg_A_0_100 \
  --assignment-id A_0_100 --worker-id alice \
  --dataset-id personabench_wiki_profiles_v1 --dataset-sha256 DATASET_SHA256 --force
```

worker 返回 `results.jsonl`；用 `validate_wiki_results.py` / `merge_wiki_results.py`
（归档流程）或 `merge_collab_results.py`（普通 worker 包）来校验和合并。
Amazon 专用的辅助脚本（`select_amazon_top_reviewers.py`、`export_hf_amazon_user_histories.py`、
`infer_amazon_review_dimensions.py` 以及评分留出评估器）遵循同样的模式；
冒烟测试 fixture 在 `samples/amazon_reviews_2023/user_histories_sample.jsonl`。
小型 Nemotron 选择 fixture 在 `samples/` 下，可选的 Modal/HuggingFace 索引需要额外安装
`pip install -e ".[amazon-modal]"` 依赖。

> 不要把这个目录和 `persona/existing_data_curation/` 搞混，后者是一个独立的可导入包，由单元测试驱动。

## 真人抽取（Human extraction）

目录：[`persona/human_extraction/`](../../../../persona/human_extraction/)

从**真实**人类数据（MatrAIx wiki 人物档案）中抽取 1,290 维 persona，与合成生成相对。
该目录的 README 同时也是一份 GPU 运行手册；要点如下：

- **模型**：`Qwen/Qwen3.6-35B-A3B`（多模态混合注意力 MoE，这里只用文本模态）。
  需要 `transformers` 5.8.0 和 **vLLM ≥ 0.24.0**。
- **CUDA 坑**：torch 的 CUDA 构建版本必须与节点驱动匹配。vLLM 0.24.0 的默认 PyPI wheel
  面向 CUDA 13（`torch 2.11.0+cu130`）；在驱动为 12.9 的 H200 上必须强制安装 `cu129` wheel，
  否则 `torch.cuda.is_available()` 会是 `False`。先跑
  `nvidia-smi | grep "CUDA Version"` 确认。
- **缓存陷阱**：把每一个缓存都钉到 netscratch —— 包括 `HF_XET_CACHE`，它无视 `HF_HOME`，
  不设的话会把你的 home 目录塞满。
- **源数据**：受控的 HF SQLite `wiki/source/matraix_wiki_profiles_*.sqlite`
  （约 7.9 GB，约 213 万条 `profiles` 行）；下载到被 git-ignore 的 `data/`。
- **输出**落到 HF 数据集 `MatrAIx2026/MatrAIx-1290-extractions`
  （本仓库只保留脚本 + 一小份样本）。

运行（在仓库根目录）：

```bash
# 吞吐 / 配置扫描（见 docs/BENCHMARK.md）
python persona/human_extraction/scripts/run_bench_extraction.py --random --n-profiles 20

# 完整运行：单卡 SLURM array，可续跑（跳过已完成的 global_idx）
cd persona/human_extraction/jobs && mkdir -p sbatch_logs
NUM_SHARDS=200 sbatch -p seas_gpu  --time=2-00:00 --array=0-99%50    extract_shard.job
NUM_SHARDS=200 sbatch -p gpu_h200  --time=2-12:00 --array=100-199%50 extract_shard.job
```

每个 SLURM array 任务都是独立的单卡作业；两个 array 必须覆盖**互不相交**的分片区间。
重复执行同样的命令会补齐未完成的分片。输出为 `data/wiki/extraction_v1/shard_XXXX.jsonl`，
每个档案一个 JSON 对象，含约 1,290 个字段对象，每个带 `value`、对该人物 1–2 句的
`description`、逐字的 `evidence`、`[0,1]` 区间的 `confidence`，以及 `assignment_type`
（`direct | structured_claim | summary_inference | unsupported`）。
prompt 按 schema 的 `category` 分块（每块 ≤ 50 维）。选定的配置和质量注意事项在
`docs/BENCHMARK.md`；用 `scripts/score_personas.py` 检查和打分。

## 合成生成（Synthesis）

源码：[`persona/synthesis/`](../../../../persona/synthesis/)。一张覆盖 schema 的 Full-DAG 图
驱动合成 persona 采样；采样器和渲染器在 `persona/synthesis/scripts/`
（`sample_personas.py`、`render_personas.py`）。

### Full-DAG 100 亿级生成

目录：[`persona/synthesis/jobs/graph_10b_generation/`](../../../../persona/synthesis/jobs/graph_10b_generation/)

纯 CPU 的 SLURM 模板，把大规模合成分片生成为压缩的图 `codes.gz`
（不是渲染后的文本 —— 样本/分析时再惰性渲染）。
文件：`generate_graph_shard.job`（一个 array 任务 = 一个分片）、
`submit_graph_10b.sh`（提交包装器）、`monitor_generation.sh`（进度）。

默认输出根目录是被 git-ignore 的 `persona/synthesis/generated/<RUN_TAG>/`，
内含 `shards/*.codes.gz`、配套的 `.schema.json`，以及每分片的
`manifests/*.manifest.json`（行数、seed、字节数、sha256、耗时、主机、SLURM 元数据）。

先做基准测试（默认那套"激进"配置 48 workers × 20 并发分片假设你真的拿到了多核分配），再提交：

```bash
cd persona/synthesis/jobs/graph_10b_generation

# 小规模试跑：2 个分片 × 100 万行
TOTAL_SHARDS=2 ROWS_PER_SHARD=1000000 ARRAY_CONCURRENCY=2 \
  CPUS_PER_TASK=48 WORKERS=48 TIME=0-01:00 RUN_TAG=full_dag_dryrun_2m \
  ./submit_graph_10b.sh

# 完整 100 亿：100 个分片 × 1 亿行
TOTAL_SHARDS=100 ROWS_PER_SHARD=100000000 ARRAY_CONCURRENCY=20 \
  CPUS_PER_TASK=48 WORKERS=48 MEM=128G TIME=0-06:00 RUN_TAG=full_dag_10b_20260703 \
  ./submit_graph_10b.sh
```

存储估算经验值：每个 persona 约 404 压缩字节 ⇒ 100 亿约 4 TB
（只存 codes 建议留 6–8 TB，如果还要一份 Parquet/分析副本则更多）。
分片作业会跳过 `.codes.gz` 和 `.schema.json` 已存在且非空的分片来续跑，
所以用同样的 `RUN_TAG`/数量重新提交只会跑缺失的分片。
用 `./monitor_generation.sh <RUN_TAG> <SLURM_JOB_ID>` 监控。

### 可视化

目录：[`persona/synthesis/visualization/`](../../../../persona/synthesis/visualization/)

Full-DAG 图和 schema 的静态视图（不入库 —— 需要时重新生成）。在仓库根目录运行：

```bash
# 交互式节点-连线视图（读取 persona/synthesis/graph/full_dag.json + schema）
uv run python persona/synthesis/scripts/render_graph_visualization.py
# → persona/synthesis/visualization/full_dag_overview.html

# 出版级的 schema 双环弦图
uv run --extra viz python persona/synthesis/scripts/render_persona_schema_chord.py
```

概览 HTML 内嵌了图数据（搜索/过滤/缩放控件，X 轴按拓扑序，Y 轴按类别，节点大小按度数）。
弦图与分类表对齐（35 个子类别，按其 9 个父组着色）；没有 `category` 的潜在/辅助节点被排除，
所以图恰好覆盖 1,290 个真实属性。不要手工编辑生成的
`full_dag_overview.html` / `persona_schema_chord.{png,pdf}` —— 重新生成它们。

## 后处理（Post-processing）

源码：[`persona/post_process/`](../../../../persona/post_process/)。这条链把原始合成 codes
加上真人抽取产物变成已发布的语料。它是**非破坏性**的：每个阶段发出每分片的拒绝位图，
而不是重写那约 4 TB 的源 codes。下文报告的数字来自各目录中记录的、经过审计的生产运行。

### 质量过滤

目录：[`persona/post_process/quality_filter/`](../../../../persona/post_process/quality_filter/)

按 `contradictions.json` 中保守的分类矛盾规则扫描全部六种 persona 产物。
每个源分片产出 `*.reject.bits`（每行一个小端打包位；`1` = 拒绝）和
`*.report.json`（来源信息、总数、逐规则计数）。合成分片直接从 nibble 打包的 codes 检查；
真人 JSONL 从已填充的 `fields` 检查（缺失/无支撑的字段永远不会触发矛盾）。

```bash
cd persona/post_process/quality_filter/jobs && ./submit_all.sh
```

array 成功后，一个依赖作业会校验所有分片报告，并写出带数据集级和全局拒绝计数的 `summary.json`。

### 去重

目录：[`persona/post_process/deduplication/`](../../../../persona/post_process/deduplication/)

它把两件事分开。**去重**移除完全/近乎相同的 persona；随后**多样性选择**确定性地
削减稠密区域，直到语料达到发布目标规模。

- **真人产物**（约 229 万行）：精确的 128 位规范哈希总是合并；MinHash LSH
  （64 个置换，8 band × 8 row）生成候选，候选必须达到签名一致度阈值
  （默认 0.95 → ≥ 61 个分量相等）。签名与阈值无关且可复用，所以改阈值只需重跑合并这一步。
- **合成产物**不用 MinHash —— 稠密的 1,290 码向量需要的是加权汉明相似度
  `S(x,y)=Σ wᵢ·1[xᵢ=yᵢ]/Σ wᵢ`。取而代之的是一个可复现的**坐标投影**：
  选取 ≤ 16 个字段（按图先验熵降序、跨类别轮转选取），精确编码进一个 `uint64`。
  一次投影基数试点用可合并的 HyperLogLog 草图（精度 20，相对误差约 0.102%）来挑出
  安全高于目标的最窄投影宽度，随后的生产遍历为每个投影桶保留一个确定性的幸存者。
  投影相等只是一个多样性分桶，不是对完整向量相似性的断言。

跑试点：

```bash
cd persona/post_process/deduplication/jobs && ./submit_projection_pilot.sh
```

经审计的生产运行由真人去重结果推导出合成目标（`8,400,000,000 − human_dedup_kept`），
并用确定性的 64 位优先级截断精确控制总量（一个 65,536 桶的直方图不必对全部幸存者排序
就能定位边界桶），验证 `target_met: true`。该目录的 README 记录了完整的逐阶段账目、
SLURM 作业 ID 和验收标准。

### 统一数据集（Persona8B）

目录：[`persona/post_process/unified_dataset/`](../../../../persona/post_process/unified_dataset/)

把过滤后、去重后的语料物化为一个物理 Parquet 数据集 —— 每个保留下来的 persona 都被写出，
因此下游读取既不需要原始的 100 亿 codes，也不需要拒绝位图。
逐文件的说明见该目录的 `CODE_INDEX.md`。

统一后的列包括 `source`、`source_row_index`、`source_record_id`、
固定 645 字节的 `attributes` 向量（每字节两个 4 位码，对应 1,290 个维度）、
可选的 162 字节 `null_bitmap`、用于码本之外遗留值的稀疏 `attribute_overrides`、
`has_description` + 稀疏 `descriptions`、稀疏 `grounding`（证据/置信度/赋值类型），
以及 `metadata_json`。合成 persona 是没有描述的骨架。

输出结构为 `results/<run>/data/<source>/**/*.parquet`，配套每任务的 `reports/*.json`、
`persona_codes.schema.json` 和 `manifest.json`；合成文件每个 ≤ 500 万行。
已发布的快照镜像在 Hugging Face（`MatrAIx/Persona8B`）。
2026-07-20 验收的快照是刻意的**部分**发布（一个 Wiki 物化任务在数值字符串置信度转换上失败）；
它的 `manifest.json` 带有 `release_status: incomplete_accepted_as_is`，
且每个被接受的 Parquet footer 在上传前都对照统一 Arrow schema 校验过。

<a id="1m-coreset"></a>
### 1M coreset

目录：[`persona/post_process/coreset_1m/`](../../../../persona/post_process/coreset_1m/)

构建公开的 **MatrAIx Persona 1M** —— 一份确定性、质量过滤、去重的 1,000,000 行 coreset
（60 万源自真人 / 40 万合成）。通过 SLURM 作业构建并定稿：

```bash
cd persona/post_process/coreset_1m/jobs
REPO_ROOT=… PYTHON_BIN=… INPUT_ROOT=… CODEBOOK=… OUTPUT=… sbatch build.job
```

`build_coreset.py` 读取 `targets.json`；`finalize.py` 写出发布用的 `RESULTS.md`、
`audit.json` 和数据集卡片 README（由 `coreset_dataset_card.md` 生成）。

**校准方法** —— 针对观测到的边缘分布做带约束的无放回校准，而不是针对完整的未观测联合分布：

1. 应用上游矛盾过滤和 0.95 MinHash 去重。
2. 纳入五个较小真人数据源保留下来的每一行；针对有证据支撑的全局边缘目标校准 Wiki 部分。
3. 把每个全局目标转换成**合成残差**，让合成行补足真人覆盖的缺口：对维度 `d` 的取值 `v`，
   `r_dv = p_dv·(H_d + 400,000) − h_dv`；负残差被裁剪，裁掉的质量作为不可行性上报（绝不隐藏）。
4. 每个候选有一个**共享**采样权重，沿 年龄 → 地区 → 性别认同 → 城乡 的顺序乘性更新
   （`w_i ← w_i·T_dv/E_dv`），并迭代（≤ 200 轮），因为每一轮都可能扰动先前的边缘分布。
   期望计数使用固定样本量的纳入概率 `π_i = 1 − e^(−t·w_i)`，其中 `t` 由 `Σ π_i = n` 解出。
5. 用**确定性指数竞速**把权重转成精确规模的样本：优先级 `q_i = −log(U_i)/w_i`，
   `U_i` 由 seed 和稳定行 ID 导出；取最小的 `n` 个。这与输入顺序无关且可复现（seed `20260720`）。

缺失值从不插补。校准对自身的适用范围是诚实的：硬证据是 2024 年全球人口数据，用于
`age_bracket`、`region`（带有文档化的 crosswalk）、`gender_identity`
（联合国只锚定 Woman/Man；小尾部是 schema 先验 —— 中等置信度）和 `urbanicity`
（世界银行/联合国城市化率 —— 中等置信度）。语言维度刻意**不**做硬校准。
`audit.json` 和 `RESULTS.md` 报告各维度的目标 vs 达成占比、绝对误差、已知/缺失计数、
被裁剪的残差质量，以及合成候选的来源。

发布的 Parquet 使用与统一数据集相同的打包表示（645 字节 `attributes`、`null_bitmap`、
稀疏 overrides/descriptions/grounding）；10 个 10 万行的 Zstandard 分片，
配一个记录精确计数、字节大小和 SHA-256 哈希的 `manifest.json`。
配置、下载和 Playground 用法见
[Persona → 公开 coreset](README.md#public-coreset-matraix-persona-1m)。

### 数据集统计

目录：[`persona/post_process/dataset_statistics/`](../../../../persona/post_process/dataset_statistics/)

对六种 persona 产物只做一次剖析，把紧凑的聚合结果缓存下来，以便快速做论文分析和绘图。
`profile_datasets.py` 是流式剖析器（写出 `results/dataset_statistics.json` 以及
`dataset_summary.csv`、`category_summary.csv`、`dimension_summary.csv`）；
`dataset_statistics.ipynb` 只读缓存，把表格/图形渲染到 `results/images/`。
`results/` 缓存是生成的，不入库。

覆盖策略避免重新扫描那约 3.7 TB 的合成数据（计数取自 100 亿的 manifest）；
Wiki 使用确定性分层采样（由样本推导出的指标会标注为估计值）；
Amazon、Stack Overflow、PRISM 和 GSS 则全量扫描。

```bash
# 开销大的阶段 —— 只在源数据变化时跑
python persona/post_process/dataset_statistics/profile_datasets.py

# 只刷新选定产物，其余保持缓存
python persona/post_process/dataset_statistics/profile_datasets.py \
  --products wiki --merge-existing
```

然后重跑 notebook，几秒即可完成。

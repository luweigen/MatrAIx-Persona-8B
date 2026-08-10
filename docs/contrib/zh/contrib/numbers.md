# 项目里的数字：原始数据、10B 合成、8.4B 语料与 1M Coreset

本文回答两个问题：**(1) 项目依赖的原始数据从哪来、什么结构、有多少？项目标题里的
"8B" 和文档里的 Persona "1M" 是什么关系？(2) 10B 条 Full-DAG 合成数据具体是怎么
合成的，有什么根据？** 所有结论只取自 main 分支的代码与文档（`README.md`、
`docs/persona/README.md`、`docs/persona/pipeline.md`、`persona/` 各目录的清单、
脚本与已提交产物），不涉及 `docs/contrib/` 下的其他分析文档。

## 0. 结论速览

- 一切建立在 **1,290 维分类学 schema** 上（`persona/schema/dimensions.json`，
  9 大组 / 35 子类）。原始数据分两路：**约 229 万条人类真实数据**（Wikipedia、
  Amazon、Stack Overflow、GSS/WVS、PRISM、真人问卷）和 **100 亿（10B）条
  Full-DAG 合成数据**。
- 合成不是 LLM 生成文本，而是在一张**概率图**（1,308 节点、6,999 条有向边、
  54 个完整 CPT、数百个条件掩码）上做**向量化前向采样**，产物是整数编码行。
  图的数字来自 UN WPP 2024、ACS PUMS、GSS、WVS、Stack Overflow 调查等
  13 个真实统计源的校准。
- **8B（准确说 8.4B）是发布语料的目标规模**，不是原始数据量：10B 合成 + 229 万
  人类行经质量过滤和去重后，合成保留数被精确定为 `8,400,000,000 − 人类去重保留数`，
  凑成 84 亿总量（HF: `MatrAIx/Persona8B`）。
- **1M 是从 8.4B 中确定性校准抽样的公开核心集**：60 万人类溯源 + 40 万合成
  （HF: `MatrAIx2026/MatrAIx_Persona_1M_Public_Release`），种子 `20260720`，
  可复现。

## 1. 原始数据的来源、结构与数量

### 1.1 人类真实数据（human-grounded）

来源清单在 `persona/curation/existing_data/manifests/`（30 余个 JSON），
抽取与协作打包脚本在同目录 `scripts/`。主要人源与其在 1M coreset 中的最终行数
（`docs/persona/README.md` §Curation and Data Sources）：

| 来源 | 原始规模 | 1M 中行数 | 说明 |
|---|---|---:|---|
| Wikipedia 人物页 | 门控 HF SQLite ~7.9 GB、**约 213 万条 profile**（文档另处称从 ~190 万抽取档案校准采样） | 323,438 | `persona/human_extraction/`：Qwen MoE 经 vLLM 批量抽成 1,290 维，每字段带 value / evidence / confidence / assignment_type |
| Stack Overflow 开发者调查 | 全量扫描 | 113,120 | 问卷字段 crosswalk 映射 |
| Amazon Reviews 2023 | top reviewer 评论史 | 97,915 | 从用户评论历史推断维度 |
| GSS / World Values Survey Wave 7 | 全量扫描 | 63,532 | 问卷 crosswalk |
| PRISM Alignment | 全量扫描 | 1,487 | 对齐访谈 |
| Real Human Survey | 直接采集 | 508 | 真人问卷 |

人类路线抽取后合计**约 229 万行**（`docs/persona/pipeline.md` 去重节记载
~2.29M rows）。"human-grounded" 指源自真实档案/历史/问卷记录，**不**保证每个
抽取属性都是核实过的事实——模型抽取有错误率，问卷映射依赖 crosswalk 质量。

manifests 里其余 20 多个数据集/心理量表（HEXACO、BFI-2、Schwartz values、
DOSPERT、Nemotron Personas、PersonaChat、Tencent PersonaHub 等）主要用于
**构建属性池即 schema 本身**（`persona/curation/attribute_pool/`：聚合 →
归一化 → embedding+LLM 去重 → 图准备 → 合并），不直接产出 persona 行。

### 1.2 统一行结构

`persona/post_process/unified_dataset/` 定义的物理结构（Parquet）：

- `source` / `source_row_index` / `source_record_id` — 溯源；
- `attributes` — 固定 645 字节向量，每字节两个 4-bit 码，编码 1,290 维；
- `null_bitmap` — 162 字节缺失位图（**缺失从不插补**）;
- 稀疏 `attribute_overrides`（码表外遗留值）、`descriptions`、
  `grounding`（evidence / confidence / assignment type）——仅人类来源有，
  合成行是无描述的骨架；
- `metadata_json`。

仓库只保留脚本、清单、小样例；raw dump、codes、Parquet 本体全部 git-ignore，
发布件在 Hugging Face。

## 2. 10B Full-DAG 合成：具体怎么合成

代码与产物：`persona/synthesis/`（采样器 `sampler/`、图 `graph/full_dag.json`、
方法文档 `docs/sampling-method.md`、质量文档 `docs/quality-control.md`、
生产作业 `jobs/graph_10b_generation/`、已提交质量报告 `reports/`）。

### 2.1 图是什么

`graph/full_dag.json`（~24.8 MB，版本 `v4.4_developer_extension`，已提交）是
一张覆盖整个 schema 的**类型化混合关系图**，静态合成时编译成 BN 风格的有向
proposal：

- **1,308 个节点** = 1,290 个真实 schema 维度（`emit:true`）+ 18 个隐藏/辅助
  节点（`emit:false`，如 latent 模块，不进入输出）;
- **6,999 条有向 proposal 边**，其中 6,830 条带 pairwise CPD（成对条件分布
  `P(X_i | X_p)`）;
- **54 个完整 CPT 覆盖层**（多父节点联合条件表 `P(X_i | X_pa)`，共 17,645 行），
  可声明 `replace_pairwise_parent_edges=true` 避免与成对边重复计数;
- **数百个条件掩码**（质量报告计 524）做局部一致性约束：`bad_values`
  （乘 0 = 硬禁止）、`downweight_values`（软惩罚）、`preferred_values`
  （适用性门控）;
- `age_bracket`、`region`、`gender_identity`、`urbanicity`、
  `socioeconomic_band` 被保护为**生成根节点**，直接锚定全球先验。

### 2.2 采样数学（`docs/sampling-method.md`）

按 `topological_order` 做**向量化前向采样**。对目标节点 `X_i` 的候选值 `v`：

```text
log q_i(v) = log P0_i(v)                                  ← 节点基础先验
           + γ_i · Σ_pairwise w_e [log P_e(v|x_p) − log P0_i(v)]
           + γ_i · Σ_full_cpt  w_c [log P_c(v|x_pa) − log P0_i(v)]

γ_i = 1 / max(1, sqrt(Σ_j w_j²))                          ← 收缩项
```

即每个父节点的证据以 log-odds 偏移形式叠加在先验上；收缩项 γ 防止多父密集
节点的分布被"乘积专家"效应过度锐化（图元数据显示 worldview 类节点还额外把
成对边权重 cap 在 0.04、CPT 权重 cap 在 0.10）。条件掩码在抽签前乘到
proposal 上，然后按逆 CDF 抽样——硬掩码保证违规组合概率恰为 0。

产物是**整数编码行**：每维一个 ≤15 的类别码，nibble 打包（两码一字节，
`sampler/sampler.py` `_pack_nibbles`），不渲染文本；需要文本时用
`render_personas.py` / `decode_persona_codes.py` 惰性渲染。

### 2.3 生产规模（`jobs/graph_10b_generation/`）

- CPU-only SLURM 阵列：**100 shards × 1 亿行 = 100 亿（10B）行**，
  每 shard 一个阵列任务（48 workers），输出 `shards/*.codes.gz` +
  `.schema.json` + 每 shard `manifest.json`（行数、seed、字节数、sha256、
  耗时、主机、SLURM 元数据）;
- 压缩后约 **404 字节/条 ⇒ 10B ≈ 4 TB**（codes-only）;
- 作业幂等可续跑：已存在且非空的 shard 自动跳过;
- 单进程采样吞吐 ~25k 行/秒（质量报告实测）。

## 3. 合成的根据（grounding）

### 3.1 数字校准自 13 个真实统计源

图元数据（`full_dag.json` → `raw_calibration`）记录：56 个完整 CPT
（12,333 行）由原始微数据/统计表校准（平滑强度 8.0），来源为：

> ACS PUMS 2024 1-yr（美国社区调查）、BLS OEWS May 2025（职业就业与工资）、
> CLDR、Glottolog（语言）、GSS 1972–2024、ILOSTAT、O*NET 30.3（职业属性）、
> Pew NPORS 2025、Pew RLS 2023–2024（宗教）、Stack Overflow Survey 2025、
> UN WPP 2024（人口）、World Bank WDI（城市化）、WVS Wave 7。

方向约定与真实因果一致：`region → primary_language → english_proficiency/lang_*`、
`region → demo_ethnicity_broad`、`region → demo_religion_affiliation → religiosity`。
教育、tech_savviness、life_stage、子女、家庭规模、role_function、seniority、
years_experience 等高漂移模块被替换为结构化 CPT。

### 3.2 证据分级是诚实的

6,830 条成对边逐条标注了证据级别（`pairwise_evidence_annotation`）：

| 证据级别 | 边数 | 含义 |
|---|---:|---|
| `raw_direct` | 153 | 直接由原始微数据估计（如 SO 调查） |
| `raw_projected` | 4 | 由完整 CPT 投影 |
| `manual_structural_prior` | 406 | 人工结构先验 |
| `schema_semantic_prior` | 5,254 | schema 语义先验（占大多数） |
| `weak_heuristic` | 167 | 弱启发式 |

即**只有 ~2% 的成对关系是 raw 数据直接支撑的**，大部分是语义先验——图元数据
明确写道："世界校准的边际分布本身并不使一条成对关系成为 raw-backed"。此外
raw CPD 做过平滑消零（573 个 0 单元、116 个 1 单元全部消除），避免确定性行。

### 3.3 质量控制（`docs/quality-control.md` + 已提交报告）

- **静态校验**：无环、拓扑序有效、无重复节点/边、所有先验与 CPT 行归一化、
  引用完整（`scripts/validate_graph.py`）;
- **10,000 样本审计**（`reports/full_dag_quality_10000.md`，seed 42）：
  硬一致性问题 **0 条**，任何级别被标记的仅 16 条（0.16%，全是软性
  finance 规则）；根节点边际相对先验的 TVD 很小（region 0.015、age 0.015、
  gender 0.006、urbanicity 0.007）——即根节点忠实复现全球人口分布，
  非根节点的漂移是父节点条件化的**预期**结果;
- 已知缺陷也如实记录：`domain` / `role_function` 没有 "Not applicable" 值，
  非就业 persona 仍可能带具体行业/职能标签。

### 3.4 为什么是 10B 而不是直接 8.4B

10B 是**带余量的原料池**：下游质量过滤（矛盾规则 reject bitmap）和投影去重
会淘汰一部分行，且 coreset 校准需要从充足的候选中挑合成残差。整条后处理链
是非破坏性的——各阶段只写每 shard 的拒绝位图，从不重写 4 TB 源码流。

## 4. "8B" 与 "1M" 的关系

三个数字是同一条流水线的三个阶段：

```text
原始来源:  ~229 万人类行  +  100 亿(10B) Full-DAG 合成行
        │
        │  质量过滤: contradictions.json 矛盾规则 → 每 shard reject bitmap
        │  去重:    人类 MinHash LSH(0.95) ；合成 ≤16 维熵选坐标投影 → uint64 桶
        ▼
Persona8B ≈ 84 亿(8.4B) 发布语料            ← 仓库标题的 “8B”
        │    合成保留数 = 8,400,000,000 − 人类去重保留数
        │    (64-bit 确定性优先级截断精确凑数, target_met: true)
        │    HF: MatrAIx/Persona8B  (2026-07-20 快照, 标注 partial release)
        │
        │  校准抽样: UN WPP 2024 / World Bank 边际目标
        │    (age_bracket · region · gender_identity · urbanicity,
        │     targets 在 persona/post_process/coreset_1m/targets.json)
        │    合成残差 r_dv = p_dv·(H_d+400,000) − h_dv 补人类覆盖缺口
        │    确定性指数竞赛抽样, seed 20260720
        ▼
Persona 1M = 100 万行公开 coreset            ← 文档中的 “1M”
        60 万人类 (Wiki 323,438 / SO 113,120 / Amazon 97,915 /
                   GSS+WVS 63,532 / PRISM 1,487 / Survey 508)
      + 40 万合成
        HF: MatrAIx2026/MatrAIx_Persona_1M_Public_Release
        (10 × 100K 行 Zstandard Parquet + manifest)
```

一句话：**8B 不是原始数据量，而是从 10B 合成 + 229 万人类数据过滤去重后刻意
定在 84 亿的发布规模；1M 是从这 8.4B 按 2024 全球人口边际分布确定性校准抽出
的公开核心集**——60% 人类溯源、40% 合成补偿,校准只对有硬证据的四个维度负责
（语言刻意不硬校准），缺失值从不插补，不可行的残差质量在 `audit.json` 里
如实上报。

## 5. 数字速查表

| 数字 | 是什么 | 出处 |
|---|---|---|
| 1,290 | schema 维度数（1,308 图节点中 emit 的部分） | `persona/schema/dimensions.json` |
| ~2.13M | Wikipedia 源 profile 行数（~7.9 GB SQLite） | `docs/persona/pipeline.md` §Human extraction |
| ~2.29M | 人类抽取产物总行数（去重输入） | `docs/persona/pipeline.md` §Deduplication |
| 10B | Full-DAG 合成原料池（100 shard × 100M，~4 TB codes） | `persona/synthesis/jobs/graph_10b_generation/` |
| 8.4B | 发布语料 Persona8B 的精确总量目标 | `docs/persona/pipeline.md` §Deduplication / §Unified dataset |
| 1M | 公开 coreset（600K 人类 + 400K 合成） | `persona/post_process/coreset_1m/` · `docs/persona/README.md` |

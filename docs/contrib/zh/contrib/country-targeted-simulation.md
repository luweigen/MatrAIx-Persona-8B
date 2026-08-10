# 以特定国家居民为目标的仿真：现状分析与改造方案

本文回答一个具体问题：**如果想让一次仿真的 cohort 是"某个国家的居民"，现在能做到什么程度，
差距在哪里，需要改哪些代码。** 阅读前提是 `sim-internal.md`（尤其 §3 cohort 选择与 §8
人群代表性）。

## 0. 结论速览

- 数据集内**没有国家字段**。结构化地理最细是 `region`（10 个宏区域），校准锚点也只到 region。
- 不改代码，今天有三条路：**美国居民用 `--sources gss`**（唯一有真实居住国的人源）；
  其他国家用 **region + 语言维度做代理过滤**（部分国家可近似分离，部分原则上分不开）；
  以及用**恢复出的 wiki 国籍数据构造显式 cohort**（但那是名人的国籍，不是居民样本）。
- 要让 "country" 成为一等公民维度，改动集中在 Playground 的 1M 池服务层
  （sidecar 衍生列 + 倒排索引 enrich + cohort 落盘），**提示词渲染层不用改**——
  额外维度会自动进入 persona 叙事的 "Other attributes" 一节。
- 真正意义上的"某国居民人群"需要**按国家重做校准目标**（Level 3），本质是把
  `build_coreset.py` 的全球 targets 换成单国 targets 重跑残差合成。

## 1. 现状：数据里"国家"在哪里

`persona_codes.schema.json` 的 1,290 个打包维度中没有国家；`targets.json` 只锚定
`age_bracket` / `region` / `gender_identity` / `urbanicity`。按源逐一看：

| 源 | 国家信息 | 说明 |
|---|---|---|
| gss（63,532） | **有**（隐式） | GSS 定义上全部是美国居民——唯一真实"居住国"人源 |
| wiki（323,438） | **可恢复** | 管线抓取了 Wikidata P27 国籍，但只用于折算 region 后丢弃（`fetch_wikipedia_persona_seeds.py:441`）；`metadata_json` 保留 QID，`recover_wiki_citizenship.py` 已将其回连为 `release/derived/wiki_country.jsonl.gz`。国家分布数字见 `sim-internal.md` §8 |
| stackoverflow（113,120） | 理论可回连 | 原始 SO 调查有 Country 列，`metadata_json.user_id` 可反查，但原始数据不在仓库内 |
| prism（1,487） | 已丢失 | 原始 PRISM 有出生国/居住国，落盘时只保留 region |
| amazon（97,915） | 无 | 只有匿名 user_id |
| synthetic（400,000） | **原则上不存在** | Full-DAG 没有国家节点，合成行从未有过国家真值 |

检索链路（决定过滤能力的代码路径）：`generate_application_job.py` 的
`--sources` / `--filter dim=value` / 任务 `persona_strategy.json` →
`build_retrieval_plan()`（`application/scripts/persona_retrieval.py:130`）→
`sample_production_1m()`（`backend/service/persona_1m_pool.py:552`）→
优先走 `postings.sqlite` 倒排索引（`(field_id, value) → row_ids`，
`persona_1m_index.py`），否则拒绝采样/顺序扫描（`_matches_filters`，
`persona_1m_pool.py:240`）→ `materialize_cohort()` 把选中行落盘为 persona YAML。
过滤只作用于 `source` 列和解码后的 `dimensions` —— **所以国家想可过滤，就必须出现在
这两者之一**。

`persona_id` 是 `sha1("{source}:{source_row_index}")[:12]` 加源前缀
（`persona_1m_pool.py:155`），从 derived 数据反推 persona_id 时注意用
`source_row_index`（源内行号）而不是 release 全局行号。

## 2. 今天就能做的（不改代码）

### 2.1 美国居民：`--sources gss`

```bash
python application/scripts/generate_application_job.py \
  --task application/tasks/<task> \
  --dataset persona/datasets/matraix-persona-1m \
  --sources gss --sample-size 200 --seed 42
```

63,532 行真实 GSS 受访者，居住国确定为美国，其余维度全部来自观测值
（`metadata_json.observed`）。这是目前唯一"国家 + 居民 + 真人"三者齐备的配置。
局限：GSS 本身是美国成年人抽样，年龄下限 18，且这些行的维度覆盖远少于 1,290 维全集。

### 2.2 其他国家：region + 语言的代理过滤

`--filter` 可以组合任意打包维度。区分度取决于 region × 语言在目标国家上是否近似单射：

| 目标 | 近似过滤 | 纯度 |
|---|---|---|
| 日本 | `region=East Asia` + `lang_japanese=Native`* | 高 |
| 巴西 | `region=Latin America` + `lang_portuguese=Native` | 高 |
| 芬兰 | `region=Western Europe` + `lang_finnish=Native` | 高 |
| 印度 | `region=South Asia` + `lang_hindi/lang_tamil/… ∈ Native` | 中（南亚多国共享语言） |
| 美国/英国/澳洲 | region 三分（North America / Western Europe / Oceania） | 中（加拿大混入北美，等等） |
| 阿根廷 vs 墨西哥 | 不可分（同 region 同语言） | — |
| 德国 vs 奥地利 | 不可分 | — |

\* 语言维度的具体取值以 `persona/schema/dimensions.json` 为准。

两条硬告诫：(1) 对合成行，语言值本身来自 schema 先验而非测量——§8 明确指出 CLDR
被有意排除在硬校准之外，所以"合成行里说芬兰语的人"的其余属性组合是 DAG 作者的
先验；(2) 代理过滤定义的是"该区域说该语言的人"，不是"居住在该国的人"——侨民、
第二语言者都会混入或漏掉。

### 2.3 wiki 国籍显式 cohort

`release/derived/wiki_country.jsonl.gz`（`recover_wiki_citizenship.py` 产物）给出
每条 wiki 行的国籍。选出目标国行 → 反推 persona_id →
`materialize_production_1m_persona_ids()`（`persona_1m_pool.py:978`）落盘 cohort →
`--persona-ids` 或 `--dataset <cohort pool>` 运行。

这条路的样本**不能当居民样本用**：wiki 行是维基百科名人——国籍是 P27
（公民身份，非居住地），人群偏公众人物，且包含大量历史人物。它的正确用途是
"该国文化背景的公众人物视角"，或给 Level 3 提供该国的人源校准行。

## 3. 改造方案：让 country 成为一等公民

### Level 1 —— 衍生 sidecar + cohort 脚本（零服务代码改动）

现状已完成一半：`recover_wiki_citizenship.py` 生成 derived 数据。补一个
`build_country_cohort.py`（建议放 `application/scripts/`）：

1. 读 `derived/wiki_country.jsonl.gz`，按目标国过滤（支持 ISO 名单/别名归一，
   处理历史政体：German Empire → Germany 等需要一张人工映射表）；
2. 用全局行号回查 parquet 拿 `source_row_index`，算 persona_id；
3. 调 `materialize_production_1m_persona_ids()` 落盘 cohort，并在每个 persona YAML 的
   `dimensions` 里**写入 `country: <名称>`** —— 渲染层无需改动：
   catalog 之外的维度会进入叙事的 "Other attributes" 一节
   （`src/matraix/persona_dimension_catalog.py:291-293`），persona 提示词里就会出现
   `- Country: Finland`。

### Level 2 —— country 进入过滤与索引

目标：`--filter country=Finland` / `persona_strategy.json` 的
`dimensionFilters.country` 直接可用。国家约 200 个取值，**放不进打包 schema**
（attributes 是 4-bit nibble 编码，每维最多 15 个值 + null），所以必须走 sidecar：

1. **sidecar 存储**：`release/derived/country.parquet`（全局 row_id → country），
   wiki 行来自 P27，gss 行恒为 United States，其余为 null。
2. **索引**：给 `postings.sqlite` 追加 `country` postings。已有精确先例——
   `enrich_source_postings()`（`persona_1m_index.py`，由
   `build_persona_1m_indexes.py --enrich-source` 调用）就是在既有索引上追加
   source postings 而不全量重建；照抄成 `--enrich-country`。
3. **过滤路径**：`sample_row_ids_with_index()` 把 `country` 当普通 (field, value)
   posting 查即可；慢路径 `_matches_filters()`（`persona_1m_pool.py:240`）需要在
   解码行上带上 country——在 `_decode_batch_rows()` 之后按全局行号从 sidecar 补一列，
   或直接约定：带 country 过滤的请求必须走索引路径，慢路径报错。
4. **落盘**：`materialize_cohort()`（`persona_1m_pool.py:662`）把 country 并入
   `dimensions`，从而进 YAML、进提示词、进 §7 的 `groupByPersonaDimensions`
   交叉表——分析端"按国家分组"就自动可用。
5. 可选：前端 `types.ts` 的过滤维度清单、`PERSONA_CARD_DIMENSIONS`
   （`persona_1m_pool.py:30`）加 `country` 展示。

改动面小（两个服务文件 + 一个索引脚本），且对没有 country 的行为零影响。
但要在文档里写明：**这个过滤器只覆盖 wiki+gss（约 39% 的行），且语义是
"国籍（名人）∪ 美国居民（GSS）"**，不是全池的居住国。

### Level 3 —— 国家校准的合成人群（真正的"某国居民"）

如果要求是"人口结构意义上的芬兰居民 500 人"，上面都不够——需要按国家重做
`build_coreset.py` 的校准，本质是把全球 targets 换成单国 targets：

1. **targets_<iso>.json**：`age_bracket`（UN WPP 该国年龄结构）、`gender_identity`
   （UN WPP 该国性别比 + schema 尾部）、`urbanicity`（World Bank 该国城乡 +
   组内 schema 先验）、`region` 固定为该国所属区域。
2. **人源部分**：该国国籍的 wiki 行（来自 derived 数据）；美国另加 GSS。
   其余源无法按国家归属，不参与。
3. **合成部分**：`residual_targets()` 的逻辑原样适用——对该国 targets 计算人源
   残差，从 Full-DAG 合成候选里按残差目标校准采样。语言、文化维度需要为该国
   人工设定生成先验（例如芬兰：`lang_finnish` 高、`lang_swedish` 次之），
   这是新增的人工工作量，且没有测量数据背书。
4. **落盘**：作为独立 pool（`persona/datasets/<iso>-cohort/`）或 1M 的 cohort 子集，
   每行 `dimensions.country` 固定为该国。

有效性天花板要在结果文档里原样继承 §8 的告诫，并且更强：单国尺度上，
边缘分布可以锚定（UN/World Bank 有单国数据），但**联合结构仍然 87.8% 是
schema 先验**——"芬兰农村中年男性的价值观 × 媒介消费组合"依旧是 DAG 作者的
信念，不是芬兰调查数据。若目标国有本国概率抽样调查可用（如欧洲的 ESS、
非洲的 Afrobarometer——仓库里已有 `afrobarometer` crosswalk 脚本），把它作为
该国的人源行接入，是唯一能实质提高联合结构可信度的路径。

## 4. 有效性边界（任何国家定向结论都应声明）

1. **国籍 ≠ 居住**：P27 是公民身份；跨国名人、流亡者、双重国籍会系统性错分。
2. **名人偏置**：wiki 行的职业/教育/知名度分布与该国普通居民完全不同。
3. **历史人物**：wiki 池含已故与前现代人物，年龄维度来自出生年推算，
   "居民"语义进一步失效。
4. **合成行无国家真值**：任何给合成行赋国家的做法（Level 3）都是先验建模，
   应在报告里与人源行分开陈述。
5. **交叉维结论**：§8 的规则原样适用——单校准维度的结论有支撑，
   跨维相关测的是 DAG 先验。

## 5. 建议路线

| 阶段 | 动作 | 产出 |
|---|---|---|
| 短期 | 用 §2 的三条配方跑起来；`build_country_cohort.py` 落地 Level 1 | 可复现实验，明示局限 |
| 中期 | Level 2：sidecar + postings enrich + cohort 并入 country | `--filter country=X` 一等可用，分析端可按国分组 |
| 长期 | Level 3：单国 targets + 该国调查数据（ESS/Afrobarometer）接入人源 | 人口结构意义上的国家居民 pool |

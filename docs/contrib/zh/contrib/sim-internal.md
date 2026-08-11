# 仿真内部机制

一次仿真到底是怎么执行的：启动了什么、有多少个 agent 以什么模式运行、
每个 agent 的 prompt 是怎么拼出来的，以及最后产出了什么数据。

这是面向贡献者的文档，与 [Environment](../environment/README.md)（讲*怎么跑*一个作业）和
[Persona 流水线](../persona/pipeline.md)（讲 persona *从哪来*）互为补充。
下文每一条结论都追溯到了实现它的代码。

---

## 1. "一次仿真"是什么

一次仿真就是一个 **job（作业）**：一批彼此独立的 **trial（试次）**，
每个试次把一个 persona 和一个任务配对，在各自的环境里跑到结束。
没有全局时钟，试次之间也没有交互 —— 人群层面的效应是在事后的聚合阶段，
通过按 persona 维度对试次结果分组恢复出来的。

```text
persona 池 ──采样──▶ N 个 persona
                            │
任务目录 ───────────────────┼──▶ job YAML ──▶ harbor run
                            │                    │
                            │            ┌───────┴────────┐  (n_concurrent_trials)
                            │         试次 1  …  试次 N
                            │            │                │
                            └────────────┴─ persona agent ─┴──▶ artifacts
                                                 │
                                            verifier ──▶ structured_output.json + reward
                                                 │
                                          aggregation.json（作业级）
```

三类输入被严格分开，第 4 节的 prompt 组装正是建立在这个分离之上：

| 输入 | 所在位置 | 回答的问题 |
|---|---|---|
| Persona | `persona/datasets/…/persona_NNNN.yaml` | 模拟用户*是谁* |
| 任务 | `application/tasks/<name>/` | 他们*要做什么* |
| 环境 + agent | `environment/` | *怎么*执行 |

---

## 2. 频度与模式

### 没有调度器

本仓库里没有任何东西按定时器跑仿真。作业是**按需批处理**，有三种启动方式
（三者最终收敛到同一份 job 配置和同一套产物布局）：

| 入口 | 入口点 |
|---|---|
| CLI | `uv run harbor run -c configs/jobs/<recipe>.yaml` |
| Playground UI | 交互式启动 |
| Playground API | `POST /api/harbor/jobs` |

所以"频度"是*你*怎么驱动它的属性 —— CI、一次手动扫描、一次性运行 —— 而不是系统本身的属性。
唯一具有周期性的机制是作业级报告，由 `harbor_job_service.py:704`
（`_maybe_schedule_reporting`）在试次陆续落地时对每个作业触发一次。

### 一个作业跑多少个试次

`Job._init_trial_configs`（`environment/runtime/harbor/job.py:314`）把试次列表构建成一个
朴素的叉乘：

```
试次数 = n_attempts × |任务数| × |agent 数|
```

agent 是**内层**循环，这是刻意的：让连续的试次分散到不同的模型供应商上，避免撞在同一个限流上。

由于 job 生成器为*每个 persona 发一个 agent 条目*（第 3 节），`|agent 数|` **就是** cohort 规模。
一个 12 persona 的问卷作业，`n_attempts: 1` 加一个任务，就是 12 个试次；
把 `n_attempts` 调到 3，同一个 cohort 会跑 36 个试次（每个 persona 重复 3 次），
这正是测量 persona 内部方差的方式。

### 并发与重试

| 参数 | 默认值 | 位置 |
|---|---|---|
| `n_concurrent_trials` | `4` | `environment/runtime/harbor/models/job/config.py:329` |
| `n_attempts` | `1` | `config.py:322` |
| `retry.max_retries` | `0` | `config.py:286` |
| `timeout_multiplier` | `1.0` | job YAML |

并发由试次队列中的一个 `asyncio.Semaphore` 强制执行
（`environment/runtime/harbor/trial/queue.py:152`）；只有把 `max_retries` 从默认的 0 调高，
失败的试次才会按指数退避重试，而且每次重试前会先删掉失败的试次目录。
仓库内的示例 recipe 刻意用 `n_concurrent_trials: 1`–`2` ——
能调多高受限于 Docker、内存和 API 配额，而不是框架本身。

对于在 `auto` 模式下经 Playground 启动的两个宿主机原生 profile
（`json_survey`、`user_sim_chat`），执行走的是 `local_distributed_harbor.py`，
它把同一个并发数分摊到一个 `min(n_concurrent_trials, len(manifests))` 大小的
`ThreadPoolExecutor` 上（`local_distributed_harbor.py:126`）。

### 执行模式 → 试次 profile → agent

`--execution-mode` 决定 **trial profile**，profile 再决定默认 agent。
两张表都在 `application/playground/backend/service/harbor_job_service.py:45`：

| 任务 `metadata.type` | trial profile（`auto`） | 默认 agent | 环境 |
|---|---|---|---|
| `survey` | `json_survey` | `persona-json-survey` | host |
| `chatbot` | `user_sim_chat` | `persona-user-sim` | host |
| `web` | `docker_agent` | `persona-openhands-sdk` | docker |
| `os-app` | `docker_agent` | `persona-computer-1` | use-computer / docker |

`--execution-mode force_docker` 把一切覆盖为 `docker_agent` profile 加 `persona-claude-code`；
`smoke` 是最小路径。`resolve_agent_name()` 中基于路径的覆盖规则：
`*browser-use*` → `persona-browser-use`，`*cocoa*` → `persona-cocoa`，
`*computer-use*` / `*os-app*` / `*cua*` → `persona-computer-1`。

与此正交的是 `MATRIX_EXECUTION_PLANE`，它选择 `harbor`（进程内）还是
`remote`（通过 HTTP 派发给 worker）。

---

## 3. 哪些 agent 在跑，跑多少个

### 选定 cohort

`application/scripts/generate_application_job.py` 负责采样 persona 并写出 job YAML。
采样有三种模式，全部带种子（默认 `seed=42`）：

- **显式** —— `--persona-ids 0164 0029 …`，不采样。
- **随机** —— `sample_personas()`（`src/matraix/persona_job.py:216`），
  就是在过滤后的池上做一次 `random.Random(seed).sample`。
- **分层** —— `sample_personas_stratified()`（`persona_job.py:166`）按 `stratifyFields`
  的组合把池分桶，从**每个**桶里取 `sample_size_per_value_group` 个，然后打乱。
  某个层里 persona 不够是硬错误，不会静默地少给。

过滤条件和分层字段通常来自任务自己的 `persona_strategy.json`。例如
`application/tasks/example-survey_product-feedback/persona_strategy.json` 用
`life_stage`、`age_bracket` 和 `economic_motivation` 限定池，
按 `economic_motivation × life_stage` 分层，并要求 `sampleSize: 12`。

默认池是仓库内的 `persona/datasets/matraix-persona-dev-sample`（200 个 persona，
`persona_job.py:20`）；人群规模的运行会指向公开 Persona 1M coreset 的本地镜像。

### 每个 persona 一个 agent 条目

`build_application_job_config()`（`src/matraix/application_job.py`）随后为每个选中的
persona 发出一个 agent 块 —— 同样的 agent 类、同样的模型，只有 `persona_path` 不同：

```yaml
agents:
- name: persona-claude-code
  model_name: anthropic/claude-sonnet-4-6
  kwargs:
    persona_path: persona/datasets/matraix-persona-dev-sample/persona_0164.yaml
- name: persona-claude-code
  ...
```

所以"有多少个 agent"有两个答案：每个作业**一个 persona-agent 类**，
被实例化 **N 次**，每个试次一次。

### agent 名录

| Agent | 场景 | persona 注入通道 |
|---|---|---|
| `persona-json-survey` | survey，宿主机原生 | system prompt（结构化输出调用） |
| `persona-user-sim` | chat，宿主机原生 | system prompt（工具调用循环） |
| `persona-claude-code` | 通用 docker | `append_system_prompt` |
| `persona-openhands-sdk` | web | 单通道（`render_instruction`） |
| `persona-browser-use` | web | `PERSONA_SYSTEM` 环境变量 → `extend_system_message` |
| `persona-cocoa` | macOS web | 单通道（`render_instruction`） |
| `persona-computer-1` | OS app / CUA | Docker 上用专属的 `_identity_prompt`；use.computer / iOS 上用单通道 |
| `persona-codex`、`persona-gemini-cli` | 通用 docker | 各 CLI 专属 |

### 一个试次里究竟有几个 LLM 在跑

这部分最容易少算。按场景区分：

| 场景 | 一个试次内的 LLM 角色 |
|---|---|
| Survey | 1 个 —— persona 在一次结构化输出调用里答完整份问卷 |
| Chat | 3 个 —— persona 模拟器、**被测系统**（对话 sidecar，跑它自己的模型），以及事后再来一次的 persona 自评 |
| Web / OS-app | 1 个 agent 循环（很多次调用）+ 站点/应用自身跑的任何东西 |

此外，每个 **job**（不是每个试次）还会用一次报告 LLM
（`PLAYGROUND_REPORTING_LLM_MODEL`，默认 `openai/gpt-4o-mini`）来生成分群摘要和 judge ——
见第 7 节。

**persona** 的模型默认值：job YAML 里的 `model_name` 优先；否则
`resolve_persona_model()` 依次回退到 `MATRIX_CHATBOT_PERSONA_MODEL` →
`MATRIX_PERSONA_MODEL` → `DEFAULT_PERSONA_MODEL`（`anthropic/claude-haiku-4-5`，
`packages/playground/src/playground/types.py:7`）。**被测系统**的模型是 sidecar 自己的事；
`MATRIX_CHATBOT_ENGINE`（默认 `gpt-4o-mini`）只有在该 sidecar 的协议声明了 `engine_field`
时才会被塞进请求体（`packages/playground/src/playground/harbor/chat_eval.py:284`）。

---

## 4. persona prompt 是怎么拼出来的

### 规则：persona 是身份，task 是任务

这条契约写在 `PersonaMixin` 里
（`environment/agents/matraix/agents/persona/mixin.py`）：
只要后端有专门的**身份/system** 通道，persona 文本就走那个通道；
没有的时候才退化成并入 instruction。即便退化，也是**身份在前、任务在后** ——
persona 绝不会被嵌套在一个 "You are <tool-agent>… Task instructions:" 的框架包装之下。

模板还强制第二条规则：渲染出来的文本必须读起来像*模型自己是谁*。
不出现 persona id、不出现 schema 版本、不出现"你正在模拟"、
不出现"保持角色"之类的提示（`templates/persona_macros.md.j2` 的头部注释）。

### 四个阶段

```text
persona_NNNN.yaml
   │  load_persona()            loader.py —— 判定 schema v0 / v1 / v2
   ▼
dimensions{}  （最多 1290 个属性）
   │  build_dimension_narrative()   persona_dimension_catalog.py
   ▼
markdown 段落  ["### Identity\n- Age bracket: 35-44\n…", …]
   │  Jinja 渲染                    templating.py + templates/*.j2
   ▼
persona 块  ──▶ 注入到该 agent 的身份通道
```

**阶段 1 —— 加载。** `load_persona()`（`persona/loader.py`）按文件形态判定 schema 版本：
有 `dimensions` → **v2**；有域块（`demographics`、`psychology`、`communication`、
`preferences`、`behavior`）或 `persona_id` → **v1**；否则 **v0**
（`display_name` + `summary` / `system_prompt`）。

**阶段 2 —— 叙述化。** 对 v2 persona，`build_dimension_narrative()` 遍历 1290 维目录，
把原始属性变成分组的散文段落。它**丢掉**什么和保留什么同样重要：

- null / 空 / 占位值（`_NULLISH`：`""`、`"none"`、`"n/a"`、`"unknown"`、
  `"prefer not to say"`、`"not a developer"`、…）
- 等于该维度 schema `defaultValue` 的值 —— 按定义就没有信息量
- 源数据 dump 维度（`_EXCLUDE_PREFIXES`：`nemotron_`、`wiki_`、`personahub_dimension_`、
  `oasis_dimension_`、`apple_primex_dimension_`、…）以及任何 `External*` 类别

幸存下来的属性被归入 10 个有序段落 —— Identity、Career & education、
Language & communication、Personality & values、Current interaction state、Worldview、
Interests、Skills & expertise、Lifestyle & health、Developer & AI —— 外加一个
"Other attributes" 兜底段。有 12 个会话状态维度（`emotional_state`、`intent`、
`time_pressure`、`trust_level`、`device_context`、…）会被强制路由到
*Current interaction state*，即使它们的类别元数据发生了漂移。

段落顺序**就是**截断优先级，但截断默认是关闭的：
`DEFAULT_PROFILE_MAX_CHARS = None`。只有设置了 `MATRAIX_PERSONA_PROFILE_MAX_CHARS`
才会启用预算；启用时，它保留每段的一个连续前缀，并追加
`_…and N more attributes omitted to fit the context budget._`。

**阶段 3 —— Jinja。** 两个模板，用 `StrictUndefined` 渲染：

- `persona_system.md.j2` —— 只有身份。用于专门的 system 通道。
- `persona_instruction.md.j2` —— 身份在前，然后是 `---`，再然后是 `## Task instruction`。
  单通道时的退化方案。

两者都按 schema 版本分支：v2 → `render_persona_narrative`，v1 → `render_domains`
（手写的 Demographics / Psychology / Communication / Preferences / Behavior 宏），
v0 → `render_v0_identity`。v1/v2 的 persona 如果*同时*带了 `system_prompt`，
它会被追加在生成块之后。

**阶段 4 —— 注入**，各 agent 的方式见第 3 节的名录表。

### token 预算

一份完整的 1290 维档案大约 2–8k token，密集的 persona 可达约 12k
（`src/matraix/persona_agent_context.py`）。因为 persona 文本绝不能为了塞下任务而被截断，
所以预算是显式预留的：

| 预算项 | Token |
|---|---|
| persona 档案 | 16,000 |
| 任务指令 / 问卷 / 工具文档 | 8,000 |
| 轮次余量（对话、截图、工具结果） | 48,000 |
| **`max_input_tokens` 下限** | **72,000** |
| Survey `max_output_tokens` | 16,384 |
| Chat `max_output_tokens` | 4,096 |

`apply_persona_context_to_agent_spec()` 会幂等地把这些值写进每个生成 agent 的 `model_info`，
并在 litellm 报告的模型原生窗口更大时把下限抬上去。

### 用户模拟器的 prompt（对话场景）

对话 persona 的 system prompt 由四块按序拼成
（`packages/playground/src/playground/user_sim/prompt.py`）：

1. 渲染后的 persona 块（与别处同一份 `persona_system.md.j2`），
2. `current_date_block()` —— "Today is Sunday, August 9, 2026, 14:32 UTC"，取自宿主机时钟，
3. `sim_guidelines.md` —— 行为契约，
4. 来自任务目录的 `## Task instruction` + `## Task context`。

`sim_guidelines.md` 值得完整读一遍；起决定作用的部分是：

- 每一步只发一条用户消息，1–3 句，用大白话的终端用户口吻
- **渐进式披露** —— 开场是一个真实但不完整的请求；不要一次性倒出需求清单；
  随着追问逐步透露约束
- 绝不编造助手没说过的产品事实、价格或能力
- 通过 `end_conversation` 工具结束，而不是在消息正文里打停止标记

会话结束后的自评复用第 1、2、4 块，但**去掉了 guidelines** ——
`assemble_report_system_prompt()` —— 因为此时 persona 不再是在扮演，而是在回顾。

---

## 5. 一个试次内部发生了什么

### Survey —— 单次结构化输出调用

`InprocessSurveyEvalRunner`（`packages/playground/src/playground/inprocess/survey_eval.py`）
拼出一份由 `## Task instruction` + `## Context` + `## Questionnaire` + `## Answer envelope`
组成的任务 prompt，然后发起**一次** `complete_json(system=persona, user=task)` 调用。
整份问卷一次性答完；逐题的 `ask_question` 轨迹事件是事后依据问卷工具合成的。
输出落在 `/app/output/survey_result.json`，形如 `{instrument, answers[], trajectory[]}`。

### Chat —— 工具驱动的多轮循环

`run_playground_async()`（`packages/playground/src/playground/user_sim/runner.py:241`）：

```text
sim.opening_action()                       # persona 开场
循环 (turn 1..max_turns):
    发送 persona 消息 ────────────────▶ chatbot sidecar（被测系统）
    助手回复 + structuredExposure    ◀─┘
    sim.next_action(observation)           # persona 选择下一个工具调用
    if decision != "continue": break
final_self_report()                        # persona 填写 user_feedback.json
```

persona 通过恰好两个核心工具行动（`user_sim/tools.py`）—— `send_message` 和
`end_conversation(reason ∈ {satisfied, give_up, out_of_scope, transferred})` ——
外加任务声明的额外工具，例如 `upload_image` 和 `validate_output`。
只有 `send_message` 的文本会到达 chatbot；`end_conversation` 上的 `note` 是私有的。

**`max_turns` 默认无上限。** `MATRIX_CHATBOT_MAX_TURNS` 在
`packages/playground/src/playground/harbor/chat_eval.py:100` 读取；未设置时 `max_turns` 是
`None`，`_turn_indices()` 返回 `itertools.count(1)`。此时对话会一直跑到 persona 自己调用
`end_conversation` 或发出空消息为止。做成本受控的批量运行时请显式设置这个上限。

每个阶段都会往 `events.jsonl` 发出事件（`prompts`、`user_message`、`assistant_message`、
`turn`、`phase`、`done`），实时 viewer 就是在 tail 这个文件。

### Web / OS-app —— 容器里的 agent 循环

persona 通过 `browser-use`、Playwright、OpenHands、Cocoa 或某个 CUA 提供方
驱动真实的浏览器或桌面。每个后端最后都会调用 `materialize_final_answer_file()`，
把 `final_answer.txt` 镜像到宿主机日志和 `/app/output` —— 这一步刻意与任务无关，
从中解析出具名 JSON schema 仍然是任务 verifier 的职责。

---

## 6. 一个试次产出什么数据

```text
jobs/<job_name>/
├── <task>__<trial>/
│   ├── agent/                  轨迹、截图、CLI 日志
│   ├── verifier/
│   │   ├── reward.txt          1 / 0
│   │   └── structured_output.json   ← 分析用的载荷
│   ├── artifacts/
│   │   ├── manifest.json       收集了什么、从哪里收集的
│   │   └── …                   镜像过来的容器路径
│   ├── persona_meta.json       persona_path、schema_version、persona_id、agent
│   ├── events.jsonl            NDJSON 实时事件流
│   ├── instruction.md          物化后的任务文本（宿主机 profile）
│   ├── config.json             完整试次配置，用于复现
│   ├── result.json             TrialResult
│   └── trial.log
├── aggregation.json            作业级汇总
├── reporting_status.json       临时文件，报告 LLM 运行期间存在
├── job.log
└── result.json
```

`persona.yaml` 还会被上传到容器内的 `/app/input/persona.yaml`，
这样容器内的 verifier 就能检查依赖 persona 的预期
（`mixin.py::_prepare_persona_trial`）。

### `structured_output.json` —— 任务与分析层之间的契约

verifier 就是一个普通脚本（`tests/test.sh` → `tests/test_state.py`），
写出 `reward.txt`（1/0）和一份结构化载荷。整个报告层消费的就是这份载荷，其结构是固定的：

```jsonc
{
  "contexts": [{
    "key": "question.pricing_expectation",
    "label": "What would you expect to pay?",
    "contextType": "question_response",   // 或 decision / task_outcome / user_feedback
    "questionType": "likert",
    "facets": [
      { "key": "response",   "role": "primary",     "kind": "numerical",   "value": 7 },
      { "key": "reason",     "role": "explanation", "kind": "textual",     "value": "…" },
      { "key": "confidence", "role": "score",       "kind": "numerical",   "value": 0.8 }
    ]
  }]
}
```

三种 facet **kind**（`numerical` / `categorical` / `textual`）决定计算哪些统计量；
四种 **role**（`primary` / `explanation` / `score` / `evidence`）决定它们如何呈现。
在问卷声明了 `questionType` 的地方，`kind` 跟随它 —— `likert` → numerical，
`single_choice`/`multi_choice` → categorical，`free_text` → textual ——
而不是从值的形态去猜。

对话试次里，persona 的 `user_feedback.json` 自评会被折叠成一个合成的 `user_feedback` context。
它的字段由各任务在 `input/self_report_schema.yaml` 中声明，默认使用
`DEFAULT_CHATBOT_SELF_REPORT_SCHEMA`（`user_sim/self_report_contract.py`）：
`needConstraintSatisfaction`、`personalPreferenceSatisfaction`、
`overallExperienceRating`（1–10）、`reason`、`askedUsefulClarificationQuestions`、
`clarifyingNotes`、`trustLevel`、`feltUnderstood`、…
文本字段会声明一个 `explains` 目标，这样解释就被绑定到它所解释的字段上，而不是靠猜。

---

## 7. 聚合出什么

`build_job_aggregation()`（`application/playground/backend/service/job_aggregation.py:151`）
扫描每个试次目录，读取各自的 `structured_output.json`，
为每个作业写出一份 `aggregation.json`。手动运行：
`uv run python application/scripts/report_job.py <job>`。

### 覆盖度

```json
"coverage": {
  "trialCount": 12, "completedTrials": 12, "pendingTrials": 0,
  "artifactReadyTrials": 11, "completedWithoutArtifactTrials": 1
}
```

一个试次只有在其载荷存在*且* `presenceCheck` 通过时才算 artifact-ready ——
这样"跑过、verifier 失败、什么也没产出"的试次就与"根本没跑过"的试次明确区分开来。

### 每个 facet 的统计

每个 `context.facet` 都变成一个以 `<contextKey>.<facetKey>` 为键的字段，按 kind 聚合：

| Kind | 计算内容 |
|---|---|
| `numerical` | `count`、`min`、`max`、`avg`、`std`（总体标准差），外加精确的逐值直方图（Likert 整数用整数标签） |
| `categorical` | `count`、`distinctCount`、按频次排序的取值计数；列表值会被展开，因此多选会分别计入每个选项 |
| `textual` | `count`、`uniqueCount`、TF-IDF 主题聚类（≤6 个主题）、每个主题一个代表样本，以及一段启发式的散文摘要 |

在分流之前会跑两处纠错，因为 verifier 经常打错标签：

- 取值看起来像选项 id 的文本 facet（短、无空格、无句读、snake/kebab 或大小写统一）
  会被提升为 **categorical**，这样得到的是真实分布而不是词云 ——
  `_entries_look_categorical()`。role 为 `explanation` 或 `evidence` 的 facet 豁免。
- 离散的主体标签（被选中的课程 / 书 / 商品标题）永远精确计数，
  绝不做主题聚类 —— `DISCRETE_SUBJECT_LABEL_FACET_KEYS`。

每个字段还带有相对 `artifactReadyTrials` 的 `presentCount` / `missingCount`，
所以未作答是被测量的，而不是被静默丢弃。

### 与 persona 维度的交叉分析

这是人群视角真正兑现价值的地方。任务的 `reporting.json` 声明按 persona 维度切分某个
facet 的分布：

```json
{ "match": { "contextType": "user_feedback" },
  "distributions": [{
    "id": "user_feedback.rating_by_segment",
    "facetKey": "overall_experience_rating",
    "title": "Overall experience rating",
    "groupByPersonaDimensions": ["lstyle_diet_type", "health_dietary_restriction",
                                 "habit_meal_prepping"]
  }] }
```

persona 维度是从每个试次的 `persona_meta.json` → persona YAML 反查回来的。
没有声明维度时，就用该作业的分层字段，同时有一个自动发现流程提出 persona explorer facet ——
上限是 `PERSONA_DISTRIBUTION_MAX_CARDINALITY = 8` 个桶，
这样高基数维度不会把图表打散。

### LLM 摘要与 judge

可选功能，除非设置了 `PLAYGROUND_REPORTING_ENABLE_LLM` 否则关闭；
模型来自 `PLAYGROUND_REPORTING_LLM_MODEL`（默认 `openai/gpt-4o-mini`）。
两种指令类型，都可以在 `reporting.json` 里声明：

- **`summaryAnalyses`** —— 例如 `llm_bucket_summary`：
  "对每个 `values_priority` 分群，总结这些 persona 在选择时优先考虑什么、什么因素最终促成了决定"。
- **`signalScans`**（judge）—— 对收集到的自由文本做量表检查。

两者都可按 `none` / `categorical` / `numeric_band` / `persona_attribute` 分组。
高基数会按每次调用 30 个桶分块，每桶最多 2 个样本、每个截断到 400 字符。
每个单元都有指纹，因此重跑时输入未变的部分会复用缓存结果，只对真正变化的部分重新调用 LLM。
失败会退化为 `llm_failed` 加一条错误信息，而不是让整个聚合中断。

---

## 8. persona 池代表什么人群

上面各节讲的都是机制。这一节讲结论能推广到多远 —— 也是读者最容易过度解读输出的地方。
人群规模运行的默认池是 Persona 1M coreset，它由 **60 万源自真人的行 + 40 万 Full-DAG 合成行**
组成（`persona/post_process/coreset_1m/build_coreset.py:28`）。这两半的含义不一样。

### 真人源是谁、覆盖了谁

真人数据源是维基百科名人（323,438）、Amazon 评论者（97,915）、Stack Overflow 受访者（113,120）、
GSS（63,532，仅美国）、PRISM（1,487）和一份 508 行的问卷 ——
全部偏向成年、在线、英语世界与北半球富裕国家。对照 `coreset_1m/targets.json` 里的全球锚点：

| 目标维度 | 全球占比 | 真人源占比 | 覆盖率（占比 ÷ 目标） |
|---|---:|---:|---:|
| 南亚 | 25.2% | 8.1% | 0.32× |
| 东亚 | 19.4% | 5.8% | 0.30× |
| 撒哈拉以南非洲 | 16.9% | 4.7% | 0.28× |
| 北美 | 4.8% | 34.7% | 7.22× |
| 18 岁以下（8.3 + 13.0 + 8.3） | 29.6% | 0.66% | 0.02× |
| 农村 + 游牧 | 36.0% | 6.9% | 0.19× |

真人源占比在已发布的 release 数据
（`persona/datasets/matraix-persona-1m/release/data`）上实测得出：按 `build_coreset.py`
同样的方式解码打包属性，占比的分母是该维度非空的真人行 —— region 在 599,847 条真人行中
有 474,507 条已知，age_bracket 为 304,488 条，urbanicity 为 182,174 条。由此有两点注意：
大多数真人行根本没有 urbanicity 值，6.9% 的农村占比只描述有值的那三分之一；此外发布版
实际只有 599,847 条真人行而非 60 万 —— `real_human_survey` 落盘 355 行，而非
`SOURCE_COUNTS` 里的 508 行（`manifest.json` 记录 `rows: 999847`），也就是说现行的
`build_coreset.py`（对该不匹配会直接报错）并不是产出已发布构建的那个确切版本。

到国家粒度，发布数据本身什么都没有 —— 打包属性里最细的地理就是 `region`。但 wiki 行
在 `metadata_json` 里保留了 Wikidata QID，管线当年抓取后丢弃的国籍（P27，
`fetch_wikipedia_persona_seeds.py:441`）可以重新关联回来：
`persona/curation/existing_data/scripts/recover_wiki_citizenship.py` 通过 Wikidata SPARQL
在线回连，产出 `release/derived/wiki_country.jsonl.gz`。结果：**323,438 条 wiki 行中
253,019 条（78.2%）解析出至少一个国籍**；其中 22,351 条（8.8%）持多重国籍，下表按第一条
truthy 声明计为主国籍。共出现 1,189 个取值，是因为 Wikidata 区分历史政体
（"United Kingdom of Great Britain and Ireland" 不等于 "United Kingdom"）；
≥1,000 行的国家有 52 个，≥100 行的有 176 个。

| 主国籍 | 行数 | 占已解析比例 |
|---|---:|---:|
| 美国 | 46,280 | 18.3% |
| 印度 | 14,406 | 5.7% |
| 英国 | 13,144 | 5.2% |
| 日本 | 9,855 | 3.9% |
| 加拿大 | 7,131 | 2.8% |
| 法国 | 7,078 | 2.8% |
| 德国 | 5,771 | 2.3% |
| 中华人民共和国 | 5,055 | 2.0% |
| 意大利 | 4,731 | 1.9% |
| 巴西 | 4,520 | 1.8% |

仅英语圈（美、英含历史联合王国、加、澳、新西兰、爱尔兰）就占已解析行的约 30.4% ——
上文 region 偏斜的国家级印证。语义务必分清：这是**名人的国籍**，不是某国居民的抽样；
release 里唯一的"居住国"信号是 GSS 块（63,532 行，按构成全部为美国居民）。如何用
这两者构造国家定向 cohort、以及让 `country` 成为一等维度需要改哪些代码，见
`docs/contrib/zh/contrib/country-targeted-simulation.md`。

以下不准确，参见[numbers.md](numbers.md) ⁉️

### 合成部分是残差，不是独立采样

它的目标分布**不是**全局目标分布。`residual_targets()`（`build_coreset.py:177`）
对每个维度 `d` 和取值 `v` 计算：

```
r_dv = p_dv · (H_d + 400,000) − h_dv
```

—— 也就是真人行相对全局目标留下的缺口。数据卡片给了一个反直觉的例子：
全局目标是 60/40，但合成目标算出来是 47.5/52.5，正因为真人部分在 `A` 上已经超额了。

所以"合成部分代表什么"这个问题，等价于"真人数据源漏掉了谁" ——
也就是上一小节表格里覆盖率低的那些人群。

DAG 自身的生成先验还加了一个教育锚点
（`metadata.persona8b_alignment.new_highest_education_prior`）：无正规教育 16.5% +
小学 24.5% = **41% 的人类最高学历不超过小学**。这个群体在 Stack Overflow 和维基百科里
按其构成方式就不可能出现。

因此那 40 万合成行承载的是全世界非西方、非在线、未成年、农村、低正规教育的多数人口 ——
恰恰是任何源自网络的语料都触及不到的部分。

#### 为什么必须生成，以及什么时候起作用

缺口无法靠重加权真人行解决：缺失的格子里没有数据可以放大 —— 5–12 岁全池只有
11 条真人行，怎么加权也造不出 13% 的全球占比。凡是真人源为零或近零的人群，只能
生成。所以这 40 万行不是又一份独立样本，而是一块形状恰好等于残差的补丁。

各类使用场景下它分别扮演什么角色：

| 场景 | 合成行的作用 |
|---|---|
| 按单个校准维度（年龄 / region / 性别 / 城乡）分组读结论 | 核心作用 —— 把边缘构成拉到大致正确，聚合结果不再只代表英语世界的成年网民 |
| 目标人群在真人源中为零或近零：未成年、全球南方农村、41% 小学及以下学历 | 唯一覆盖来源 —— 针对这些人群的仿真跑的必然全是合成行 |
| 需要全维度填充的 persona | 合成行 1,290 维全部非空（真人行大量 null，urbanicity 只有三分之一有值），适合处处要有值的 probe / confounder 设计 |
| 跨维相关性问题（"价格敏感的农村用户是否评分更低"） | 不起作用甚至有害 —— 测的是 DAG 先验（见下文），应 `--sources` 限定真人源 |
| 真人已超额的格子（北美、25–44、本科以上） | 无能为力 —— 残差只能填不能减（见"校准是单向的"） |

一句话概括交换条件：**合成行买到的是边缘分布上的人口学正确，付出的是联合结构上的
先验虚构。** 另外一个边界：60/40 的配比是 `build_coreset.py:27` 写死的常数，仓库
文档只记录了机制（残差校准）和效果（`audit.json` 的 target vs achieved），
"为什么恰好是 40 万"没有留档。

#### 这种"代表"只有 4 个维度，且只在边缘分布上成立

硬校准只覆盖 `age_bracket`、`region`、`gender_identity` 和 `urbanicity`，此外再无其他。
后两个的 `weight: 0.5`、`quality: "medium"`，而且它们的尾部是先验而非测量值：
联合国只锚定 Woman/Man，所以 0.7% 的非二元 / 自述 / 不愿透露尾部是 schema 先验；
世界银行只锚定城乡比例，所以密集城区 / 郊区 / 小镇的三分也是 schema 先验。

其余 1,286 个维度**完全没有人口学锚定**。它们的取值全部来自 DAG 的条件结构。

#### 而这套条件结构大部分是人写的，不是估计出来的

`persona/synthesis/graph/full_dag.json` 中被标注的 5,984 条成对 CPD 边
（`metadata.pairwise_evidence_annotation`）：

| 证据等级 | 边数 | 占比 |
|---|---:|---:|
| `schema_semantic_prior` | 5,254 | 87.8% |
| `manual_structural_prior` | 406 | 6.8% |
| `weak_heuristic` | 167 | 2.8% |
| `raw_direct` | 153 | 2.6% |
| `raw_projected` | 4 | 0.1% |

**有数据支撑的只有 157 条（2.6%）**；`raw_backed_edge_count` 是 107。
另有 1,815 条边被标为 `review_priority: high`。图里的两张 `source_calibration_tables`
都是 Glottolog 的*语言分类学覆盖度*表，不是人口占比 —— 数据卡片明确说明刻意没有用 CLDR
硬校准语言，理由是"metadata is not population prevalence"。

图自己的 metadata 对此是诚实的：`interpretation` 称它为 "typed mixed relationship graph"，
`modeling_principle` 是"不要限制关系图本身；只通过权重、收缩和修复/精化过程限制数值贡献"。

**边缘分布上，合成部分锚定了真实世界；联合分布上，它是一个合理性模型。**
一位 25–34 岁的南亚农村女性会以大致正确的频率出现，但她的
价值观 × 媒体消费 × 风险偏好这个*组合*是由语义先验推演的，
不是从对该群体的实测数据中学到的。

#### 校准是单向的

残差被裁剪到非负（`clipped = max(0.0, ...)`）。真人部分已经超过目标的地方 ——
北美、25–44 岁、本科及以上 —— 合成行没法做减法。这部分质量记为 `audit.json` 里的
infeasibility，但最终的 100 万在这些格子上仍然偏高。校准能补，永远不能削。

#### 读结果时这意味着什么

- 依赖**单个被校准维度**（年龄、地区、性别、城乡）的结论，合成部分是支持的 ——
  它本来就是为修正这些而构建的。
- 依赖**跨维度相关性**的结论 —— 第 7 节的 `groupByPersonaDimensions` 交叉表、
  "价格敏感的农村用户是否比城市用户评分更低" —— 在合成行上测的是 DAG 作者对这种相关性的信念，
  不是人群的实际行为。这类问题应该用 `--sources` 把 cohort 限定在真人来源上，
  接受采样偏斜：至少每一行背后都有一条真实记录。

如果你要引用这些数字，有一处不一致需要知道：
`pairwise_evidence_annotation.edge_count` 写的是 6,830，而 `evidence_level_counts`
加总只有 5,984 —— 标注流程看起来跑在了更早的图快照上。上表的占比用的是 5,984，
这是唯一自洽的分母；写进论文前请重跑一次 `annotate_pairwise_evidence_levels.py`。

### 这 1,290 个维度本身是怎么来的

维度清单不是从任何单一数据集搬来的。先定的是理论架构
（`persona/curation/attribute_pool/docs/persona_schema_theoretical_basis.md`，文中明说
schema "不应直接复制 DeepPersona、SCOPE、Nemotron 或任何单一数据集"）：以 McAdams
人格三层次为骨架 —— 稳定特质、特征性适应、叙事身份 —— 用验证过的测量工具
（Big Five、HEXACO、Facet MAP、IPIP、Schwartz 价值观、道德基础）、社会科学调查
（WVS、GSS、PrimeX）和人口统计锚定（ACS PUMS、Nemotron）填充，顶层预先声明了
10 个类别。

候选属性随后经过六步漏斗（`persona/curation/attribute_pool/scripts/`）：

| 步骤 | 脚本 | 做什么 |
|---|---|---|
| 1 聚合 | `aggregate_candidate_pool.py` | 解析 ~35 个源（完整清单见 `persona/curation/existing_data/manifests/`）得到原始候选池；精选子集目标 9,935 条 |
| 2 归一化 | `normalize_candidate_pool.py` | 规范名、顶层类别、测量层级、源家族、质量层级、许可风险、去重键 —— 只标注，不合并 |
| 3 规则去重 | `dedup_and_categorize_candidate_pool.py` | 按源家族优先级折叠精确/近似重复（心理测量学 6 > 官方调查 5 > 研究数据集 4 > persona 数据集 3） |
| 4–5 语义去重 | `embedding_llm_dedup_pipeline.py` | embedding 检索近邻对、LLM 裁决出确认合并清单和一张关系图 —— 即 Full-DAG 的前身 |
| 6 终合并 | `build_final_merged_attributes.py` | 应用确认的合并；幸存者写成 `persona/schema/dimensions.json` |

产出的 schema 是扁平的（`targetDimensions: 1290`；`category` 标签只用于 UI 分组），
且每个维度都是分类值、最多 15 个取值 —— 这样两个维度可以打包进一个字节，构成
645 字节的属性向量。一个可审计性上的注意点：中间产物（原始候选池、裁决记录）被
有意排除在仓库外（`persona/curation/attribute_pool/OUTPUTS.md`），所以
9,935 → 1,290 的精确收敛过程只能靠重跑脚本复现，无法从已入库文件中核对。

### 四种任务类型各消费了源数据的哪些部分

四种任务类型（`survey` / `chatbot` / `web` / `os-app`，见第 2 节的 profile 表）
吃的都是同样的两个数据面。各源的原始数据在**上游提取阶段**贡献了什么：

| 源 | 原始数据 | 用到的信息 | 变成什么 |
|---|---|---|---|
| wiki | 维基百科传记正文 + Wikidata 声明 | 传记陈述（LLM 抽取，带证据引文）；P21/P27/P569 → 性别 / region / 年龄 | 身份、职业、兴趣维度；引文落入 `grounding` |
| amazon | 每个评论者的评论历史 | 评论文本，LLM 推断（`amazon_review_persona_inference_v1`，`metadata_json` 里有 `prompt_variant`） | 消费偏好 / 行为维度 |
| stackoverflow | SO 2023 调查答卷 | 技术栈、经验、教育等答案，crosswalk 到 schema 取值 | `dev_*` / `prog_*` / `tool_*`、教育维度 |
| gss | GSS 调查答卷（美国） | 人口统计、宗教、健康、信任、社会经济答案（`metadata_json.observed`） | 观测到的人口统计 / 态度维度 |
| prism | PRISM 对齐调查 | 观测到的人口统计 | 人口统计维度 |
| real_human_survey | 355 行问卷 | 直接作答 | 维度 |
| synthetic | 无（Full-DAG 采样） | — | 全部维度来自 DAG 条件结构 |

到了**试次运行时**，漏斗急剧收窄：只有解码后的 `dimensions` 进入 persona YAML
（`materialize_cohort`，`persona_1m_pool.py:662`），再经第 4 节的叙事流水线注入。
release 的三列从不抵达任何 surface —— `descriptions`、`grounding`、`metadata_json`
只作溯源/审计用（`packages/playground/` 和 `environment/agents/` 下没有任何引用）。
`source` 列用于 cohort 过滤（`--sources`）和分析卡片，但不渲染进提示词；第 4 节的
`_EXCLUDE_PREFIXES` 还会把源转储维度（`nemotron_`、`wiki_` 等）从叙事中剔除。
由于 `populated_attribute_count` 因源而异，cohort 从哪个池抽取，直接决定叙事里
实际填充了多少内容。

**一个完整例子 —— 一位 Amazon 评论者的端到端链路。** 97,915 条 amazon 行每行对应
一位评论者（`metadata_json.user_id`）：提取 LLM 按 `amazon_review_persona_inference_v1`
协议通读其全部评论历史，对评论能支撑的维度推断出分类取值 —— 比如 `musg_country`
为 "Love"、`pref_quality_vs_quantity` 的某个档位。这些取值构成 release 里的那一行，
所以这个 persona 是*LLM 从评论推断出的部分画像*，不是用户本人：取值是提取模型的
判断而非用户自报；评论支撑不了的维度为 null，被第 4 节的叙事管线丢弃，留给仿真
模型自由发挥。到试次运行时，由第二个 LLM 把这幅画像演出来。没有任何机制强制其
输出符合 profile —— 身份注入只是提示词约定（第 4 节）—— 所以一致性靠度量而非保证：
amazon 管线的 rating-holdout 评估器（`docs/persona/pipeline.md`）留出真实评分，
检验以 persona 为条件的预测能否复原它们。前后两个 LLM —— 一个从评论里读出画像，
另一个把画像演出来 —— 把 persona 和真实用户连起来的是这个留出评估，不是机制本身。

各 surface 拿这两个数据面做什么：

| 任务类型 | 消费的 persona 信息 | 目的 | 任务侧原始数据 | 目的 |
|---|---|---|---|---|
| survey | 完整维度叙事 → 单次结构化输出调用的 system prompt | 让每个问卷回答都以身份为条件 | `input/questionnaire.yaml`、`input/context.md` | 题目本身；产品/场景背景 |
| chatbot | 叙事 → 用户模拟器 system prompt；事后自评时**再渲染一次** | 驱动模拟用户的目标、语气、耐心、词汇；再让同一身份给体验打分 | `input/chatbot.yaml` / `protocol.md`（被测系统 sidecar）、`input/self_report_schema.yaml` | 配置被测系统；定义自评契约 |
| web | 叙事 → agent 身份通道（按第 3 节的名录） | 影响任务过程中的选择与浏览行为 | `instruction.md` + 目标站点、`input/self_report_schema.yaml` | 任务目标；结果采集 |
| os-app | 叙事 → `_identity_prompt` / 单通道 | 应用交互行为与最终决策 | `instruction.md` + 应用环境、`input/self_report_schema.yaml` | 任务目标；结果采集 |

四种类型的下游，同一批 persona 维度会被第 7 节的聚合再读一次 ——
`groupByPersonaDimensions` 交叉表和 `reporting.json` 指令 ——
源数据得来的身份就是在这里变成人群式结论的，前文的所有告诫在此都适用。

---

## 9. 可复现性

哪些东西把一次运行钉住了：

| 要素 | 由什么钉住 |
|---|---|
| 用哪些 persona | `seed`（默认 42）+ 池 + 过滤条件 + 分层字段 |
| 精确的 cohort | `<job>.meta.json` 旁挂文件 —— `selectedPersonaIds`、`matchedCount`、检索方案 |
| Prompt | persona YAML + `dimensions.json` + 那两个 Jinja 模板 |
| 任务 | 某个 git 版本上的任务目录 |
| 试次配置 | 每个试次目录里的 `config.json` |

生成的 job YAML 带有来源信息头，注明任务、执行模式、trial profile、agent、分层、
样本/匹配/池规模、seed，以及选中的 persona id。

有两样东西**没有**被钉住，会在多次运行之间漂移：`current_date_block()` 读的是宿主机时钟；
模型供应商除了 `model_name` 这个字符串之外没有做版本锁定。

---

## 10. 文件索引

| 关注点 | 文件 |
|---|---|
| 试次叉乘、作业循环 | `environment/runtime/harbor/job.py` |
| 并发、重试 | `environment/runtime/harbor/trial/queue.py` |
| 试次目录布局 | `environment/runtime/harbor/models/trial/paths.py` |
| profile / agent 解析 | `application/playground/backend/service/harbor_job_service.py` |
| cohort 采样 | `src/matraix/persona_job.py`、`application/scripts/persona_retrieval.py` |
| job YAML 生成 | `application/scripts/generate_application_job.py`、`src/matraix/application_job.py` |
| persona 加载、schema 判定 | `environment/agents/matraix/agents/persona/loader.py` |
| 1290 维 → 散文 | `src/matraix/persona_dimension_catalog.py` |
| prompt 模板 | `environment/agents/matraix/agents/persona/templates/*.j2` |
| 注入契约 | `environment/agents/matraix/agents/persona/mixin.py` |
| token 预算 | `src/matraix/persona_agent_context.py` |
| 问卷循环 | `packages/playground/src/playground/inprocess/survey_eval.py` |
| 对话循环、工具、行为准则 | `packages/playground/src/playground/user_sim/` |
| 自评 schema | `packages/playground/src/playground/user_sim/self_report_contract.py` |
| 聚合与统计 | `application/playground/backend/service/job_aggregation.py` |
| 报告 CLI | `application/scripts/report_job.py` |
| coreset 构建、残差目标 | `persona/post_process/coreset_1m/build_coreset.py` |
| 全局边缘分布锚点 | `persona/post_process/coreset_1m/targets.json` |
| 合成图与边的证据等级 | `persona/synthesis/graph/full_dag.json` |
| wiki 国籍恢复 | `persona/curation/existing_data/scripts/recover_wiki_citizenship.py` → `release/derived/wiki_country.jsonl.gz` |
| 1,290 维 schema 推导 | `persona/curation/attribute_pool/`（docs + 分步脚本）→ `persona/schema/dimensions.json` |

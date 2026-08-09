# 用 MatrAIx 仿真评价网络短视频选题与剧情设计

本文介绍如何用 MatrAIx 的 **Survey 环境**对一个网络短视频的选题（题材方向）和剧情设计（脚本/分镜）做仿真评价：从百万级 persona 池中抽取目标观众画像，把每个 persona 实例化为 LLM 代理人，让它们阅读你的选题与剧情材料后填写结构化问卷，最后按人群分组统计"是否会划走、能否看完、是否点赞转发关注"等指标，并支持多版本 A/B 对比。

> 定位提醒：仿真结果用于**探索、压力测试和假设生成**，不能替代真人数据（见仓库 README 与数据集 Limits 一节）。

## 整体思路

一次仿真评价 = 一个 Survey 任务 + 一个目标人群抽样策略 + 一批 persona 试次：

```text
选题/剧情材料 (input/context.md)
        │
问卷设计 (input/questionnaire.yaml)      persona_strategy.json (目标人群)
        │                                        │
        └──────► generate_application_job.py ◄───┘   ← 抽样 N 个 persona、固定 seed
                          │
                  harbor run <job>.yaml              ← 每个 persona 一个试次
                          │
                jobs/<job>/<trial>/artifacts/        ← 每人一份 JSON 答卷
                          │
                  汇总分析（分组统计 / A/B 对比）
```

## 前置条件

- 已按仓库 [README](../../README.md#installation) 完成 `uv` 安装（`uv pip install -e .` 等）。
- 已设置模型 API key（如 `ANTHROPIC_API_KEY`），见 [agents.md](../environment/agents.md)。
- （推荐）已导入 Persona 1M 数据集到 `persona/datasets/matraix-persona-1m/release`；未导入时可先用自带的 `matraix-persona-dev-sample`（约 200 个 persona，仅够跑通流程）。
- 命令均为 bash 风格；Windows 下建议在 Git Bash 或 WSL 中执行。

## 第一步：把选题和剧情写成任务材料

以官方 Survey 参考任务为模板复制一份：

```bash
cp -R application/tasks/example-survey_product-feedback \
  application/tasks/survey_short-video-concept
```

任务目录结构（详见 [task-guide.md](../application/task-guide.md)）：

```text
application/tasks/survey_short-video-concept/
├── task.toml              # 运行配置（保持 type = "survey"，environment 复用 shared-survey-form）
├── instruction.md         # 代理人要做什么（读材料 → 按 persona 立场作答 → 写 JSON）
├── input/
│   ├── context.md         # ★ 你的选题 + 剧情材料
│   └── questionnaire.yaml # ★ 评价问卷
├── tests/                 # 验证器（检查答卷覆盖所有题目、取值合法）
├── persona_strategy.json  # ★ 目标观众画像
└── reporting.json         # 批量报告策略（可保持最简）
```

注意：**不要**在任务目录下新建 `environment/`——Survey 任务复用共享运行时 `shared-survey-form`，任务内的 `environment/` 会把它整个遮蔽掉。

### 1.1 `input/context.md` — 选题与剧情材料

这是代理人"看到"的内容，写得越接近真实观看情境，评价越有参考性。建议包含：

```markdown
# 短视频概念测试：《XXX》

## 发布信息
- 平台：抖音 / 快手 / 视频号 / B 站（竖屏，时长约 45 秒）
- 账号定位：都市情感剧情号，已有粉丝画像 ……

## 选题
一句话选题：……（例如"打工人替老板挡酒后第二天的反转"）
标题文案：……
封面描述：……

## 剧情脚本（分镜）
- 0-3 秒（钩子）：画面 …… 台词 ……
- 4-15 秒（铺垫）：……
- 16-35 秒（冲突/反转）：……
- 36-45 秒（结尾/引导互动）：……
```

要点：

- **把前 3 秒钩子单独写清楚**——短视频的划走决策主要发生在这里，问卷里要针对它单独设题。
- 若评价的是纯"选题"（还没有脚本），只写选题、标题、封面即可，问卷相应删掉剧情节点类题目。
- 不要在材料里写"请给好评"之类的诱导语；persona 特质由运行时的 `persona_path` 注入，`instruction.md` 与 `context.md` 都不应描述人物设定。

### 1.2 `input/questionnaire.yaml` — 评价问卷

格式与参考任务一致：`single_choice`（带 `options`）与 `likert`（带 `minValue`/`maxValue`），每题指定 `construct`（度量的构念）便于后续汇总。短视频场景的一个可用模板：

```yaml
schemaVersion: "1.0"
id: short_video_concept_v1
title: Short Video Concept Feedback
description: 对短视频选题与剧情设计的观看意愿评价。
askRationale: true          # 让代理人给出理由，便于定性分析
questions:
  - id: q_hook
    prompt: 刷到这条视频，看完前 3 秒（钩子画面与台词）后，你最可能……
    type: single_choice
    construct: hook_strength
    required: true
    options:
      - id: hook_swipe_away
        label: 直接划走，这个开头对我没有吸引力。
      - id: hook_wait_few_sec
        label: 再看几秒决定去留。
      - id: hook_keep_watching
        label: 会继续看下去，开头勾住了我。
  - id: q_completion
    prompt: 按照给出的完整剧情，你实际会看到哪里？
    type: single_choice
    construct: completion_intent
    required: true
    options:
      - id: comp_drop_early
        label: 铺垫部分就会划走。
      - id: comp_drop_mid
        label: 看到冲突/反转前后会走。
      - id: comp_finish
        label: 会完整看完。
      - id: comp_rewatch
        label: 会看完甚至重看/暂停细看。
  - id: q_twist
    prompt: 对剧情中段的冲突/反转设计，你的感受是……
    type: single_choice
    construct: plot_twist_reaction
    required: true
    options:
      - id: twist_predictable
        label: 太套路，能猜到走向。
      - id: twist_ok
        label: 中规中矩，不惊喜也不反感。
      - id: twist_surprising
        label: 有意外感，是留住我的关键。
      - id: twist_confusing
        label: 反转生硬/看不懂，反而想划走。
  - id: q_relatable
    prompt: 这个选题与你的生活经验、情绪的相关程度？
    type: likert
    construct: relatability
    required: true
    minValue: 1
    maxValue: 5
  - id: q_novelty
    prompt: 相比你平时刷到的同类内容，这个选题的新鲜感？
    type: likert
    construct: novelty
    required: true
    minValue: 1
    maxValue: 5
  - id: q_interaction
    prompt: 看完后你最可能的互动行为是……
    type: single_choice
    construct: interaction_intent
    required: true
    options:
      - id: act_none
        label: 看完就划走，不做任何互动。
      - id: act_like
        label: 可能点赞。
      - id: act_comment_share
        label: 可能评论或转发给朋友。
      - id: act_follow
        label: 可能点进主页并关注账号。
  - id: overall_interest
    prompt: 对这条视频的整体兴趣。
    type: likert
    construct: overall_interest
    required: true
    minValue: 1
    maxValue: 5
```

设计建议：

- 选项措辞写成**具体行为**（"直接划走"），不要写抽象评分（"不太好"），代理人回答会更贴近 persona。
- 每个 `construct` 对应一个你真正要决策的问题：钩子强度、完播、互动、人设好感、标题党反感……不要超过 10 题，题多会稀释回答质量。
- `askRationale: true` 会让每题附带理由，是分析"为什么划走"的主要素材。

### 1.3 `tests/` — 验证器

参考任务自带的验证器检查"答卷覆盖所有题目 + 取值在选项/量表范围内"。你改了题目后，同步更新 `tests/test_state.py` 中对题目 id 与合法取值的断言即可；验证器把 reward 写入 `/logs/verifier/reward.txt`，并将结构化事实抽到 `verifier/structured_output.json` 供报告使用。

## 第二步：定义目标观众画像（`persona_strategy.json`）

用 1,290 维 persona 模式中的维度圈定目标人群，并做分层抽样。例如目标是"一二线城市年轻上班族"：

```json
{
  "schemaVersion": "1.0",
  "sources": [],
  "defaultMode": "stratified",
  "dimensionFilters": {
    "age_bracket": ["18-24", "25-34"],
    "urbanicity": ["Urban"]
  },
  "stratifyFields": ["age_bracket", "gender_identity"],
  "sampleSize": 40
}
```

注意：

- 自带 dev-sample 池只有约 200 个 persona，过窄的过滤条件会抽不满；正式评价请用 Persona 1M 池（`--dataset persona/datasets/matraix-persona-1m`）。
- Persona 1M 的行是**稀疏**的：不少 persona 缺失某些维度（缺失≠该值为否），过滤条件叠太多会显著缩小可用池，见 [authoring-bundle.md § Ensuring pool coverage](../../application/task-spec/docs/authoring-bundle.md#ensuring-pool-coverage)。
- 可用维度及取值见 `persona/schema/` 与数据集的 `persona_codes.schema.json`。

## 第三步：先用 1 个 persona 冒烟，再批量运行

### 3.1 单 persona 冒烟

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/survey_short-video-concept \
  --execution-mode auto \
  --persona-ids 0042 \
  --model-name anthropic/claude-sonnet-4-6

export ANTHROPIC_API_KEY="sk-ant-..."
export MATRIX_SURVEY_TASK_PATH=application/tasks/survey_short-video-concept
uv run harbor run -c configs/jobs/application-task-job-recipe/<生成器打印的recipe>.yaml
```

生成器会打印所需的全部 `export` 行与 recipe 路径，照抄执行即可。先看单个试次的答卷是否合理（题目全部作答、理由与 persona 特质一致），再放量。

### 3.2 批量运行（正式评价）

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/survey_short-video-concept \
  --execution-mode auto \
  --dataset persona/datasets/matraix-persona-1m \
  --sample-size 40 \
  --seed 42
```

不带 `--sample-size` 时默认按任务的 `persona_strategy.json`（过滤 + 分层 + sampleSize）抽样。**务必固定 `--seed`**：同一 seed + 同一人群策略抽到同一批 persona，是多版本对比可比的前提。批量 = N 个试次；并发度在生成的 YAML 里改 `n_concurrent_trials`。

也可以走 Playground 图形界面（选人群 → 选 Survey 任务 → Lock pipeline → Run eval），见 [quickstart §10](../quickstart.md#10-playground--play-tasks-visually)；Survey 任务上架 Playground 需在 `playground_task_registry.py` 与 `survey_task_content.py` 注册，见 [task-guide.md § Playground registration](../application/task-guide.md#playground-registration)。

## 第四步：读结果并汇总

运行产物在 `jobs/<job_name>/` 下，每个 persona 一个试次目录：

```text
jobs/<job_name>/
└── <trial>/
    ├── artifacts/output/…        # 该 persona 的 JSON 答卷（题目 id → 选项/分值 + 理由）
    └── verifier/structured_output.json
```

汇总时关注三类结论：

1. **总体指标**：钩子留存率（`q_hook` 中非"划走"占比）、完播意向分布、`overall_interest` 均值。
2. **分组差异**：按抽样时的分层维度（如 `age_bracket`、`gender_identity`）交叉统计——选题往往不是"好/不好"，而是"对谁好"。
3. **定性理由**：把"划走"与"看完"两组的 rationale 分别归纳，直接对应剧情的修改点（钩子太慢、反转生硬、人设不讨喜……）。

一个最小汇总脚本示意：

```python
import json, glob, collections

votes = collections.Counter()
for path in glob.glob("jobs/<job_name>/*/artifacts/output/*.json"):
    answers = json.load(open(path, encoding="utf-8"))
    votes[answers["q_hook"]["optionId"]] += 1   # 具体字段名以实际答卷为准
print(votes)
```

## 多版本 A/B：比较不同选题或不同剧情版本

1. 每个版本复制一份任务目录（如 `survey_short-video-concept-a` / `-b`），只改 `input/context.md`（剧情版本对比时问卷保持完全一致）。
2. 两个任务用**相同的 `persona_strategy.json`、相同的 `--seed`、相同的模型**生成 job，保证同一批"观众"看两个版本。
3. 分别运行后按 construct 对比指标；差异集中在哪个 construct，就说明版本差异作用在哪个环节（钩子、反转还是结尾引导）。

## 注意事项与常见坑

- **仿真≠真人**：Persona 1M 只在 `age_bracket`、`region`、`gender_identity`、`urbanicity` 四个维度上对全球人口边缘分布做了校准，不代表任何真实平台的用户分布；结论用于筛选与迭代方向，上线决策仍需真实 AB 测试。
- **材料措辞会引导回答**：context 里避免营销话术和价值判断；两个版本对比时除剧情差异外其余文字保持一致。
- **固定随机性**：seed、模型、agent 版本都固定，结果才可复现、可对比。
- **样本量**：每个分层格子至少 5–10 个 persona 才谈得上分布；40–100 个试次是常见起点（注意每个试次消耗一次完整的模型调用）。
- **persona 稀疏性**：过滤维度在池中的覆盖率不一（如 `age_bracket` 仅约五分之一的行有值），抽样前留意生成器对可用池大小的提示。

## 相关文档

- [任务结构指南（task-guide.md）](../application/task-guide.md)
- [快速上手（quickstart.md）](../quickstart.md)
- [代理与 API key（agents.md）](../environment/agents.md)
- [Persona 管线](../persona/pipeline.md) · [Persona 校验](../persona/validation.md)
- Persona 1M 数据集说明：`persona/datasets/matraix-persona-1m/release/README.md`

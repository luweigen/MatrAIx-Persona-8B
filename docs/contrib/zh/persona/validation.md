# 验证

persona 遵从性验证套件检查的是 persona 的**属性是否真的驱动了 agent 的行为** ——
而不只是这些属性有没有出现在 prompt 里。它位于 `persona/validation/`。

对每个属性，我们跑一个*正向* persona（应当表现出该特质）和一个*反向* persona
（应当表现出相反特质），让 agent 产出轨迹/产物，再由 LLM judge 判断目标属性值有没有
体现在行为里。如果 persona 条件化确实生效，正向和反向两次运行应当能干净地分开。

套件覆盖 **10 个属性 × 4 种环境**（survey / chat / web / osapp-linux）。
每个 `(属性, 环境)` 组合都是 `persona/validation/tasks/` 下一个自包含的任务。

---

## 结构

```text
persona/validation/
├── tasks/      探针任务，每个 (env, attribute) 一个 —— probe-<env>_<attr>/
├── scripts/    matrix runner、LLM judge、报告构建器、辅助脚本
└── results/    入库的汇总报告（REPORT.md、report.json）
```

覆盖的属性：`code-comment-style`、`code-naming-verbosity`、`code-summary-documentation`、
`cog-emoji-use`、`cog-humor`、`cog-politeness`、`cog-storytelling`、`cog-use-of-jargon`、
`cog-verbosity`、`register`。

---

## 环境要求

- `uv`、Docker（用于容器化的 web/osapp 环境）
- 一个 OpenAI 兼容的 API 端点，persona 模型和 judge 都要用。

全部通过环境变量配置：

```bash
export OPENAI_API_KEY=sk-...                     # 必需
export OPENAI_BASE_URL=https://api.openai.com/v1 # 可选；任何兼容端点
export PERSONA_MODEL=gpt-4o                       # agent 运行所用的模型
export JUDGE_MODEL=gpt-4o                         # judge 运行所用的模型
```

---

## 运行

跑完整矩阵（每个单元格 1 个正向 + 1 个反向 persona）：

```bash
python persona/validation/scripts/run_matrix.py
```

迭代过程中缩小范围：

```bash
python persona/validation/scripts/run_matrix.py \
    --attrs cog-politeness,cog-humor --envs survey,chat --n 1
```

直接通过 Matraix Playground 跑单个探针 recipe：

```bash
persona/validation/scripts/run_probe.sh <recipe.yaml> [survey_task_path]
```

单独对一个已完成的 Matraix Playground 作业目录做判定：

```bash
python persona/validation/scripts/judge_adherence.py jobs/<job> \
    --attribute code_comment_style --value "Extensive inline comments"
```

从各单元格的分片构建汇总报告：

```bash
python persona/validation/scripts/build_report.py
```

---

## 注意事项

- judge 读取的是试次产出的任意轨迹/产物文本，因此它在四种环境下的工作方式是一致的。
- `reward`（任务完成度）**不是**这里的信号 —— 遵从性纯粹依据 agent 产生的行为来判定，
  与任务本身是否成功无关。
- 探针任务的指令刻意保持**中立**：只描述任务，绝不提及属性的方向，
  这样 persona 的特质必须靠自己浮现出来。

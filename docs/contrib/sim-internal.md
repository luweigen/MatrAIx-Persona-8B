# Simulation internals

How a MatrAIx simulation actually executes: what gets launched, how many agents run and
in what mode, how each agent's prompt is assembled, and what data comes back out.

This is a contributor-facing companion to [Environment](../environment/README.md) (which
covers *how to run* a job) and [Persona pipeline](../persona/pipeline.md) (which covers
*where personas come from*). Everything below is traced to the code that implements it.

---

## 1. What "a simulation" is

A simulation is one **job**: a batch of independent **trials**, each pairing one persona
with one task and running it to completion inside its own environment. There is no global
clock and no interaction between trials — the population effect is recovered afterwards,
at aggregation time, by grouping trial outcomes along persona dimensions.

```text
persona pool ──sample──▶ N personas
                            │
task folder ────────────────┼──▶ job YAML ──▶ harbor run
                            │                    │
                            │            ┌───────┴────────┐  (n_concurrent_trials)
                            │         trial 1  …  trial N
                            │            │                │
                            └────────────┴─ persona agent ─┴─▶ artifacts
                                                 │
                                            verifier ──▶ structured_output.json + reward
                                                 │
                                          aggregation.json (job level)
```

The three inputs are kept strictly separate, and this separation is what the prompt
assembly in §4 relies on:

| Input | Lives in | Answers |
|---|---|---|
| Persona | `persona/datasets/…/persona_NNNN.yaml` | *who* the simulated user is |
| Task | `application/tasks/<name>/` | *what* they are trying to do |
| Environment + agent | `environment/` | *how* it executes |

---

## 2. Frequency and mode

### There is no scheduler

Nothing in this repo runs simulations on a timer. Jobs are **on-demand batches**, started
one of three ways (all three converge on the same job config and the same artifact
layout):

| Surface | Entry point |
|---|---|
| CLI | `uv run harbor run -c configs/jobs/<recipe>.yaml` |
| Playground UI | interactive launch |
| Playground API | `POST /api/harbor/jobs` |

"Frequency" is therefore a property of how *you* drive it — CI, a manual sweep, a
one-off — not of the system. The only recurring machinery is job-level reporting, which
`harbor_job_service.py:704` (`_maybe_schedule_reporting`) kicks off once per job as trials
land.

### How many trials a job runs

`Job._init_trial_configs` (`environment/runtime/harbor/job.py:314`) builds the trial list
as a plain cross product:

```
trials = n_attempts × |tasks| × |agents|
```

Agents are the **inner** loop deliberately, so consecutive trials spread across model
providers and rate limits do not stack up.

Because the job generator emits *one agent entry per persona* (§3), `|agents|` **is** the
cohort size. A 12-persona survey job with `n_attempts: 1` and one task is 12 trials; bump
`n_attempts` to 3 and the same cohort runs 36 trials (3 repeats per persona), which is how
you measure within-persona variance.

### Concurrency and retries

| Knob | Default | Where |
|---|---|---|
| `n_concurrent_trials` | `4` | `environment/runtime/harbor/models/job/config.py:329` |
| `n_attempts` | `1` | `config.py:322` |
| `retry.max_retries` | `0` | `config.py:286` |
| `timeout_multiplier` | `1.0` | job YAML |

Concurrency is enforced by an `asyncio.Semaphore` in the trial queue
(`environment/runtime/harbor/trial/queue.py:152`); a failed trial is retried with
exponential backoff only if `max_retries` is raised above its default of 0, and the failed
trial directory is deleted before each retry. The checked-in example recipes deliberately
use `n_concurrent_trials: 1`–`2` — raising it is bounded by Docker, RAM, and API quota, not
by the framework.

For the two host-native profiles (`json_survey`, `user_sim_chat`) launched via the
Playground in `auto` mode, execution goes through `local_distributed_harbor.py`, which
fans the same concurrency number out over a `ThreadPoolExecutor` of
`min(n_concurrent_trials, len(manifests))` workers (`local_distributed_harbor.py:126`).

### Execution mode → trial profile → agent

`--execution-mode` picks a **trial profile**, and the profile picks the default agent.
Both tables live in `application/playground/backend/service/harbor_job_service.py:45`:

| Task `metadata.type` | Trial profile (`auto`) | Default agent | Environment |
|---|---|---|---|
| `survey` | `json_survey` | `persona-json-survey` | host |
| `chatbot` | `user_sim_chat` | `persona-user-sim` | host |
| `web` | `docker_agent` | `persona-openhands-sdk` | docker |
| `os-app` | `docker_agent` | `persona-computer-1` | use-computer / docker |

`--execution-mode force_docker` overrides everything to the `docker_agent` profile with
`persona-claude-code`; `smoke` is the minimal path. Path-based overrides in
`resolve_agent_name()` route `*browser-use*` → `persona-browser-use`, `*cocoa*` →
`persona-cocoa`, `*computer-use*` / `*os-app*` / `*cua*` → `persona-computer-1`.

Orthogonally, `MATRIX_EXECUTION_PLANE` selects `harbor` (in-process) or `remote` (dispatch
to a worker over HTTP).

---

## 3. Which agents run, and how many

### Selecting the cohort

`application/scripts/generate_application_job.py` samples the personas and writes the job
YAML. Sampling is one of three modes, all seeded (default `seed=42`):

- **Explicit** — `--persona-ids 0164 0029 …`, no sampling.
- **Random** — `sample_personas()` (`src/matraix/persona_job.py:216`), a plain
  `random.Random(seed).sample` over the filtered pool.
- **Stratified** — `sample_personas_stratified()` (`persona_job.py:166`) buckets the pool
  by the join of `stratifyFields`, takes `sample_size_per_value_group` from **each**
  bucket, then shuffles. A stratum with too few personas is a hard error, not a silent
  short-fill.

Filters and stratification fields normally come from the task's own
`persona_strategy.json`. For example
`application/tasks/example-survey_product-feedback/persona_strategy.json` restricts the
pool by `life_stage`, `age_bracket`, and `economic_motivation`, stratifies on
`economic_motivation × life_stage`, and asks for `sampleSize: 12`.

The default pool is the in-repo `persona/datasets/matraix-persona-dev-sample` (200
personas, `persona_job.py:20`); population-scale runs point at a local mirror of the
public Persona 1M coreset.

### One agent entry per persona

`build_application_job_config()` (`src/matraix/application_job.py`) then emits one agent
block per chosen persona — same agent class, same model, different `persona_path`:

```yaml
agents:
- name: persona-claude-code
  model_name: anthropic/claude-sonnet-4-6
  kwargs:
    persona_path: persona/datasets/matraix-persona-dev-sample/persona_0164.yaml
- name: persona-claude-code
  ...
```

So "how many agents" has two answers: **one persona-agent class** per job, instantiated
**N times**, once per trial.

### The agent roster

| Agent | Surface | Persona injection channel |
|---|---|---|
| `persona-json-survey` | survey, host-native | system prompt (structured-output call) |
| `persona-user-sim` | chat, host-native | system prompt (tool-calling loop) |
| `persona-claude-code` | generic docker | `append_system_prompt` |
| `persona-openhands-sdk` | web | single channel (`render_instruction`) |
| `persona-browser-use` | web | `PERSONA_SYSTEM` env → `extend_system_message` |
| `persona-cocoa` | macOS web | single channel (`render_instruction`) |
| `persona-computer-1` | OS app / CUA | dedicated `_identity_prompt` on Docker; single channel on use.computer / iOS |
| `persona-codex`, `persona-gemini-cli` | generic docker | CLI-specific |

### How many LLMs are actually in the loop per trial

This is the part that is easy to undercount. Depending on surface:

| Surface | LLM roles inside one trial |
|---|---|
| Survey | 1 — the persona answers the whole questionnaire in a single structured-output call |
| Chat | 3 — the persona simulator, the **system under test** (the chatbot sidecar, running its own model), and the persona again for the post-hoc self-report |
| Web / OS-app | 1 agent loop (many calls) + whatever the site/app itself runs |

Plus, once per **job** (not per trial), the reporting LLM
(`PLAYGROUND_REPORTING_LLM_MODEL`, default `openai/gpt-4o-mini`) for segment summaries and
judges — see §7.

Model defaults for the **persona**: the job YAML's `model_name` wins; otherwise
`resolve_persona_model()` falls back through `MATRIX_CHATBOT_PERSONA_MODEL` →
`MATRIX_PERSONA_MODEL` → `DEFAULT_PERSONA_MODEL` (`anthropic/claude-haiku-4-5`,
`packages/playground/src/playground/types.py:7`). The **SUT's** model is the sidecar's own
business; `MATRIX_CHATBOT_ENGINE` (default `gpt-4o-mini`) is forwarded into the request body
only when that sidecar's protocol declares an `engine_field`
(`packages/playground/src/playground/harbor/chat_eval.py:284`).

---

## 4. How the persona prompt is built

### Rule: persona is identity, task is task

The contract is stated in `PersonaMixin` (`environment/agents/matraix/agents/persona/mixin.py`):
persona text goes on a dedicated **identity/system** channel whenever the backend has one,
and only collapses into the instruction when it does not. Even in the collapsed case,
**identity leads and the task follows** — persona is never nested under a harness
"You are <tool-agent>… Task instructions:" wrapper.

The templates enforce a second rule: the rendered text must read as *who the model is*.
No persona ids, no schema versions, no "you are simulating", no "stay in character" cues
(`templates/persona_macros.md.j2`, header comment).

### The four stages

```text
persona_NNNN.yaml
   │  load_persona()            loader.py — detect schema v0 / v1 / v2
   ▼
dimensions{}  (up to 1290 attrs)
   │  build_dimension_narrative()   persona_dimension_catalog.py
   ▼
markdown sections  ["### Identity\n- Age bracket: 35-44\n…", …]
   │  Jinja render                  templating.py + templates/*.j2
   ▼
persona block  ──▶ injected on the agent's identity channel
```

**Stage 1 — load.** `load_persona()` (`persona/loader.py`) picks a schema version from the
file's shape: `dimensions` present → **v2**; domain blocks (`demographics`, `psychology`,
`communication`, `preferences`, `behavior`) or a `persona_id` → **v1**; otherwise **v0**
(`display_name` + `summary` / `system_prompt`).

**Stage 2 — narrative.** For v2 personas, `build_dimension_narrative()` walks the 1290-dim
catalog and turns raw attributes into grouped prose sections. What it drops matters as much
as what it keeps:

- null / empty / placeholder values (`_NULLISH`: `""`, `"none"`, `"n/a"`, `"unknown"`,
  `"prefer not to say"`, `"not a developer"`, …)
- values equal to the dimension's schema `defaultValue` — uninformative by construction
- source-dump dimensions (`_EXCLUDE_PREFIXES`: `nemotron_`, `wiki_`, `personahub_dimension_`,
  `oasis_dimension_`, `apple_primex_dimension_`, …) and any `External*` category

Survivors are grouped into 10 ordered sections — Identity, Career & education, Language &
communication, Personality & values, Current interaction state, Worldview, Interests,
Skills & expertise, Lifestyle & health, Developer & AI — plus an "Other attributes"
catch-all. Twelve session-state dimensions (`emotional_state`, `intent`, `time_pressure`,
`trust_level`, `device_context`, …) are force-routed into *Current interaction state* even
if their category metadata drifts.

Section order **is** truncation priority, but truncation is off by default:
`DEFAULT_PROFILE_MAX_CHARS = None`. The budget only engages if you set
`MATRAIX_PERSONA_PROFILE_MAX_CHARS`, and when it does, it keeps a contiguous prefix of each
section and appends `_…and N more attributes omitted to fit the context budget._`.

**Stage 3 — Jinja.** Two templates, rendered with `StrictUndefined`:

- `persona_system.md.j2` — identity only. Used for dedicated system channels.
- `persona_instruction.md.j2` — identity first, then `---`, then `## Task instruction`.
  Single-channel fallback.

Both branch on schema version: v2 → `render_persona_narrative`, v1 → `render_domains`
(the hand-written Demographics / Psychology / Communication / Preferences / Behavior
macros), v0 → `render_v0_identity`. A v1/v2 persona that *also* carries `system_prompt`
gets it appended after the generated block.

**Stage 4 — injection**, per agent, as listed in §3's roster table.

### Token budgets

A full 1290-dim profile is roughly 2–8k tokens, up to ~12k on dense personas
(`src/matraix/persona_agent_context.py`). Because persona text must never be truncated to
fit the task, budgets are reserved explicitly:

| Budget | Tokens |
|---|---|
| Persona profile | 16,000 |
| Task instruction / questionnaire / tool docs | 8,000 |
| Turn headroom (dialogue, screenshots, tool results) | 48,000 |
| **`max_input_tokens` floor** | **72,000** |
| Survey `max_output_tokens` | 16,384 |
| Chat `max_output_tokens` | 4,096 |

`apply_persona_context_to_agent_spec()` stamps these into every generated agent's
`model_info` idempotently, raising the floor to the model's native window when litellm
reports a bigger one.

### The user-simulator prompt (chat surface)

The chat persona's system prompt is assembled from four blocks in order
(`packages/playground/src/playground/user_sim/prompt.py`):

1. the rendered persona block (same `persona_system.md.j2` as everywhere else),
2. `current_date_block()` — "Today is Sunday, August 9, 2026, 14:32 UTC", from the host clock,
3. `sim_guidelines.md` — the behavioral contract,
4. `## Task instruction` + `## Task context` from the task folder.

`sim_guidelines.md` is worth reading in full; the load-bearing parts are:

- one user message per step, 1–3 sentences, plainspoken end-user register
- **progressive disclosure** — open with a realistic, incomplete request; do not dump a
  spec sheet; reveal constraints as follow-ups arrive
- never invent product facts, prices, or capabilities the assistant did not state
- end via the `end_conversation` tool, not a stop token in the message body

The post-conversation self-report reuses blocks 1, 2, and 4 but **omits the guidelines** —
`assemble_report_system_prompt()` — because the persona is no longer acting, it is
reflecting.

---

## 5. What happens inside one trial

### Survey — single structured-output call

`InprocessSurveyEvalRunner` (`packages/playground/src/playground/inprocess/survey_eval.py`)
builds a task prompt of `## Task instruction` + `## Context` + `## Questionnaire` +
`## Answer envelope`, then makes **one** `complete_json(system=persona, user=task)` call.
The whole questionnaire is answered in one shot; per-question `ask_question` trajectory
events are synthesized afterwards from the instrument. Output lands at
`/app/output/survey_result.json` as `{instrument, answers[], trajectory[]}`.

### Chat — tool-driven multi-turn loop

`run_playground_async()` (`packages/playground/src/playground/user_sim/runner.py:241`):

```text
sim.opening_action()                       # persona kickoff
loop (turn 1..max_turns):
    send persona message ─────────────▶ chatbot sidecar (SUT)
    assistant reply + structuredExposure ◀─┘
    sim.next_action(observation)           # persona picks the next tool call
    if decision != "continue": break
final_self_report()                        # persona fills user_feedback.json
```

The persona acts through exactly two core tools (`user_sim/tools.py`) — `send_message` and
`end_conversation(reason ∈ {satisfied, give_up, out_of_scope, transferred})` — plus
task-declared extras such as `upload_image` and `validate_output`. Only `send_message` text
reaches the chatbot; the `note` on `end_conversation` is private.

**`max_turns` is unbounded by default.** `MATRIX_CHATBOT_MAX_TURNS` is read at
`packages/playground/src/playground/harbor/chat_eval.py:100`; when unset, `max_turns` is
`None` and `_turn_indices()` returns `itertools.count(1)`. The conversation then runs until
the persona itself calls `end_conversation` or emits an empty message. Set the cap
explicitly for cost-bounded batches.

Every phase emits an event (`prompts`, `user_message`, `assistant_message`, `turn`,
`phase`, `done`) into `events.jsonl`, which is what the live viewer tails.

### Web / OS-app — agent loop in a container

The persona drives a real browser or desktop through `browser-use`, Playwright, OpenHands,
Cocoa, or a CUA provider. Every backend ends with `materialize_final_answer_file()`, which
mirrors `final_answer.txt` into host logs and `/app/output` — deliberately task-agnostic,
so parsing a named JSON schema out of it stays the task verifier's job.

---

## 6. What data a trial produces

```text
jobs/<job_name>/
├── <task>__<trial>/
│   ├── agent/                  trajectory, screenshots, CLI logs
│   ├── verifier/
│   │   ├── reward.txt          1 / 0
│   │   └── structured_output.json   ← the analysis payload
│   ├── artifacts/
│   │   ├── manifest.json       what was collected, from where
│   │   └── …                   mirrored container paths
│   ├── persona_meta.json       persona_path, schema_version, persona_id, agent
│   ├── events.jsonl            NDJSON live event stream
│   ├── instruction.md          materialized task text (host profiles)
│   ├── config.json             full trial config, for reproducibility
│   ├── result.json             TrialResult
│   └── trial.log
├── aggregation.json            job-level rollup
├── reporting_status.json       transient, while the reporting LLM runs
├── job.log
└── result.json
```

`persona.yaml` is also uploaded into the container at `/app/input/persona.yaml` so
in-container verifiers can check persona-conditioned expectations
(`mixin.py::_prepare_persona_trial`).

### `structured_output.json` — the contract between task and analytics

The verifier is a plain script (`tests/test.sh` → `tests/test_state.py`) that writes
`reward.txt` (1/0) and a structured payload. That payload is what the whole reporting layer
consumes, and its shape is fixed:

```jsonc
{
  "contexts": [{
    "key": "question.pricing_expectation",
    "label": "What would you expect to pay?",
    "contextType": "question_response",   // or decision / task_outcome / user_feedback
    "questionType": "likert",
    "facets": [
      { "key": "response",   "role": "primary",     "kind": "numerical",   "value": 7 },
      { "key": "reason",     "role": "explanation", "kind": "textual",     "value": "…" },
      { "key": "confidence", "role": "score",       "kind": "numerical",   "value": 0.8 }
    ]
  }]
}
```

Three facet **kinds** (`numerical` / `categorical` / `textual`) drive which statistics get
computed; four **roles** (`primary` / `explanation` / `score` / `evidence`) drive how they
are presented. `kind` follows the questionnaire's declared `questionType` where one exists
— `likert` → numerical, `single_choice`/`multi_choice` → categorical, `free_text` →
textual — rather than guessing from the value's shape.

For chat trials, the persona's `user_feedback.json` self-report is folded in as a
synthesized `user_feedback` context. Its fields are declared per task in
`input/self_report_schema.yaml`, defaulting to
`DEFAULT_CHATBOT_SELF_REPORT_SCHEMA` (`user_sim/self_report_contract.py`):
`needConstraintSatisfaction`, `personalPreferenceSatisfaction`,
`overallExperienceRating` (1–10), `reason`, `askedUsefulClarificationQuestions`,
`clarifyingNotes`, `trustLevel`, `feltUnderstood`, … Textual fields declare an `explains`
target so an explanation is bound to the field it explains instead of being guessed at.

---

## 7. What gets aggregated

`build_job_aggregation()` (`application/playground/backend/service/job_aggregation.py:151`)
scans every trial dir, reads each `structured_output.json`, and writes one
`aggregation.json` per job. Run it by hand with
`uv run python application/scripts/report_job.py <job>`.

### Coverage

```json
"coverage": {
  "trialCount": 12, "completedTrials": 12, "pendingTrials": 0,
  "artifactReadyTrials": 11, "completedWithoutArtifactTrials": 1
}
```

A trial counts as artifact-ready only if its payload exists *and* its `presenceCheck`
passed — so a trial that ran, failed its verifier, and produced nothing is visibly
distinguished from one that never ran.

### Per-facet statistics

Every `context.facet` becomes a field keyed `<contextKey>.<facetKey>`, aggregated by kind:

| Kind | Computed |
|---|---|
| `numerical` | `count`, `min`, `max`, `avg`, `std` (population), plus an exact per-value histogram with integer labels for Likert whole numbers |
| `categorical` | `count`, `distinctCount`, value counts ranked by frequency; list values are exploded so multi-select counts each option |
| `textual` | `count`, `uniqueCount`, TF-IDF theme clusters (≤6 themes), one representative sample per theme, and a heuristic prose summary |

Two corrections run before the split, because verifiers routinely mis-tag things:

- A textual facet whose values look like choice ids (short, no spaces or sentence
  punctuation, snake/kebab or uniform case) is promoted to **categorical**, so a real
  distribution is recovered instead of a word cloud — `_entries_look_categorical()`.
  Facets with role `explanation` or `evidence` are exempt.
- Discrete subject labels (chosen course / book / product titles) are always exact-counted,
  never theme-clustered — `DISCRETE_SUBJECT_LABEL_FACET_KEYS`.

Each field also carries `presentCount` / `missingCount` against `artifactReadyTrials`, so
non-response is measured rather than silently dropped.

### Cross-tabs against persona dimensions

This is where the population framing pays off. A task's `reporting.json` declares
distributions that cut a facet by persona dimensions:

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

Persona dimensions are read back from each trial's `persona_meta.json` → persona YAML.
When no dimensions are declared, the job's stratification fields are used, and an
auto-discovery pass proposes persona explorer facets — capped at
`PERSONA_DISTRIBUTION_MAX_CARDINALITY = 8` buckets so a high-cardinality dimension cannot
shatter the chart.

### LLM summaries and judges

Optional, off unless `PLAYGROUND_REPORTING_ENABLE_LLM` is set; model from
`PLAYGROUND_REPORTING_LLM_MODEL` (default `openai/gpt-4o-mini`). Two directive types, both
declarable in `reporting.json`:

- **`summaryAnalyses`** — e.g. `llm_bucket_summary`: "for each `values_priority` segment,
  summarize what these personas prioritized and what tipped their decision".
- **`signalScans`** (judges) — rubric checks over collected free text.

Both are grouped by `none` / `categorical` / `numeric_band` / `persona_attribute`. High
cardinality is chunked at 30 buckets per completion, with ≤2 samples per bucket truncated
to 400 chars. Every unit is fingerprinted, so a re-run reuses cached results for unchanged
inputs and only re-calls the LLM for what actually moved. Failures degrade to
`llm_failed` + an error string rather than aborting the aggregation.

---

## 8. What the persona pool represents

Everything above is mechanism. This section is about how far the results generalize, and
it is the one place where a reader can over-read the output. The default pool for
population-scale runs is the Persona 1M coreset, which is **600,000 human-grounded rows +
400,000 Full-DAG synthetic rows** (`persona/post_process/coreset_1m/build_coreset.py:28`).
Those two halves mean different things.

### Who the human sources are, and who they cover

The human sources are Wikipedia notable people (323,438), Amazon reviewers (97,915),
Stack Overflow respondents (113,120), GSS (63,532, US-only), PRISM (1,487), and a
508-row survey — adult, online, Anglophone- and Global-North-skewed throughout. Against
the global anchors in `coreset_1m/targets.json`:

| Target dimension | Global share | Human-source share | Coverage vs target |
|---|---:|---:|---:|
| South Asia | 25.2% | 8.1% | 0.32× |
| East Asia | 19.4% | 5.8% | 0.30× |
| Sub-Saharan Africa | 16.9% | 4.7% | 0.28× |
| North America | 4.8% | 34.7% | 7.22× |
| Under 18 (8.3 + 13.0 + 8.3) | 29.6% | 0.66% | 0.02× |
| Rural + nomadic | 36.0% | 6.9% | 0.19× |

Human-source shares are measured on the shipped release
(`persona/datasets/matraix-persona-1m/release/data`), decoding the packed attributes the
same way `build_coreset.py` does and taking each dimension's share over the human rows
where it is non-null: region is known on 474,507 of the 599,847 human rows, age_bracket
on 304,488, urbanicity on 182,174. Two caveats fall out of that: the majority of human
rows carry no urbanicity at all, so the 6.9% rural figure describes the third of the
block that does; and the shipped release actually has 599,847 human rows, not 600,000 —
`real_human_survey` materialized 355 rows rather than the 508 in `SOURCE_COUNTS`
(`manifest.json` records `rows: 999847`), so the current `build_coreset.py`, which hard-fails
on that mismatch, is not the exact script that produced the published build.

At country granularity the release itself has nothing — `region` is the finest packed
geography. But wiki rows keep their Wikidata QID in `metadata_json`, and the citizenship
(P27) the pipeline fetched and then discarded (`fetch_wikipedia_persona_seeds.py:441`) can
be re-joined: `persona/curation/existing_data/scripts/recover_wiki_citizenship.py` does
that against the live Wikidata SPARQL endpoint and writes
`release/derived/wiki_country.jsonl.gz`. **253,019 of the 323,438 wiki rows (78.2%)
resolve to at least one citizenship**; 22,351 of those (8.8%) hold more than one, and the
counts below take the first truthy statement as primary. 1,189 distinct values come back
because Wikidata keeps historical polities separate ("United Kingdom of Great Britain and
Ireland" is not "United Kingdom"); 52 countries have ≥1,000 rows, 176 have ≥100.

| Primary citizenship | Rows | Share of resolved |
|---|---:|---:|
| United States | 46,280 | 18.3% |
| India | 14,406 | 5.7% |
| United Kingdom | 13,144 | 5.2% |
| Japan | 9,855 | 3.9% |
| Canada | 7,131 | 2.8% |
| France | 7,078 | 2.8% |
| Germany | 5,771 | 2.3% |
| People's Republic of China | 5,055 | 2.0% |
| Italy | 4,731 | 1.9% |
| Brazil | 4,520 | 1.8% |

The Anglosphere (US, UK including the historical union, Canada, Australia, New Zealand,
Ireland) alone is ~30.4% of resolved rows — country-level confirmation of the region skew
above. Keep the semantics straight: this is **citizenship of notable people**, not
residence of a population; the GSS block (63,532 rows, US residents by construction) is
the only country-of-residence signal in the release. How to build country-targeted
cohorts from either — and what it would take to make `country` a first-class dimension —
is analyzed in `docs/contrib/zh/contrib/country-targeted-simulation.md`.

### The synthetic block is a residual, not an independent sample

Its target distribution is **not** the global target. `residual_targets()`
(`build_coreset.py:177`) computes, per dimension `d` and value `v`:

```
r_dv = p_dv · (H_d + 400,000) − h_dv
```

— the deficit the human-grounded rows leave against the global target. The dataset card
works a case where the global target is 60/40 but the synthetic target comes out 47.5/52.5,
precisely because the human component already overshot `A`.

So "what does the synthetic block represent" reduces to "who do the human sources miss" —
the low-coverage groups in the previous subsection's table.

The DAG's own generation prior adds an education anchor
(`metadata.persona8b_alignment.new_highest_education_prior`): 16.5% no formal schooling +
24.5% primary = **41% of humanity at or below primary education**. That group is absent
from Stack Overflow and Wikipedia by construction.

The synthetic 400k therefore carries the non-Western, non-online, under-18, rural,
low-formal-education majority of the world — exactly the part no web-derived corpus reaches.

#### Why generation is necessary, and when the block earns its keep

The gap cannot be closed by reweighting human rows: the missing cells hold no data to
amplify — the whole pool has 11 human rows aged 5–12, and no weighting scheme turns that
into a 13% global share. Any group the human sources cover at or near zero can only be
generated. The 400k are therefore not another independent sample but a patch shaped
exactly like the residual.

What the block does across usage scenarios:

| Scenario | Role of the synthetic block |
|---|---|
| Reading conclusions grouped by a single calibrated dimension (age / region / gender / urbanicity) | Its core job — pulls the marginal composition roughly right, so aggregates no longer represent only adult Anglophone internet users |
| Target group at or near zero in the human sources: minors, rural Global South, the 41% at or below primary education | The only coverage there is — simulations aimed at these groups necessarily run entirely on synthetic rows |
| Personas needing every dimension filled | Synthetic rows have all 1,290 dims non-null (human rows are heavily null; urbanicity is known for only a third), suiting probe / confounder designs that need values everywhere |
| Cross-dimension correlation questions ("do cost-sensitive rural users rate this lower?") | No help, possibly harm — it measures DAG priors (below); restrict with `--sources` to human pools |
| Cells the humans already overshoot (North America, 25–44, bachelor's-and-above) | Powerless — residuals fill, never trim (see "Calibration is one-directional") |

The trade in one sentence: **the synthetic block buys demographic correctness in the
marginals at the price of prior-driven fiction in the joint structure.** One more
boundary: the 60/40 split is a hard-coded constant (`build_coreset.py:27`); the repo
documents the mechanism (residual calibration) and the effect (`audit.json` target vs
achieved), but no rationale for why exactly 400k is on record.

#### The representation is 4-dimensional and marginal only

Hard calibration covers `age_bracket`, `region`, `gender_identity`, and `urbanicity` —
nothing else. The last two carry `weight: 0.5` and `quality: "medium"`, and their tails are
priors rather than measurements: the UN anchors only Woman/Man, so the 0.7% non-binary /
self-described / prefer-not-to-say tail is a schema prior; the World Bank anchors only the
urban/rural split, so the dense-urban / suburban / small-town three-way split is a schema
prior.

The remaining 1,286 dimensions have **no demographic anchor at all**. Their values come
entirely from the DAG's conditional structure.

#### That conditional structure is mostly authored, not estimated

Of the 5,984 annotated pairwise CPD edges in `persona/synthesis/graph/full_dag.json`
(`metadata.pairwise_evidence_annotation`):

| Evidence level | Edges | Share |
|---|---:|---:|
| `schema_semantic_prior` | 5,254 | 87.8% |
| `manual_structural_prior` | 406 | 6.8% |
| `weak_heuristic` | 167 | 2.8% |
| `raw_direct` | 153 | 2.6% |
| `raw_projected` | 4 | 0.1% |

**157 edges (2.6%) are data-backed**; `raw_backed_edge_count` is 107. Another 1,815 edges
are flagged `review_priority: high`. The two `source_calibration_tables` in the graph are
both Glottolog *language-taxonomy coverage* tables, not population prevalence — the dataset
card is explicit that CLDR was deliberately not used to hard-calibrate language because
"metadata is not population prevalence".

The graph's own metadata is honest about this: `interpretation` calls it a "typed mixed
relationship graph", and `modeling_principle` is "do not restrict the relationship graph
itself; restrict only numerical contribution through weights, shrinkage, and
repair/refinement procedures".

**Marginally the synthetic block is anchored to the real world; jointly it is a
plausibility model.** A 25–34 rural South Asian woman appears at roughly the right
frequency, but her values × media-consumption × risk-appetite *combination* is inferred
from semantic priors, not learned from measurements of that group.

#### Calibration is one-directional

Residuals are clipped at zero (`clipped = max(0.0, ...)`). Where the human component
already exceeds a target — North America, 25–44, bachelor's-and-above — synthetic rows
cannot subtract. That mass is recorded as infeasibility in `audit.json`, but the final 1M
stays skewed high in those cells. Calibration can fill, never trim.

#### What this means when reading results

- Conclusions resting on a **single calibrated dimension** (age, region, gender, urbanicity)
  are supported by the synthetic block — that is what it was built to fix.
- Conclusions resting on **cross-dimension correlation** — §7's `groupByPersonaDimensions`
  cross-tabs, "do cost-sensitive rural users rate this lower than urban ones" — measure the
  DAG authors' beliefs about that correlation on synthetic rows, not the population's
  behavior. For those, restrict the cohort with `--sources` to human-grounded pools and
  accept the sampling skew: every row then has a real record behind it.

One inconsistency worth knowing if you cite these numbers:
`pairwise_evidence_annotation.edge_count` says 6,830 while `evidence_level_counts` sums to
5,984 — the annotation pass appears to have run on an earlier graph snapshot. The shares
above use 5,984, the only self-consistent denominator; re-run
`annotate_pairwise_evidence_levels.py` before quoting them in a paper.

### Where the 1,290 dimensions themselves come from

The dimension list is not lifted from any single dataset. The architecture was fixed
first (`persona/curation/attribute_pool/docs/persona_schema_theoretical_basis.md`, which
states outright that the schema "should not directly copy DeepPersona, SCOPE, Nemotron,
or any single dataset"): McAdams' three levels of personality as the spine —
dispositional traits, characteristic adaptations, narrative identity — filled in with
validated instruments (Big Five, HEXACO, Facet MAP, IPIP, Schwartz values, moral
foundations), social-science surveys (WVS, GSS, PrimeX), and population grounding
(ACS PUMS, Nemotron), under ten pre-declared top-level categories.

Candidates then ran a six-step funnel (`persona/curation/attribute_pool/scripts/`):

| Step | Script | What it does |
|---|---|---|
| 1 aggregate | `aggregate_candidate_pool.py` | parse ~35 sources (full list in `persona/curation/existing_data/manifests/`) into a raw candidate pool; the curated subset targets 9,935 rows |
| 2 normalize | `normalize_candidate_pool.py` | canonical name, top-level category, measurement level, source family, quality tier, license risk, dedup keys — annotate, never merge |
| 3 rule dedup | `dedup_and_categorize_candidate_pool.py` | fold exact/near duplicates by source-family priority (psychometric 6 > official survey 5 > research dataset 4 > persona dataset 3) |
| 4–5 semantic dedup | `embedding_llm_dedup_pipeline.py` | embedding-retrieved pairs adjudicated by an LLM into confirmed merges plus a relation graph — the precursor of the Full-DAG |
| 6 final merge | `build_final_merged_attributes.py` | apply the confirmed merges; the survivors became `persona/schema/dimensions.json` |

The emitted schema is flat (`targetDimensions: 1290`; the `category` tag is UI grouping
only), and every dimension is categorical with at most 15 values so two dimensions pack
per byte in the 645-byte attributes vector. One auditability caveat: the intermediate
artifacts (raw pool, adjudication records) are deliberately excluded from the repo
(`persona/curation/attribute_pool/OUTPUTS.md`), so the exact 9,935 → 1,290 reduction can
only be reproduced by re-running the scripts, not verified from checked-in files.

### What each task type actually consumes from the source data

The four task types (`survey` / `chatbot` / `web` / `os-app`, §2's profile table) all
draw on the same two data planes. What each source's raw data contributed **upstream**,
at extraction time:

| Source | Raw data | Information used | Becomes |
|---|---|---|---|
| wiki | Wikipedia bio prose + Wikidata claims | biographical statements (LLM extraction with evidence quotes); P21/P27/P569 → gender / region / age | identity, career, interest dims; quotes land in `grounding` |
| amazon | per-reviewer review histories | review texts, LLM-inferred (`amazon_review_persona_inference_v1`, `prompt_variant` in `metadata_json`) | consumer preference / behavior dims |
| stackoverflow | SO 2023 survey answers | tech stack, experience, education responses, crosswalked to schema values | `dev_*` / `prog_*` / `tool_*`, education dims |
| gss | GSS survey responses (US) | demographics, religion, health, trust, socioeconomic answers (`metadata_json.observed`) | observed demographic / attitude dims |
| prism | PRISM alignment survey | observed demographics | demographic dims |
| real_human_survey | 355-row questionnaire | direct answers | dims |
| synthetic | none (Full-DAG sample) | — | all dims from the DAG's conditionals |

At **trial time** the funnel narrows sharply: only the decoded `dimensions` travel into
the persona YAML (`materialize_cohort`, `persona_1m_pool.py:662`) and from there through
§4's narrative pipeline. Three release columns never reach any surface — `descriptions`,
`grounding`, and `metadata_json` are provenance/audit only (no reference to them exists
under `packages/playground/` or `environment/agents/`). The `source` column is used for
cohort filtering (`--sources`) and analytics cards but is not rendered into the prompt,
and §4's `_EXCLUDE_PREFIXES` additionally drops source-dump dims (`nemotron_`, `wiki_`,
…) from the narrative. Since `populated_attribute_count` varies by source, which pool a
cohort draws from decides how much of the narrative is actually filled in.

**A worked example — one Amazon reviewer, end to end.** Each of the 97,915 amazon rows
is one reviewer (`metadata_json.user_id`): an extraction LLM reads that reviewer's full
review history under the `amazon_review_persona_inference_v1` protocol and infers
categorical values — a `musg_country` of "Love", a `pref_quality_vs_quantity` band —
for whatever the reviews can support. Those values become the release row, so the
persona is *an LLM-inferred, partial portrait of that user*, not the user: the values
are the extraction model's judgment rather than self-report, and dimensions the reviews
could not support are null, get dropped by §4's narrative pipeline, and are left to the
simulating model's improvisation. At trial time a second LLM acts the portrait out.
Nothing mechanically enforces that its output matches the profile — identity injection
is a prompt convention (§4) — so fidelity is measured rather than guaranteed: the
amazon pipeline's rating-holdout evaluator (`docs/persona/pipeline.md`) holds out real
ratings and checks whether persona-conditioned predictions recover them. Two LLMs in
sequence — one reads a portrait out of the reviews, another performs it — and what ties
the persona to the real person is that held-out evaluation, not the mechanism.

What each surface then does with those two planes:

| Task type | Persona information consumed | Purpose | Task-side raw data | Purpose |
|---|---|---|---|---|
| survey | full dimension narrative → system prompt of one structured-output call | condition every questionnaire answer on identity | `input/questionnaire.yaml`, `input/context.md` | the questions; product/scenario context |
| chatbot | narrative → user-simulator system prompt; rendered **again** for the post-hoc self-report | drive goals, tone, patience, vocabulary of the simulated user; then let the same identity grade the experience | `input/chatbot.yaml` / `protocol.md` (SUT sidecar), `input/self_report_schema.yaml` | configure the system under test; define the self-report contract |
| web | narrative → agent identity channel (per §3's roster) | steer choices and browsing behavior during the task | `instruction.md` + target site, `input/self_report_schema.yaml` | the goal; outcome capture |
| os-app | narrative → `_identity_prompt` / single channel | app-interaction behavior and the final decision | `instruction.md` + app environment, `input/self_report_schema.yaml` | the goal; outcome capture |

Downstream of all four, the same persona dimensions are read once more by §7's
aggregation — `groupByPersonaDimensions` cross-tabs and `reporting.json` directives —
which is where source-derived identity turns into population-style findings, subject to
every caveat above.

---

## 9. Reproducibility

What pins a run:

| Element | Pinned by |
|---|---|
| Which personas | `seed` (default 42) + pool + filters + stratify fields |
| The exact cohort | `<job>.meta.json` sidecar — `selectedPersonaIds`, `matchedCount`, retrieval plan |
| Prompts | persona YAML + `dimensions.json` + the two Jinja templates |
| Task | task folder at a git revision |
| Trial config | `config.json` inside each trial dir |

Generated job YAMLs carry a provenance header naming task, execution mode, trial profile,
agent, stratification, sample/matched/pool sizes, seed, and the selected persona ids.

Two things that are **not** pinned and will drift between runs: `current_date_block()`
reads the host clock, and model providers are not version-locked beyond the `model_name`
string.

---

## 10. File index

| Concern | File |
|---|---|
| Trial cross-product, job loop | `environment/runtime/harbor/job.py` |
| Concurrency, retries | `environment/runtime/harbor/trial/queue.py` |
| Trial directory layout | `environment/runtime/harbor/models/trial/paths.py` |
| Profile / agent resolution | `application/playground/backend/service/harbor_job_service.py` |
| Cohort sampling | `src/matraix/persona_job.py`, `application/scripts/persona_retrieval.py` |
| Job YAML generation | `application/scripts/generate_application_job.py`, `src/matraix/application_job.py` |
| Persona load, schema detection | `environment/agents/matraix/agents/persona/loader.py` |
| 1290-dim → prose | `src/matraix/persona_dimension_catalog.py` |
| Prompt templates | `environment/agents/matraix/agents/persona/templates/*.j2` |
| Injection contract | `environment/agents/matraix/agents/persona/mixin.py` |
| Token budgets | `src/matraix/persona_agent_context.py` |
| Survey loop | `packages/playground/src/playground/inprocess/survey_eval.py` |
| Chat loop, tools, guidelines | `packages/playground/src/playground/user_sim/` |
| Self-report schema | `packages/playground/src/playground/user_sim/self_report_contract.py` |
| Aggregation and statistics | `application/playground/backend/service/job_aggregation.py` |
| Reporting CLI | `application/scripts/report_job.py` |
| Coreset build, residual targets | `persona/post_process/coreset_1m/build_coreset.py` |
| Global marginal anchors | `persona/post_process/coreset_1m/targets.json` |
| Wiki citizenship recovery | `persona/curation/existing_data/scripts/recover_wiki_citizenship.py` → `release/derived/wiki_country.jsonl.gz` |
| 1,290-dim schema derivation | `persona/curation/attribute_pool/` (docs + step scripts) → `persona/schema/dimensions.json` |
| Synthesis graph and edge evidence | `persona/synthesis/graph/full_dag.json` |

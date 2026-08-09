# Application

`application/tasks/` 下由 persona 驱动的**产品场景**：一个模拟用户去做问卷、
与 chatbot 对话、浏览网站或使用原生应用；verifier 给这次试次打分；批量报告汇总整个 cohort。

## 任务类型

| 类型 | 参考任务 | 说明 |
|------|----------------|-------|
| Survey | `example-survey_product-feedback` | 宿主机 auto；表单 / 问卷 |
| Chat | `example-chat-api_support_chatbot` | 宿主机 auto + 可选 sidecar |
| Web | `example-web-playwright_quote-choice` | Docker；见 [web 交互](../environment/web-interaction.md) |
| OS-app | `example-computer-use-linux_note-to-csv` | Docker 或 use.computer（macOS/iOS） |

## 编写一个任务（唯一路径）

1. **契约** —— [`application/task-spec/README.md`](../../../../application/task-spec/README.md)
   （类型图、指标、报告）。深入阅读：
   [`application/task-spec/docs/`](../../../../application/task-spec/docs/authoring-bundle.md)。
2. **检查清单** —— [task-guide.md](task-guide.md)（`task.toml`、注册）。
3. **复制** `application/tasks/` 下的 `example-*`，改写它，然后按
   [快速上手](../quickstart.md)做冒烟测试。

运维相关的说明也在 [`application/tasks/README.md`](../../../../application/tasks/README.md)。

## 运行

| 方式 | 位置 |
|-----|--------|
| 动手路径 | [快速上手](../quickstart.md) |
| Playground UI | 快速上手 § Playground |
| HTTP API | [playground-api.md](playground-api.md) |
| Job recipe / 生成器 | [配置](../configuration.md) · 快速上手 § CLI |

```bash
uv run python application/scripts/generate_application_job.py \
  --task application/tasks/example-survey_product-feedback \
  --execution-mode auto \
  --persona-ids 0042
uv run harbor run -c configs/jobs/application-task-job-recipe/<generated>.yaml
```

## 相关

| 文档 | 作用 |
|-----|------|
| [手册](../README.md) | 文档首页 |
| [快速上手](../quickstart.md) | 首次运行 |
| [任务契约](../../../../application/task-spec/README.md) | 规范与指标 |
| [Persona](../persona/README.md) | 池、1M、采样 |
| [Environment](../environment/README.md) | Matraix Playground、agent、镜像 |

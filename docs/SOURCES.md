# 来源与授权说明 · #17322 游戏后端可观测性建设：带标签指标与直方图分桶、Prometheus 文本、父子 Span 追踪、日志关联与告警冷却、SLO 错误预算

- **原创声明**：本 Harbor 任务环境（任务说明、环境骨架、参考解、判分测试、里程碑拆解与依赖图、变异测试、模型试做与反作弊审计记录）全部由
  `maple-api` 原创编写，为本次交付新作，不复制任何第三方代码库、题面或数据集。
- **授权范围**：交付物授权买方用于 AI 训练与评测（含 AI 模型训练与评测场景），并允许改写加工、二次分发与商业使用；无附加限制。授权全文见根目录 `LICENSE`。
- **素材来源**：无外部素材。所有示例指标名、标签、trace/span id、日志消息、告警规则名与时间戳均为虚构的测试夹具（fixture），
  在测试代码内即时生成；不含任何真实生产数据、有效凭证、个人隐私或无权对外交付的第三方内容。
- **依赖许可**：仅使用 Python 3.12 标准库（PSF License，`hashlib`、`math`、`re`、`collections`、`typing`）；判分工具 pytest（MIT）、
  ruff（MIT）、mypy（MIT）、PyYAML（MIT）仅在本地开发/判分阶段使用，不随交付物分发源码。
- **可追溯性**：`docs/PROVENANCE.md` 记录初版与对抗性 QA 加固的逐项变更；`docs/test-results.txt`、`docs/mutation_report.json`、
  `docs/run-telemetry.jsonl`、`docs/audit_record.json` 为可复现的实测输出（无绝对路径）；Git 提交历史保留构造记录。

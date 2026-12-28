# Harbor 任务环境 · #17322 游戏后端可观测性建设：带标签指标与直方图分桶、Prometheus 文本、父子 Span 追踪、日志关联与告警冷却、SLO 错误预算

- 类型：可观测性建设 · 领域：游戏后端 · 难度：expert · 超长程（Ultra Long Horizon）
- 环境：Python 3.12（仅标准库，**纯内存组件**，无数据库、无网络、无第三方运行时依赖）
- 入口：`scripts/run.sh`（版本 → 结构校验 → 空提交必失败 → 参考解注入 → 变异测试 → 参考解 pytest -v → ruff → mypy）

## 交付内容

- `task.yaml`：Harbor 任务定义（`format: harbor`，`database: none`，`reference_must_pass` / `empty_must_fail` / `min_kill_rate: 1.0`）
- `instruction.md`：完整任务说明（27,180 字符 / 37,587 字节 / 524 行）：3 常量、7 异常（直接继承 `Exception`，逐字 `args` 约定）、5 类 1 函数签名与默认值、公开属性、通用输入校验规则（文本/有限数字/整数/指标名/标签/桶/浮点漂移）、每个方法的算法/判定顺序/边界/公式与确定性示例、边界速查表、6 项验收标准
- `milestones.json` + `docs/dag.md`：6 个里程碑、依赖 DAG（8 条显式 `edges`）、每里程碑检查点与检查命令、遥测字段（开始/结束时间戳、`wait_ms`、`tokens_in/out`、`agent_turns`）
- `starter/`：空提交骨架（192 字节 `NotImplementedError` 桩）
- `solution/solve.sh` + `solution/app/game_observability.py`：参考解（3 常量 / 7 异常 / 5 类 1 函数 / bool·NaN·Inf·空白串守卫 / `round(...,9)` 漂移消除 / `sha256` 前 8 字节大端采样 / 防御性副本）
- `tests/test_outputs.py`：判分测试（40 条：12 条包级 AC 检查 + 28 条行为/边界/对抗；autouse 夹具禁用 socket）
- `scripts/run.sh`：一键复现 gates（100755），输出脱敏写入 `docs/test-results.txt`
- `scripts/validate_structure.py`：结构 / DAG / 遥测 / 审计 / 许可 / 无网络无数据库 / bool·NaN 守卫 / 舍入 / 副本 / 异常 / 题面契约短语 静态不变量复核
- `scripts/mutation_check.py`：148 个语义变异体 → `docs/mutation_report.json`
- `scripts/run_milestones.py`：拓扑回放 6 个里程碑检查 → `docs/run-telemetry.jsonl`
- `environment/`：运行环境说明、`requirements-dev.txt`（pytest/ruff/mypy/PyYAML）、`check_env.py` 自检
- `docs/`：`SOURCES.md`（来源与授权）、`PROVENANCE.md`（14 项对抗性 QA 加固记录）、`audit_record.json`（模型试做 completed + 反作弊审计 passed 7 项）、`model-trial.md`、`anti-cheat-audit.md`、`dag.md`（Mermaid 依赖图）、`test-results.txt`、`mutation_report.json`、`run-telemetry.jsonl`
- `LICENSE`、`.github/workflows/ci.yml`、`.gitignore`

## 验收标准（AC 1:1 对照）

| # | 客户验收标准 | 交付与证据 |
|---|---|---|
| 1 | 一个 Harbor 任务环境「游戏后端·可观测性建设」：任务说明、环境、参考解、判分测试齐全，环境可稳定复现 | `task.yaml`（`format: harbor`、`database: none`）、`instruction.md`（27,180 字符完整契约）、`environment/`（`check_env.py` 自检）、`solution/app/game_observability.py`（参考解）、`tests/test_outputs.py`（40 条）、`scripts/run.sh` 一键复现 → `ALL GATES PASSED`（`docs/test-results.txt`） |
| 2 | 参考解通过判分，空提交不通过 | `scripts/run.sh` 步 2 空提交 exit 1（全部业务用例失败）；步 5 参考解 `40 passed`；`task.yaml` 的 `reference_must_pass: true` / `empty_must_fail: true` |
| 3 | 测试经变异测试验证并附结果 | `scripts/mutation_check.py` → `docs/mutation_report.json`：148 / 148 语义变异体 killed、`kill_rate: 1.0`（逐条记录 `description` / `module` / `failed_tests`） |
| 4 | 附里程碑拆解、依赖图、各里程碑检查点 | `milestones.json`（M1–M6 + `edges` 8 条 + `telemetry` 8 字段）、`docs/dag.md`（Mermaid 依赖图与检查点表）、`scripts/run_milestones.py` → `docs/run-telemetry.jsonl`（6 行全 exit 0） |
| 5 | 交付前完成一次模型试做与反作弊审计并附记录 | `docs/model-trial.md`（隔离目录 `.trial-17322/` 仅依据 `instruction.md` + `starter/` 从零实现 500 行 → 40 passed）、`docs/anti-cheat-audit.md`（7 项检查全部 pass）、`docs/audit_record.json`（`model_trial.status=completed/result=passed`、`anti_cheat.status=passed`） |
| 6 | 附来源与授权说明 | `docs/SOURCES.md`（原创声明、AI 训练与评测授权、无外部素材、依赖许可）、`docs/PROVENANCE.md`、`LICENSE`（worldwide, perpetual, irrevocable, royalty-free；AI training and evaluation；modify；redistribute） |

## 复现

```sh
python3 environment/check_env.py
sh scripts/run.sh                  # structure -> empty fails -> reference -> mutation(148) -> pytest(40) -> ruff -> mypy
python3 scripts/run_milestones.py  # 6 milestones -> docs/run-telemetry.jsonl
```

## 判分

```sh
HARBOR_WORKDIR=<submission> python3 -m pytest tests/test_outputs.py -v
```

`HARBOR_WORKDIR` 指向提交根目录，根目录下必须有 `app/__init__.py` 与 `app/game_observability.py`。

## Data handling and safety

- 运行期无任何网络访问；判分测试用 autouse 夹具禁用 `socket.socket` / `socket.create_connection`。
- 运行期不使用数据库、不读写文件、不读取系统时钟或随机源（不导入 `time`/`datetime`/`random`/`secrets`/`uuid`）；
  所有时刻由调用方以 `now` 传入，结果确定可复现。
- 所有示例指标名、标签、trace/span id、日志消息、告警规则与时间戳均为测试内联生成的虚构夹具；参考解不含任何夹具字面量、真实凭证、个人数据或生产数据。
- 包内无第三方源码；判分工具（pytest / ruff / mypy / PyYAML）仅在开发与判分阶段使用。

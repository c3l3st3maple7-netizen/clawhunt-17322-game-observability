# 里程碑拆解与依赖图 · #17322

## 依赖图（Mermaid）

```mermaid
graph TD
  M1["M1 环境与规格骨架<br/>check_env.py + validate_structure.py"]
  M2["M2 带标签指标注册表与直方图<br/>pytest -k 'metrics'"]
  M3["M3 父子 Span 追踪<br/>pytest -k 'tracer'"]
  M4["M4 日志关联与错误率窗口<br/>pytest -k 'log'"]
  M5["M5 告警状态机与 SLO 错误预算<br/>pytest -k 'alert or slo'"]
  M6["M6 判分测试、变异、审计与文档<br/>sh scripts/run.sh"]
  M1 --> M2
  M1 --> M3
  M1 --> M4
  M1 --> M5
  M2 --> M6
  M3 --> M6
  M4 --> M6
  M5 --> M6
```

## 里程碑与检查点

| 里程碑 | 依赖 | 检查点 | 检查命令 | 估算（分钟） |
|---|---|---|---|---|
| M1 环境与规格骨架 | — | Python ≥ 3.12、任务包文件齐全；task.yaml / instruction.md / validate_structure.py 通过；`app.game_observability` 可导入且 3 常量、7 异常、5 类、1 函数齐全 | `python3 environment/check_env.py && python3 scripts/validate_structure.py` | 90 |
| M2 带标签指标注册表与直方图 | M1 | 指标名 `^[a-zA-Z_:][a-zA-Z0-9_:]*$` 与标签名正则、标签值 str 且键升序规范化；`_kinds` 类型绑定；桶严格升序正数且布局不可变；`value_ms <= bucket` 含等号归桶、超出落 `+Inf`；`snapshot` 排序与副本；`prometheus_text` 确定性行、标签转义、`_fmt`、`le=+Inf`/`_sum`/`_count`、末尾换行 | `python3 -m pytest tests/test_outputs.py -k 'metrics' -q` | 90 |
| M3 父子 Span 追踪 | M1 | `sha256` 前 8 字节大端 `% 10000` 采样、`round(rate*10000)` 阈值；`DuplicateSpan`/`UnknownParent`/`UnknownSpan`/`UnknownTrace` 的 args 约定；FIFO 容量淘汰先查父后淘汰；`end_span` 首次结束写 `round(ms, 3)`；`spans` 按 `(started_at, span_id)` 排序并返回副本；`trace_summary` 五键、根取 `(started_at, span_id)` 最小 | `python3 -m pytest tests/test_outputs.py -k 'tracer' -q` | 90 |
| M4 日志关联与错误率窗口 | M1 | `InvalidLevel`（大小写敏感）与空白消息校验；记录键 `level/message/trace_id/span_id/ts`；`query` 含等号过滤、保持 emit 顺序、返回副本；`error_rate` 左开右闭 `(round(now-window,9), now]`、空窗口 0.0、`round(...,4)`；`stats` 四键按 `LOG_LEVELS` 顺序 | `python3 -m pytest tests/test_outputs.py -k 'log' -q` | 90 |
| M5 告警状态机与 SLO 错误预算 | M1 | 规则校验与规范化、公共属性 `rules`；OK/PENDING/FIRING 转移、`round(now-pending,9) >= for_sec`、`round(now-last_fired,9) < cooldown_sec`、`SUPPRESSED` 不写回状态、重置语义、时钟倒退；`slo_error_budget` 校验顺序、`allowed_failed`/`remaining`/`exhausted`/`burn_rate`/`achieved_bp` 公式与边界 | `python3 -m pytest tests/test_outputs.py -k 'alert or slo' -q` | 90 |
| M6 判分测试、变异、审计与文档 | M2, M3, M4, M5 | 空提交失败、参考解全量通过、148/148 语义变异体被杀 (kill_rate 1.0)、ruff/mypy 0、模型试做与反作弊审计 completed/passed、遥测 6 行 × 8 字段、结构校验 ok:true | `sh scripts/run.sh` | 150 |

依赖边（8 条）：M1→M2, M1→M3, M1→M4, M1→M5, M2→M6, M3→M6, M4→M6, M5→M6（与 `milestones.json` 的 `edges` 一致）。

## 遥测记录

`scripts/run_milestones.py` 按拓扑序回放每个里程碑的检查命令，并写出 `docs/run-telemetry.jsonl`；
每行包含 `milestone_id, timestamp, started_at, finished_at, wait_ms, tokens_in, tokens_out, agent_turns`
（另附 `check`, `exit_code`, `duration_ms`, `mode`）。回放为确定性 shell / pytest 工作，不调用 LLM，
因此 token 与 turn 计数为 0；`wait_ms` 记录检查前的外部等待（回放无等待，为 0）；
`started_at` / `finished_at` / `timestamp` 为真实 UTC 时间戳，`duration_ms` 为实测耗时。

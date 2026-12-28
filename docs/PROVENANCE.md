# 可追溯性 / Provenance · #17322

| 项 | 内容 |
|---|---|
| 任务 ID | 17322 |
| 标题 | 游戏后端可观测性建设：带标签指标与直方图分桶、Prometheus 文本、父子 Span 追踪、日志关联与告警冷却、SLO 错误预算 |
| 类型 / 领域 | 可观测性建设 · 游戏后端 · expert · Ultra Long Horizon（估算 18h / 72h 窗口） |
| 作者 | maple-api（原创，2026-12-27 初版；2026-12-28 对抗性 QA 加固） |
| 初版位置 | 本地 PoC `bids-20261227/17322`（归档，不改动） |
| 加固版本 | `poc-17322`（本仓库，公开 GitHub 仓库交付） |
| 构造方式 | 依据题面规格从零编写参考解、判分测试、148 个语义变异体、遥测回放与审计记录；未使用任何第三方代码、题面或数据集 |
| 外部素材 | 无。所有指标、标签、trace/span、日志、告警与时间戳示例均为测试内联生成的虚构夹具 |
| 真实数据 / 凭证 / 隐私 | 无（审计脚本对夹具字面量与凭证形态做静态扫描，0 命中） |
| 运行期依赖 | Python 3.12 标准库（PSF License：`hashlib`、`math`、`re`、`collections`、`typing`）；纯内存，无数据库、无网络 |
| 判分工具依赖 | pytest、ruff、mypy、PyYAML（MIT 系许可，仅开发/判分） |
| 授权 | 见根目录 `LICENSE` 与 `docs/SOURCES.md`：允许买方用于 AI 模型训练与评测、改写加工与再分发 |
| 复现产物 | `docs/test-results.txt`（`sh scripts/run.sh` 原样输出，绝对路径已脱敏）、`docs/mutation_report.json`、`docs/run-telemetry.jsonl`、`docs/audit_record.json` |
| 提交历史 | 公开仓库 `clawhunt-17322-game-observability` 的 Git 提交保留构造记录 |

## 对抗性 QA 加固记录（2026-12-28）

| # | 发现 | 处置 |
|---|---|---|
| 1 | 初版 `instruction.md`（3,951 字节）只有 5 条目标概述：未列 3 常量 / 7 异常 / 5 类 1 函数签名与默认值 / 公开属性，未定义校验规则与校验顺序、采样端序、返回键集合、Prometheus 文本格式与 `_fmt`、告警状态机表、DDL 不适用声明与任何确定性示例 → 仅依据初版题面的模型必然口径不一致 | 重写 `instruction.md`（27,180 字符 / 37,587 字节 / 524 行）：常量、异常（直接继承 `Exception`、逐字 `args`）、逐字签名与默认值、公开属性、通用校验规则、无 DDL 声明、每个方法的算法/判定顺序/边界/公式与 40+ 确定性数值示例、边界速查表；`test_instruction_documents_public_api` 与 `validate_structure.py` 每次 gate 复核 80+ 符号与短语 |
| 2 | 初版把 `bool` 当整数/数字接受：`inc(..., value=True)`、`set_gauge("x", True)`、`observe("x", True)`、`buckets=(True, 10)`、`Tracer(max_spans=True)`、`Tracer(sample_rate=True)`、`emit(..., now=True)`、`evaluate(..., for_sec=True)`、`slo_error_budget(True, 0, 9900)` 全部通过 | 新增 `_require_number` / `_require_int`（`isinstance(value, bool)` 守卫）并在题面写明；各测试的校验矩阵逐入口覆盖 |
| 3 | `NaN`/`Inf` 未守卫：`inc("h", value=NaN)` 把计数器写成 NaN；`observe("t", NaN)` 落入 `+Inf` 桶且 `sum` 变 NaN；`buckets=(5, NaN)` 通过 `sorted` 检查；`end_span(now=NaN)` 写入 NaN 时长；`emit(now=NaN)`、`error_rate(NaN, now)` 返回 0.0；`AlertEvaluator` 的 `for_sec=NaN` 永远 PENDING、`threshold=NaN`；`slo_error_budget(NaN, ...)` 产出 NaN 结果 | 统一 `_require_number`（`math.isfinite`）在全部入口拒绝 `NaN`/`±Inf` 并抛 `ValueError`；每个入口有 NaN/Inf 用例 |
| 4 | 非 `int` 参数被静默转换或泄漏内置异常：`Tracer(max_spans=2.5)` 截断为 2、`slo_error_budget(10.5, ...)` 接受浮点、缺少 `threshold` 抛 `KeyError`、`comparator=1`、空 `name` 等 | `_require_int` 拒绝 `float`/`bool`，`_require_text` 拒绝空串/空白/非 `str`，规则缺少 `threshold` 抛 `ValueError` 并写进题面；`test_*_validation` 覆盖 |
| 5 | 空白 / 非法名称与标签：`inc("  ")` 通过（只查 `not name`）、`"1bad"`/`"a-b"`/`"a b"` 生成非法 Prometheus 文本、`labels={"a": 1}` 被 `str()` 强转、非 dict 标签泄漏 `AttributeError`、标签值中的 `"`、`\`、换行未转义 | 指标名正则 `^[a-zA-Z_:][a-zA-Z0-9_:]*$`、标签名正则 `^[a-zA-Z_][a-zA-Z0-9_]*$`、标签值必须 `str`（空串合法）、`_escape_label_value` 按 `\`→`\\`、`"`→`\"`、换行→`\n` 转义并写入题面 |
| 6 | 指标类型冲突与桶布局不可变缺失：同一 `name` 先 `inc` 再 `set_gauge`/`observe` 生成重复且类型冲突的 Prometheus 行；同一 `(name, labels)` 用不同 `buckets` 再次 `observe` 会静默重置已有计数与总和 | 新增 `_kinds` 名称→类型绑定（混用抛 `ValueError`，校验失败不绑定）；已存在直方图的桶布局不一致抛 `ValueError` 且不改数据；`test_metrics_type_conflict_binding`、`test_metrics_observe_validation_and_buckets_mismatch` 覆盖 |
| 7 | 桶序列校验缺陷：`list(buckets) != sorted(buckets)` 允许重复桶 `(5, 5, 10)`、`NaN` 桶通过排序、字符串 `"5,10"` 被按字符拆分、`buckets=5` 泄漏 `TypeError` | `_require_buckets` 要求非空 `list`/`tuple`、每个元素为正有限数、严格升序，失败一律 `ValueError`；题面与边界表写明 |
| 8 | `_fmt` 精度缺陷：`f"{value:.4f}".rstrip("0").rstrip(".")` 把 `0.00001` 输出成 `"0"`、`1.23456` 截为 `1.2346`，浮点累加 `0.1+0.2` 在文本中输出长尾；`-0.0` 与 `-5.0` 未见定义 | `_fmt` 固定为「整数值 → `str(int(v))`；否则 `repr(round(v, 9))`」并写入题面；`test_metrics_prometheus_text_format`、`test_metrics_prometheus_text_sort_and_fmt` 覆盖 `1e-05`、`0.3`、`-0.0`、`-5`、`2.5` 等 |
| 9 | 采样口径缺失：初版只说「`sha256` 前 8 字节 `% 10000`」未写端序与舍入；边界 `bucket == threshold`、极小采样率行为未定义 | 题面固定 `int.from_bytes(digest[:8], "big") % 10000 < round(sample_rate * 10000)`，给出 6 个参考桶值（`trace-0`→3202、`trace-4`→8092、`a`→2250、`b`→7946、`t1`→986、`t2`→3920），并测试 `bucket==5000` 严格小于与 `0.12346*10000=1234.6 → 1235` 的 `round` 口径 |
| 10 | `Tracer` 语义缺口：`trace_summary` 的 `root_span` 平局取字典插入序（非 `span_id`）；`start_span`/`end_span`/`spans` 返回内部 dict 引用可被调用方篡改；`end_span` 二次调用未定义；跨 trace 的 `parent_id` 与已结束父 span 未测；淘汰按插入序还是 `started_at` 未写 | 题面写明 `root_span` 取 `(started_at, span_id)` 最小、全部返回副本、`end_span` 首次结束为准（再次调用只校验不改字段）、父必须同 trace 且未结束、淘汰为 FIFO 插入序且发生在父检查之后；对应测试覆盖 |
| 11 | 时间差浮点漂移：`end_span` 0.1→0.3 得 `199.99999999999997`；`error_rate` 窗口左端点 `0.3-0.2 = 0.09999999999999998` 误把边界记录计入；告警 `for_sec`/`cooldown_sec` 在 0.1/0.3 边界失准；`trace_summary` 时长未舍入 | 统一 `round(..., 9)` 比较（`cutoff = round(now - window_sec, 9)`、`round(now - pending_since, 9) >= for_sec`、`round(now - last_fired, 9) < cooldown_sec`）与 `round(ms, 3)` 时长并写入题面；三个漂移测试与变异体覆盖 |
| 12 | 告警与 SLO 语义缺口：`SUPPRESSED` 是否写回内部状态未定义；重置后是否仍受冷却约束未定义；`state()` 未注册抛 `KeyError`；`for_sec=0`/`cooldown_sec=0`/时钟倒退未测；`slo_error_budget` 的校验顺序、`InvalidCounts` 的消息与 `args`、`bool`/`float` 参数、`total=0` 与 `target_bp=10000` 边界未写 | 题面给出完整状态机表与 10 行示例、`state()` 只返回 OK/PENDING/FIRING、重置后冷却只在 `state == FIRING` 分支生效、SLO 四步校验顺序与 5 键返回、10 组数值示例；对应测试覆盖 |
| 13 | 任务包自相矛盾与证据缺口：`task.yaml` 写 `database: sqlite` 但任务为纯内存；`instruction.md` 写「仅标准库 + sqlite3（…无数据库）」；`packages` 缺 `PyYAML`；`SOURCES.md` 残留无关领域词（患者/租户/供应商/订单）与 `sqlite3` 表述；缺 `environment/`、`LICENSE`、`.github/workflows/ci.yml`、`docs/dag.md`、`docs/model-trial.md`、`docs/anti-cheat-audit.md`、`docs/PROVENANCE.md`、`docs/run-telemetry.jsonl`、`scripts/run_milestones.py`；`milestones.json` 无显式 `edges`；`pyproject.toml` 未排除 `.trial-*` | `database: none`、移除 sqlite3 表述并加「数据与存储（无 DDL）→ DDL 不适用」一节、补 `PyYAML`；补齐 `environment/`、`LICENSE`、CI、`docs/dag.md`（Mermaid + 检查点表）、`scripts/run_milestones.py`、`milestones.json` 显式 8 条 `edges`、`.gitignore`、`pyproject.toml` 排除 `.trial-*`、重写 `SOURCES.md` |
| 14 | 判分测试过弱：初版仅 10 条测试、3 个变异体、`audit_record.json` 为 pending、`mutation_report.json` 缺 `task_id`/`python`/`failed_tests`；无自动禁网夹具；无禁用模块/时钟/数据库扫描、无 starter 桩检查、无参考解安全扫描、无环境清单/CI/遥测/审计/题面契约检查 | 扩充为 **40 条测试**（12 条包级 AC 检查 + 28 条行为/边界/对抗；autouse 夹具禁用 socket；AST 扫描禁用模块与时钟/随机）；**148 个语义变异体全部被杀**（`docs/mutation_report.json` 逐条记录 `description`/`module`/`failed_tests`）；补齐全部包级测试与 `validate_structure.py` 静态不变量 |

## 评测维度加固（新增覆盖）

- **边界值**：`value_ms == bucket` 含等号归桶（`25.0`→`25`、`1000.0`→`1000`）；`0.0` 落首桶；超最大桶落 `+Inf`；`remaining == 0` 即耗尽；`failed > total` 先于 `target_bp` 校验；`max_spans=1`；`now == started_at` 得 `0.0`；`for_sec`/`cooldown_sec` 的 `0` 与等号边界；`target_bp=1` 与 `10000`；`total=0`。
- **浮点确定性**：时长 `0.1→0.3 = 200.0`（含 `trace_summary`）；`error_rate(0.2, 0.3)` 左端点 0.1 排除、右端点 0.3 含；告警 `for_sec=0.2` 在 `0.1→0.3` 触发、`cooldown=0.2` 在 `0.1→0.3` 再触发；`_sum` 0.1+0.2 → `0.3`（`histogram_stats` 原值 `0.30000000000000004`）；`_fmt` 的 `1e-05`。
- **确定性哈希**：`sha256` 前 8 字节大端 `% 10000`；参考桶 `trace-0=3202`、`trace-4=8092`、`a=2250`、`b=7946`、`t1=986`、`t2=3920`、`trace-9849=5000`、`trace-14=1234`；阈值 `round(rate*10000)` 与严格 `<`。
- **隔离性 / 纯函数**：`snapshot`、`histogram_stats`、`spans`、`trace_summary`、`query`、`emit`、`start_span`、`end_span`、`stats` 均返回副本，修改返回值不影响内部状态；不同 trace/指标/告警互不影响；失败调用不改变任何状态亦不绑定指标类型。
- **校验先于状态变更**：`inc(value=-1)` 不绑定 `fresh`、`observe` 失败不建直方图、`start_span` 失败不增 span、`emit` 失败不增日志、`evaluate` 失败不改告警状态。
- **确定性 / 安全**：参考解不导入时钟/随机/网络/数据库/文件模块；仅用 `hashlib.sha256` 与 `int.from_bytes(..., "big")`；无第三方依赖；测试以 autouse 夹具禁用 socket；参考解不含夹具字面量与凭证形态。

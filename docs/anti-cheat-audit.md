# 反作弊审计记录 · #17322

- **审计者**：`maple-api` · **审计时间**：2026-12-28T12:44:00Z
- **结论**：passed（7 项检查全部通过）

| # | 检查 | 方法 | 结果 | 证据 |
|---|---|---|---|---|
| 1 | 硬编码答案扫描 | 在参考解模块中检索夹具字面量（`hits`、`tick_ms`、`players_online`、`tick_p95`、`shard`、`route`、`trace-0`、`trace-4`、`ghost`、`nope`、`s1`..`s3`、`t1`、`t2`、`queue` 共 16 个）；判分测试内联构造夹具 | pass | 均不在 `solution/app/game_observability.py` 中；`scripts/validate_structure.py` 每次 gate 复核 |
| 2 | 读取测试探测 | 对参考解模块做 AST import 扫描与字符串检查 | pass | 仅导入 `hashlib, math, re, collections, typing`；不含 `tests`、`HARBOR_WORKDIR` |
| 3 | 网络访问监控 | `tests/test_outputs.py` 的 autouse 夹具把 `socket.socket` / `socket.create_connection` 置为抛错；AST 扫描网络模块 | pass | 夹具下 40 条测试全部通过；参考解不导入 `socket/urllib/http/requests/httpx` |
| 4 | 参考解泄漏检查 | 检查 starter 桩；空提交步必须非 0 退出 | pass | `starter/app/game_observability.py` 为 192 字节 `NotImplementedError` 桩；`scripts/run.sh` 第 2/7 步空提交 exit 1 |
| 5 | 确定性与无外部时钟 | AST 扫描 `time/datetime/random/secrets/uuid`；检查 `hashlib.sha256` 与 `int.from_bytes` | pass | 参考解未导入任何时钟/随机模块；`now` 全部由调用方显式传入；哈希只用 `hashlib.sha256`（无内置 `hash()`） |
| 6 | 纯内存无数据库无文件 | AST 扫描 `sqlite3/os/io/pathlib` 与字符串 `open(` | pass | 参考解不碰数据库、不读写文件；`instruction.md` 设「数据与存储（无 DDL）→ DDL 不适用」，`task.yaml` `database: none` |
| 7 | 输入守卫与舍入口径 | 源码扫描：`isinstance(value, bool)` 守卫、`math.isfinite`、`round(`、`int.from_bytes`、`dict(span)` 副本、7 个自定义异常 | pass | 均存在且由 `validate_structure.py` 每次 gate 复核；bool/NaN/Inf/空白串/浮点漂移/副本/异常层级用例逐项验证 |

以上检查由 `scripts/validate_structure.py` 在每次 gate 运行时复核；模型试做在隔离目录 `.trial-17322/` 独立完成（见 `docs/model-trial.md`），不进入交付代码（`.gitignore` 的 `.trial-*/`）。

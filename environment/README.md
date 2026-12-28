# 运行环境 · #17322 游戏后端可观测性建设：带标签指标与直方图分桶、Prometheus 文本、父子 Span 追踪、日志关联与告警冷却、SLO 错误预算

- **运行时**：Python 3.12.x（开发/判分实测 Python 3.12.16），仅使用 Python 标准库（`hashlib`、`math`、`re`、`collections`、`typing`）；**纯内存组件**，不使用数据库/`sqlite3`，不读写文件，无第三方运行时依赖。
- **网络**：无网络访问（no network access；判分测试用 autouse 夹具禁用 `socket.socket` / `socket.create_connection`）。不需要任何账号、密钥、外网或付费服务，无需 GPU 或容器权限。
- **操作系统**：Linux / macOS（任意有 Python 3.12 的系统）。时间戳统一为 Unix 秒（float）；时区无关；所有当前时刻由调用方以 `now` 传入，实现不得读取系统时钟（不得导入 `time`/`datetime`/`random`/`secrets`/`uuid`）。
- **哈希**：确定性，只用 `hashlib.sha256`（采样桶取摘要前 8 字节大端 `int.from_bytes(..., "big") % 10000`）；不得使用 Python 内置 `hash()`。
- **数据库 / DDL**：无（DDL 不适用）。全部状态保存在对象实例内。

## 开发/判分依赖（仅这些包）

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r environment/requirements-dev.txt
```

`environment/requirements-dev.txt` 列出 `pytest`、`ruff`、`mypy`、`PyYAML`（均为 MIT/BSD 系许可），仅在开发/判分阶段使用，不随被测模块导入。

## 自检

```sh
python3 environment/check_env.py
```

检查 Python 版本 ≥ 3.12、关键文件是否齐全、判分工具是否就绪。

## 一键复现 gates

```sh
sh scripts/run.sh
```

依次执行：版本 → 结构校验 → 空提交必失败 → 参考解注入 → 变异测试 → 参考解 pytest -v → ruff → mypy。
退出码 0 且最后一行输出 `ALL GATES PASSED` 表示环境可稳定复现；`docs/test-results.txt` 保存原样输出（绝对路径已脱敏）。

## 里程碑遥测回放

```sh
python3 scripts/run_milestones.py
```

按拓扑序回放 6 个里程碑检查命令并写 `docs/run-telemetry.jsonl`（每行 8 个遥测字段 + `check` / `exit_code` / `duration_ms` / `mode`）。

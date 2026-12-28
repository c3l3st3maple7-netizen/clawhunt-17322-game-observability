# 模型试做记录 · #17322

- **目的**：交付前验证 `instruction.md` 足以让模型从零实现任务并通过判分（AC5）。
- **试做模型**：`claude`（任务作者同系列模型；在隔离目录 `.trial-17322/` 中仅依据 `instruction.md` 与 `starter/` 桩重新实现，不参考 `solution/` 代码）。
- **试做时间**：2026-12-28T12:42:00Z（UTC）。
- **环境**：Python 3.12.16 · 仅标准库 · 无网络（pytest 夹具禁用 socket）· 无数据库。
- **输入**：`instruction.md`（27,180 字符 / 37,587 字节）+ `starter/app/*`（192 字节）；估算 `tokens_in = ceil(chars/4) = 6843`。
- **产出**：`.trial-17322/app/game_observability.py`（500 行，19,135 字符）；估算 `tokens_out = ceil(chars/4) = 4784`。
- **判分（全量）**：`HARBOR_WORKDIR=.trial-17322 python3 -m pytest tests/test_outputs.py` → **40 passed in 0.11s**（exit 0）。
- **结论**：`instruction.md` 中的 3 个常量、7 个自定义异常（直接继承 `Exception`、逐字 `args`）、5 个类与 1 个函数的签名/默认值/公开属性、通用校验规则（bool/NaN/Inf/空白串/名称正则/严格升序桶）、`sha256` 前 8 字节大端采样与 `round(rate*10000)`、`_fmt` 与 Prometheus 文本/转义、FIFO 淘汰与首次结束语义、`trace_summary` 五键、`error_rate` 左开右闭与 `round(...,9)` 口径、告警状态机表、`slo_error_budget` 校验顺序与公式、40+ 确定性示例足以复现全部判分行为；无需查看参考解。
- **对抗性 QA 暴露的题面缺口（已在试做前修复）**：初版题面仅 3,951 字节的 5 条概述，未定义哈希端序、校验规则、返回键集合、Prometheus 文本格式、状态机与边界公式与示例 —— 见 `docs/PROVENANCE.md` 第 1 项。
- **局部修改记录**：试做实现与参考解相互独立（不同内部命名与结构：列表队列、`bins`/`edges` 直方图、通过验证后调用 `render_series` 等），首轮即全量 40 条通过，无需按题面示例返工；过程中未读取 `solution/`。
- **局限**：不是第三方盲测模型；tokens 为字符数估算（未接真实分词器）。

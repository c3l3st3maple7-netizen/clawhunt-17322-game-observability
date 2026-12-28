# 任务：游戏后端可观测性建设：带标签指标与直方图分桶、Prometheus 文本、父子 Span 追踪、日志关联与告警冷却、SLO 错误预算

> 本文件是 Harbor 任务的**完整契约**。被评测模型只能依据本文件与 `starter/` 桩实现 `app/game_observability.py`。
> 所有函数名、参数名、默认值、异常名、字段名、公式、舍入方式、校验顺序、边界等号、输出文本格式均以下文逐字规定为准；未明确允许的宽松行为一律视为缺陷。

## 1. 背景

一款游戏的监控只有一张总 QPS 图：出了问题说不清是哪个分片、哪条链路慢；日志和 trace 对不上；告警不是抖动刷屏就是该响不响；SLO 还剩多少错误预算全靠手算。团队要把指标、追踪、日志、告警、SLO 做成可复现、可判分的环境。

本单属于「超长程工程任务环境（Ultra Long Horizon）」：可观测性建设；业务域为游戏后端；难度为专家。难度来自各组件之间共享的输入校验、状态机与边界口径（同一套 `bool`/`NaN`/`Inf`/空白串/浮点漂移规则贯穿 5 个组件），而不是靠拉长。

## 2. 环境约定

- **运行时**：Python 3.12。只允许 Python 标准库（实际只需要 `hashlib`、`math`、`re`、`collections`、`typing`）。**纯内存**组件，无数据库、无 SQLite、无文件读写、无网络访问、无第三方 SDK。
- **交付目录**：提交根目录由环境变量 `HARBOR_WORKDIR` 指定（缺省时为任务包的 `solution/` 目录）。提交根目录下必须有：
  - `app/__init__.py`
  - `app/game_observability.py`（唯一需要实现的模块；下称「模块」）
- **导入方式**：判分测试执行 `sys.path.insert(0, HARBOR_WORKDIR)` 后 `import app.game_observability`。模块顶层不得有副作用（不得读写文件、不得访问网络、不得读取环境变量）。
- **时间戳**：统一为 Unix 秒（`float`），时区无关。所有「当前时刻」由调用方以 `now` 显式传入；模块**不得**导入 `time`、`datetime`、`random`、`secrets`、`uuid` 等时钟/随机模块，也不得使用内置 `hash()`（哈希一律用 `hashlib.sha256`）。实现必须是确定性的：同一输入序列永远得到同一输出。
- **金额**：本任务不涉及金额。
- **运行期配置**：只读环境变量；代码内不得出现任何真实凭证、真实个人数据或生产数据。

## 3. 数据与存储（无 DDL）

本任务**不使用数据库**，DDL 不适用。全部状态保存在各自对象实例的内存字段中；不同实例之间互不影响。模块不得打开文件或持久化任何内容。

## 4. 公共 API 总览

模块顶层必须导出以下公共名字（大小写敏感）：

### 4.1 常量（3 个）

| 常量 | 精确值 | 类型 |
|---|---|---|
| `DEFAULT_BUCKETS` | `(5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)` | `tuple[float, ...]`（8 个元素，升序） |
| `LOG_LEVELS` | `("DEBUG", "INFO", "WARN", "ERROR")` | `tuple[str, ...]`（顺序固定） |
| `SPAN_STATUSES` | `("OK", "ERROR")` | `tuple[str, ...]` |

### 4.2 异常（7 个）

| 异常 | 何时抛出 | `args` 约定 |
|---|---|---|
| `DuplicateSpan` | 同一 `(trace_id, span_id)` 的存活 span 重复 `start_span` | `(span_id,)` |
| `UnknownParent` | `start_span` 的 `parent_id` 不存在、跨 trace、或父 span 已结束 | `(parent_id,)` |
| `UnknownSpan` | `end_span` 的 `(trace_id, span_id)` 不存在（含已被淘汰） | `(span_id,)` |
| `UnknownTrace` | `trace_summary` 的 trace 没有任何存活 span | `(trace_id,)` |
| `InvalidLevel` | `LogCorrelator.emit` / `query` 的 `level` 不在 `LOG_LEVELS` | `(level,)` |
| `UnknownAlert` | `AlertEvaluator.evaluate` / `state` 的告警名未注册 | `(name,)` |
| `InvalidCounts` | `slo_error_budget` 的 `failed_requests > total_requests` | `("failed_requests exceeds total_requests",)` |

**异常层级**：上述 7 个异常全部**直接继承 `Exception`**（`__bases__ == (Exception,)`），不得继承 `ValueError` 或其他内置异常。
输入校验失败（类型/范围/格式错误）一律抛 `ValueError`（不是上述自定义异常）。

### 4.3 类与函数（5 类 + 1 函数）

```python
DEFAULT_BUCKETS: tuple[float, ...] = (5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)
LOG_LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")
SPAN_STATUSES = ("OK", "ERROR")

class MetricRegistry:
    def __init__(self) -> None: ...
    def inc(self, name: str, labels: dict[str, str] | None = None, value: float = 1) -> float: ...
    def set_gauge(self, name: str, value: float, labels: dict[str, str] | None = None) -> None: ...
    def observe(self, name: str, value_ms: float, labels: dict[str, str] | None = None,
                buckets: tuple[float, ...] = DEFAULT_BUCKETS) -> None: ...
    def histogram_stats(self, name: str, labels: dict[str, str] | None = None) -> dict[str, Any]: ...
    def snapshot(self) -> dict[str, Any]: ...
    def prometheus_text(self) -> str: ...

class Tracer:
    def __init__(self, max_spans: int = 1000, sample_rate: float = 1.0) -> None: ...
    def should_sample(self, trace_id: str) -> bool: ...
    def start_span(self, trace_id: str, span_id: str, parent_id: str | None, name: str,
                   now: float) -> dict[str, Any]: ...
    def end_span(self, trace_id: str, span_id: str, now: float, status: str = "OK") -> dict[str, Any]: ...
    def spans(self, trace_id: str) -> list[dict[str, Any]]: ...
    def trace_summary(self, trace_id: str) -> dict[str, Any]: ...

class LogCorrelator:
    def __init__(self) -> None: ...
    def emit(self, level: str, message: str, trace_id: str | None = None,
             span_id: str | None = None, now: float = 0.0) -> dict[str, Any]: ...
    def query(self, level: str | None = None, trace_id: str | None = None,
              since: float | None = None, until: float | None = None) -> list[dict[str, Any]]: ...
    def error_rate(self, window_sec: float, now: float) -> float: ...
    def stats(self) -> dict[str, int]: ...

class AlertEvaluator:
    def __init__(self, rules: dict[str, dict[str, Any]]) -> None: ...
    def evaluate(self, name: str, value: float, now: float) -> str: ...
    def state(self, name: str) -> str: ...

def slo_error_budget(total_requests: int, failed_requests: int, target_bp: int) -> dict[str, Any]: ...
```

参数默认值必须与上面逐字一致（例如 `inc` 的 `value` 默认是整数 `1`；`observe` 的 `buckets` 默认就是 `DEFAULT_BUCKETS`；`emit` 的 `now` 默认 `0.0`；`end_span` 的 `status` 默认 `"OK"`；`max_spans` 默认 `1000`；`sample_rate` 默认 `1.0`）。

### 4.4 公开属性

- 所有类都可以自由选择内部字段名；但以下属性必须存在且可读：
  - `Tracer.max_spans`：`int`，构造时校验后的值。
  - `Tracer.sample_rate`：`float`，构造时校验后的值。
  - `AlertEvaluator.rules`：`dict[str, dict[str, Any]]`，规范化后的规则副本，每个值为
    `{"threshold": float, "comparator": str, "for_sec": float, "cooldown_sec": float}`。

## 5. 通用输入校验规则（贯穿全模块）

所有校验失败一律抛 `ValueError`，且**校验先于任何状态变更**：一次失败的调用不得改变注册表、span 集合、日志列表或告警状态。

### 5.1 文本

- **必填文本**（`trace_id`、`span_id`、`name`、告警名、`message`）：必须是 `str`，且 `value.strip()` 非空。空串 `""`、纯空白（`"  "`、`"\t"`、`"\n"`）、`None`、数字等一律 `ValueError`。**不自动 strip**：合法文本原样保存。
- **可选文本**（`parent_id`、`trace_id`/`span_id` 的日志关联参数）：`None` 合法；否则按必填文本校验（空串 `""` 与空白串同样 `ValueError`）。

### 5.2 数字与整数

- **有限数字**（`value`、`value_ms`、`now`、`threshold`、`for_sec`、`cooldown_sec`、`window_sec`、`since`、`until`、`sample_rate`、`buckets` 元素）：
  - 只接受 `int` 或 `float`（子类亦可），**拒绝 `bool`**（`True`/`False` 不是数字）；
  - 拒绝 `str`、`None`、复数、`Decimal` 等；
  - 拒绝 `NaN`、`+Inf`、`-Inf`（`math.isfinite` 必须为真）。
  - 校验通过后统一转成 `float` 使用。
- **整数**（`max_spans`、`total_requests`、`failed_requests`、`target_bp`）：
  - 只接受 `int`（**拒绝 `bool`，拒绝 `float`**——`3.0`、`2.5` 都是 `ValueError`）。

### 5.3 指标名与标签（仅 `MetricRegistry`）

- **指标名**：必须是 `str` 且匹配正则 `^[a-zA-Z_:][a-zA-Z0-9_:]*$`（以字母、下划线或冒号开头，其后只允许字母、数字、下划线、冒号）。空串、空白串、`"1abc"`、`"a b"`、`"a-b"` 等一律 `ValueError`。
- **标签**：
  - `labels` 为 `None` 时等价于空标签 `()`；
  - 否则必须是 `dict`（列表、元组等一律 `ValueError`）；
  - 每个键必须是 `str` 且匹配正则 `^[a-zA-Z_][a-zA-Z0-9_]*$`（不允许冒号、连字符、空串、非字符串键）；
  - 每个值必须是 `str`（**空字符串 `""` 合法**；`int`/`None`/`bool` 等一律 `ValueError`）；
  - 规范化：把 `(key, value)` 对按 `key` 的 Unicode 码点升序排序，得到元组 `((k1, v1), (k2, v2), ...)`。`{"b": "2", "a": "1"}` 与 `{"a": "1", "b": "2"}` 是同一个序列。
- **桶序列**（`observe` 的 `buckets`）：
  - 必须是非空的 `list` 或 `tuple`（其他类型、空序列一律 `ValueError`）；
  - 每个元素按有限数字校验，且必须 `> 0`；
  - 必须**严格升序**（相邻相等如 `(5, 5, 10)` 也 `ValueError`）；
  - 校验后转为 `tuple[float, ...]`。

### 5.4 浮点漂移口径

凡是「时间差与阈值比较」的地方，都必须先把差值**四舍五入到 9 位小数**（`round(diff, 9)`）再比较，以消除 IEEE-754 表示误差（例如 `0.3 - 0.1 == 0.19999999999999998`）：

- `Tracer.end_span` 与 `trace_summary` 的 `duration_ms`：`round((end - start) * 1000.0, 3)`。
- `LogCorrelator.error_rate`：窗口左端点 `cutoff = round(now - window_sec, 9)`，包含条件 `cutoff < ts <= now`。
- `AlertEvaluator.evaluate`：`round(now - pending_since, 9) >= for_sec` 与 `round(now - last_fired, 9) < cooldown_sec`。
- `MetricRegistry.prometheus_text` 的数值文本：`_fmt` 对非整数值使用 `repr(round(v, 9))`。

## 6. MetricRegistry —— 带标签指标注册表

内部概念：一个指标名 `name` 只能绑定一种指标类型（counter / gauge / histogram）。**首次成功写入**（`inc` / `set_gauge` / `observe`）绑定类型；之后用同名调用其它类型的方法必须抛 `ValueError`（例如先 `inc("x")` 再 `set_gauge("x", 1)`，或先 `set_gauge("x", 0)` 再 `inc("x")`）。
注意：只做查询（`histogram_stats` / `snapshot` / `prometheus_text`）不绑定类型；校验失败的调用也不绑定类型。

### 6.1 `inc(name, labels=None, value=1) -> float`

- 校验顺序：(1) 指标名；(2) 标签；(3) `value` 有限数字且 `value >= 0`（`0` 合法，负数 `ValueError`）；(4) 类型冲突检查；(5) 累加。
- 以 `(name, 规范化标签元组)` 为键累加：新值 = 旧值（不存在时 `0.0`）+ `float(value)`。
- 返回累加后的新值（`float`）。
- 例：`inc("hits", {"route": "match"}, 2)` → `2.0`；再 `inc("hits", {"route": "match"}, 1)` → `3.0`；`inc("hits", {"route": "match"}, 0)` → `3.0`。
- 标签键顺序不同但集合相同 → 同一序列，累加到同一条目。

### 6.2 `set_gauge(name, value, labels=None) -> None`

- 校验顺序：(1) 指标名；(2) 标签；(3) `value` 有限数字（**可为负数、可为 0**；`bool`/`NaN`/`Inf` → `ValueError`）；(4) 类型冲突检查；(5) 存储为 `float(value)`（同键直接覆盖）。

### 6.3 `observe(name, value_ms, labels=None, buckets=DEFAULT_BUCKETS) -> None`

- 校验顺序：(1) 指标名；(2) 标签；(3) `value_ms` 有限数字且 `>= 0`（`0` 合法）；(4) 桶序列校验；(5) 已存在同名同标签的直方图时，若其桶布局（`tuple[float, ...]`）与本次传入的布局不同 → `ValueError`（**不得静默重置已有数据**）；(6) 类型冲突检查；(7) 写入。
- 分桶规则：**第一个满足 `value_ms <= bucket` 的桶**（上界**含等号**）计数 +1；若没有任何桶满足（`value_ms` 大于最大桶），落入 `+Inf` 桶。
- 同时累加 `sum`（浮点加法原值）与 `count`。
- 桶计数存非累计值；`histogram_stats` / `prometheus_text` 输出累计值。
- 例：默认桶下 `observe("tick_ms", 25.0)` 落 `25` 桶；`25.01` 落 `50` 桶；`2000.0` 落 `+Inf` 桶（默认最大桶为 `1000`）。
- 例：`buckets=(2.5, 7.5)` 时 `value_ms=2.5` 落 `le=2.5` 桶，`7.5` 落 `le=7.5` 桶，`7.51` 落 `+Inf` 桶。

### 6.4 `histogram_stats(name, labels=None) -> dict`

- 校验指标名与标签（格式错误 → `ValueError`）。
- 该 `(name, 标签)` 尚无直方图 → 返回 `{"count": 0, "sum": 0.0, "buckets": []}`（即使该名字已被注册为 counter/gauge，也按「无直方图」返回空统计）。
- 已存在 → 返回新字典，恰好三个键：
  - `"count"`: `int`，观测次数；
  - `"sum"`: `float`，原始浮点累加值（**不做舍入**；例如观测 `0.1` 与 `0.2` 后为 `0.30000000000000004`）；
  - `"buckets"`: `list[dict]`，按桶升序的**累计**计数，每项 `{"le": float, "count": int}`，最后追加 `{"le": "+Inf", "count": 总次数}`（有限桶的 `le` 是 `float`，`+Inf` 桶的 `le` 是字符串 `"+Inf"`）。
- 例：观测 `25.0`、`25.01`、`2000.0` 后：
  `{"count": 3, "sum": 2050.01, "buckets": [{"le": 5.0, "count": 0}, {"le": 10.0, "count": 0}, {"le": 25.0, "count": 1}, {"le": 50.0, "count": 2}, {"le": 100.0, "count": 2}, {"le": 250.0, "count": 2}, {"le": 500.0, "count": 2}, {"le": 1000.0, "count": 2}, {"le": "+Inf", "count": 3}]}`。

### 6.5 `snapshot() -> dict`

- 返回 `{"counters": [...], "gauges": [...], "histograms": [...]}`，三段各自是列表。
- **排序**：每段按 `(name, 规范化标签元组)` 升序（先按 `name` 的 Unicode 码点升序；同名再按标签对元组的字典序；空标签 `()` 排在最前）。
- `counters` 每项恰好 `{"name": str, "labels": dict, "value": float}`；`gauges` 每项结构相同。
- `histograms` 每项恰好 `{"name": str, "labels": dict, "count": int, "sum": float, "buckets": list}`（`buckets` 与 `histogram_stats` 完全一致）。
- 返回的全部 `dict` / `list` 都是新对象：修改返回值不得影响注册表内部状态。

### 6.6 `prometheus_text() -> str`

按以下固定顺序输出确定性的多行文本（**无** `# HELP` / `# TYPE` 注释行）：

1. **全部 counter**（按 6.5 的排序）：`name{labels} value`；无标签时为 `name value`。
2. **全部 gauge**（同序）：同类格式。
3. **全部 histogram**（同序），每个直方图依次输出：
   - 每个有限桶（升序）：`name_bucket{labels,le=<le>} <累计计数>`；
   - `+Inf` 桶：`name_bucket{labels,le=+Inf} <总次数>`；
   - 和：`name_sum{labels} <sum>`；
   - 计数：`name_count{labels} <count>`。

格式细节（逐字）：

- 标签块：`{k1="v1",k2="v2"}` —— 花括号内无空格，标签按 key 升序，逗号分隔，值用双引号包裹。**无标签且无 `le` 时不输出花括号**。
- `le=` 永远排在标签块的**最后**：如 `tick_ms_bucket{shard="s1",le=25} 1`；无标签时是 `tick_ms_bucket{le=25} 1`。
- 标签值转义（按此顺序处理每个字符）：反斜杠 `\` → `\\`；双引号 `"` → `\"`；换行符 `\n` → 两个字符 `\n`（反斜杠 + n）。例：标签值 `a"b\c` 加换行输出为 `q="a\"b\\c\nd"`。
- 数值文本 `_fmt(v)` 的确定规则：
  - 若 `float(v)` 是整数值（`is_integer()` 为真）→ 输出 `str(int(v))`（如 `3.0` → `3`、`25.0` → `25`、`-0.0` → `0`、`-5.0` → `-5`）；
  - 否则 → 输出 `repr(round(float(v), 9))`（Python 最短往返十进制，如 `2.5` → `2.5`、`2050.01` → `2050.01`、`0.30000000000000004` 经 round → `0.3`、`1e-05` → `1e-05`）。
  - `_fmt` 用于 counter/gauge 的值、`le` 的有限桶、`_sum`；`_count` 与桶计数是整数文本。
- 行之间用 `\n` 连接；**非空输出以 `\n` 结尾**（末尾有换行），空注册表返回空字符串 `""`。
- 同一状态多次调用必须返回完全相同的字符串。

完整示例（与上例同一注册表）：

```text
hits{route="match"} 3
players_online 42
tick_ms_bucket{shard="s1",le=5} 0
tick_ms_bucket{shard="s1",le=10} 0
tick_ms_bucket{shard="s1",le=25} 1
tick_ms_bucket{shard="s1",le=50} 2
tick_ms_bucket{shard="s1",le=100} 2
tick_ms_bucket{shard="s1",le=250} 2
tick_ms_bucket{shard="s1",le=500} 2
tick_ms_bucket{shard="s1",le=1000} 2
tick_ms_bucket{shard="s1",le=+Inf} 3
tick_ms_sum{shard="s1"} 2050.01
tick_ms_count{shard="s1"} 3
```

（最后一行后还有一个 `\n`。）

## 7. Tracer —— 父子 Span 追踪

### 7.1 `__init__(max_spans=1000, sample_rate=1.0)`

- `max_spans` 必须是整数（`int`，非 `bool`）且 `>= 1`，否则 `ValueError`。
- `sample_rate` 必须是有限数字（非 `bool`）且满足 `0 < sample_rate <= 1`（`0`、负数、`1.0001`、`NaN`、`Inf` 都 `ValueError`；`1.0` 合法）。
- 保存公开属性 `max_spans: int`、`sample_rate: float`。初始无 span。

### 7.2 `should_sample(trace_id) -> bool`

- 先校验 `trace_id` 为必填文本（非空 `str`）。
- 确定性采样公式（**大端**、`sha256` 摘要的**前 8 字节**）：
  ```python
  digest = hashlib.sha256(trace_id.encode("utf-8")).digest()
  bucket = int.from_bytes(digest[:8], "big") % 10000
  return bucket < round(self.sample_rate * 10000)
  ```
- `round` 是 Python 内置 `round`（银行家舍入：`round(0.5) == 0`、`round(1.5) == 2`）；`sample_rate * 10000` 以浮点计算。
- 参考桶值（`trace_id` → `bucket`）：`"trace-0"` → `3202`，`"trace-4"` → `8092`，`"a"` → `2250`，`"b"` → `7946`，`"t1"` → `986`，`"t2"` → `3920`。因此 `sample_rate=0.5`（阈值 `5000`）时 `"trace-0"`、`"a"`、`"t1"`、`"t2"` 为 `True`，`"b"`、`"trace-4"` 为 `False`。
- `sample_rate=1.0` 时阈值 `10000` → 永远 `True`；极小的 `sample_rate`（如 `0.00001`）使 `round(0.1) == 0` → 永远 `False`（不抛错，公式如此）。

### 7.3 `start_span(trace_id, span_id, parent_id, name, now) -> dict`

校验与判定顺序（严格按此顺序，失败即抛出且不改状态）：

1. `trace_id`、`span_id`、`name` 必填文本；`parent_id` 可选文本（`None` 或必填文本）；`now` 有限数字。任一失败 → `ValueError`。
2. 若 `(trace_id, span_id)` 已是存活 span → `DuplicateSpan(span_id)`（`args == (span_id,)`）。
3. 若 `parent_id is not None`：父 span 按 `(trace_id, parent_id)` 查找（**父必须属于同一 trace**）；父不存在或父已结束 → `UnknownParent(parent_id)`（`args == (parent_id,)`）。
4. 容量控制：若当前存活 span 数 `>= max_spans`，**淘汰最早插入的存活 span**（按 `start_span` 调用通过的先后顺序 FIFO，与 `started_at` 数值无关），被淘汰的 span 从所有结构移除（之后对它的 `end_span` 或作为父引用都按「不存在」处理）。
5. 新建并保存 span，返回其**副本**。

span 字典恰好包含 8 个键：

```python
{"trace_id": str, "span_id": str, "parent_id": str | None, "name": str,
 "started_at": float, "ended_at": None, "duration_ms": None, "status": None}
```

注意：第 4 步淘汰发生在第 2、3 步检查**之后**、插入**之前**；因此恰好满容量时，新的 `start_span` 先检查重复/父，再淘汰最旧的一条，最后插入，插入后存活数仍为 `max_spans`。已被淘汰的 `(trace_id, span_id)` 可以再次用同一 id 新建 span。

### 7.4 `end_span(trace_id, span_id, now, status="OK") -> dict`

校验与判定顺序：

1. `trace_id`、`span_id` 必填文本；`now` 有限数字 → 失败 `ValueError`。
2. 查找 `(trace_id, span_id)` 存活 span，不存在 → `UnknownSpan(span_id)`。
3. `status` 必须是 `str` 且在 `SPAN_STATUSES` 内（`"OK"` 或 `"ERROR"`，大小写敏感），否则 `ValueError`。
4. 若 `now < started_at` → `ValueError`（相等合法，持续时间 `0.0`）。
5. **首次结束写入**：若 `ended_at is None`，写入 `ended_at = float(now)`、`duration_ms = round((now - started_at) * 1000.0, 3)`、`status = status`；若已经结束过（`ended_at` 非 `None`），**不改任何字段**（首次结束为准），但第 1、2、3、4 步的校验仍然执行。
6. 返回 span 副本。

例：`started_at=102.0`，`end_span(..., now=102.5, status="ERROR")` → `duration_ms == 500.0`，`status == "ERROR"`；再次 `end_span(..., now=103.0)` → 仍为 `ended_at == 102.5`、`duration_ms == 500.0`、`status == "ERROR"`。
浮点漂移例：`started_at=0.1`、`now=0.3` → `(0.3 - 0.1) * 1000.0` 经 `round(..., 3)` → `200.0`。

### 7.5 `spans(trace_id) -> list[dict]`

- 校验 `trace_id` 必填文本。
- 返回该 trace 的全部存活 span 的**副本**，按 `(started_at, span_id)` 升序（先 `started_at` 数值升序；相同 `started_at` 时按 `span_id` 的 Unicode 码点升序）。
- 未知 trace 返回 `[]`（不抛错）。

### 7.6 `trace_summary(trace_id) -> dict`

- 校验 `trace_id` 必填文本；该 trace 没有任何存活 span → `UnknownTrace(trace_id)`。
- 返回新字典，恰好 5 个键：

| 键 | 含义 |
|---|---|
| `"trace_id"` | 原样返回 |
| `"span_count"` | 该 trace 的存活 span 总数（含未结束的） |
| `"error_count"` | 存活 span 中 `status == "ERROR"` 的个数 |
| `"duration_ms"` | 若没有任何已结束 span → `None`；否则取**已结束 span** 中最小的 `started_at` 与最大的 `ended_at`，`round((最大 ended_at - 最小 started_at) * 1000.0, 3)` |
| `"root_span"` | 存活 span 中 `parent_id is None` 者按 `(started_at, span_id)` 取最小的那个的 `span_id`；没有根 span（例如根已被淘汰）→ `None` |

例：`t1` 有 `root@100.0`（ended 104.0）、`s2@101.0`（ended 103.0）、`s3@102.0`（ended 102.5，ERROR）→
`{"trace_id": "t1", "span_count": 3, "error_count": 1, "duration_ms": 4000.0, "root_span": "root"}`。
例：两个根 `b@5.0` 与 `a@5.0` 同时存在 → `root_span == "a"`；都未结束时 `duration_ms is None`。

## 8. LogCorrelator —— 日志关联与错误率窗口

### 8.1 `emit(level, message, trace_id=None, span_id=None, now=0.0) -> dict`

校验顺序：

1. `level` 必须是 `str` 且在 `LOG_LEVELS` 内（`"DEBUG"`、`"INFO"`、`"WARN"`、`"ERROR"`；大小写敏感，`"TRACE"`、`"info"`、非字符串都抛 `InvalidLevel(level)`）。
2. `message` 必须是 `str` 且 `message.strip()` 非空，否则 `ValueError`（**保存原样**，不 strip）。
3. `trace_id`、`span_id` 为可选文本（`None` 或非空 `str`；`""`、空白串、数字 → `ValueError`）。
4. `now` 为有限数字（默认 `0.0`）。

保存并返回记录副本，记录恰好 5 个键：

```python
{"level": str, "message": str, "trace_id": str | None, "span_id": str | None, "ts": float}
```

注意时间戳键名是 `"ts"`（不是 `"now"`）。

### 8.2 `query(level=None, trace_id=None, since=None, until=None) -> list[dict]`

- 校验：`level` 为 `None` 或必须在 `LOG_LEVELS` 内，否则 `InvalidLevel(level)`；`trace_id` 为 `None` 或必填文本；`since`、`until` 为 `None` 或有限数字（失败 `ValueError`）。
- 过滤条件（全部给出时取交集）：`level` 精确相等；`trace_id` 精确相等；`since <= ts <= until`（**两端都含等号**；`since`/`until` 为 `None` 表示该侧不限）。
- 若 `since > until` → 返回 `[]`（不抛错）。
- 按 `emit` 的先后顺序返回副本列表（不按 `ts` 重排）。

### 8.3 `error_rate(window_sec, now) -> float`

- 校验：`window_sec` 有限数字且 `> 0`（`0`、负数、`NaN`、`Inf`、`bool` → `ValueError`）；`now` 有限数字。
- 窗口为**左开右闭** `(now - window_sec, now]`：令 `cutoff = round(now - window_sec, 9)`，命中条件 `cutoff < ts <= now`（`ts == cutoff` 的记录**不属于**窗口；`ts == now` 属于）。
- 窗口内没有记录 → `0.0`。
- 否则 `round(ERROR 条数 / 窗口内总条数, 4)`（所有 level 的记录都计入分母，只有 `level == "ERROR"` 计入分子）。

例（日志 `INFO@100.0/t1`、`ERROR@110.0/t1`、`WARN@120.0/t2`、`ERROR@130.0/t2`）：
- `error_rate(30.0, 130.0)` → 窗口 `(100, 130]` 命中 110、120、130 → `round(2/3, 4) == 0.6667`；
- `error_rate(10.0, 130.0)` → `(120, 130]` 只有 130 → `1.0`；
- `error_rate(10.0, 100.0)` → `(90, 100]` 只有 100（INFO）→ `0.0`；
- `error_rate(30.0, 140.0)` → `(110, 140]` 命中 120、130 → `0.5`。

浮点漂移例：`ERROR@0.1`、`INFO@0.3`，`error_rate(0.2, 0.3)`：`cutoff = round(0.3 - 0.2, 9) = 0.1`，命中条件 `0.1 < ts <= 0.3` 只含 `0.3` → `0.0`（若不做 `round`，`cutoff = 0.09999999999999998` 会错误地把 `0.1` 计入，得 `0.5`）。

### 8.4 `stats() -> dict[str, int]`

- 返回恰好 4 个键，按 `LOG_LEVELS` 顺序：`{"DEBUG": n0, "INFO": n1, "WARN": n2, "ERROR": n3}`；没有记录时为全 0；不改变状态。

## 9. AlertEvaluator —— 告警状态机与冷却

### 9.1 `__init__(rules: dict[str, dict[str, Any]])`

- `rules` 必须是 `dict`（否则 `ValueError`）。
- 对每个 `(name, rule)`（按字典迭代顺序校验）：
  - `name` 必填文本（非空 `str`，不自动 strip）；
  - `rule` 必须是 `dict`（否则 `ValueError`）；
  - `rule["comparator"]` 必须是字符串 `">"` 或 `">="`（缺失或其它值 → `ValueError`）；
  - `rule["threshold"]` 必须存在且为有限数字（缺失 → `ValueError`）；
  - `rule.get("for_sec", 0)` 与 `rule.get("cooldown_sec", 0)` 为有限数字且 `>= 0`（缺省为 `0.0`；负数、`NaN`、`Inf`、`bool` → `ValueError`）；
  - 其余键忽略。
- 公开属性 `rules` 保存规范化结果：`{name: {"threshold": float, "comparator": str, "for_sec": float, "cooldown_sec": float}}`。
- 每个告警初始状态：`state="OK"`、`pending_since=None`、`last_fired=None`。

### 9.2 `evaluate(name, value, now) -> str`

- 校验顺序：`name` 不在 `rules`（含非 `str`）→ `UnknownAlert(name)`；`value`、`now` 不是有限数字 → `ValueError`。
- 条件：`comparator == ">"` 时 `value > threshold`；`comparator == ">="` 时 `value >= threshold`（阈值比较用校验后的 `float`）。
- 状态机（返回值只有 `"OK"`、`"PENDING"`、`"FIRING"`、`"SUPPRESSED"` 四种；`"SUPPRESSED"` 只是返回值，内部 `state` 仍为 `"FIRING"`）：

1. **条件不满足** → 置 `state="OK"`、`pending_since=None`（`last_fired` 保留不变），返回 `"OK"`。
2. **条件满足且内部 `state == "FIRING"`**：
   - 若 `last_fired is not None` 且 `round(now - last_fired, 9) < cooldown_sec` → 返回 `"SUPPRESSED"`（不改任何字段）；
   - 否则 `last_fired = now`，返回 `"FIRING"`（内部 `state` 仍为 `"FIRING"`）。
3. **条件满足且内部 `state` 为 `"OK"` 或 `"PENDING"`**：
   - 若 `pending_since is None` → `pending_since = now`；
   - 若 `round(now - pending_since, 9) >= for_sec`（**含等号**）→ 置 `state="FIRING"`、`last_fired = now`，返回 `"FIRING"`；
   - 否则置 `state="PENDING"`，返回 `"PENDING"`。

- `for_sec == 0`：首次满足即在同一次调用内 `pending_since = now`、`round(0, 9) >= 0` → 直接返回 `"FIRING"`。
- `cooldown_sec == 0`：进入 FIRING 之后，只要条件满足且 `now - last_fired >= 0` 每次都返回 `"FIRING"`（每次都刷新 `last_fired = now`）；若 `now < last_fired`（时钟倒退）则 `round(now - last_fired, 9) < 0` → `"SUPPRESSED"`。
- 重置语义：条件不满足回 `OK` 并清 `pending_since` 后，再次满足要从头累计 `for_sec`（此时不看 `last_fired` 的冷却——冷却只在内部 `state == "FIRING"` 分支生效）。
- 时钟倒退不做特殊处理，按上述公式比较（`now < pending_since` 时差值为负，继续 `PENDING`；`now < last_fired` 时差值 `< cooldown_sec`，返回 `SUPPRESSED`）。

**完整示例**（规则 `tick_p95: threshold=50.0, comparator=">=", for_sec=30.0, cooldown_sec=60.0`；`queue: threshold=100.0, comparator=">", for_sec=0.0, cooldown_sec=0.0`）：

| 调用 | 返回 | 说明 |
|---|---|---|
| `evaluate("tick_p95", 50.0, 0.0)` | `PENDING` | `50 >= 50` 成立，`pending_since=0.0`，`0-0 >= 30` 假 |
| `evaluate("tick_p95", 60.0, 29.99)` | `PENDING` | `29.99 - 0 < 30` |
| `evaluate("tick_p95", 60.0, 30.0)` | `FIRING` | `30.0 - 0 >= 30`（等号触发），`last_fired=30.0` |
| `evaluate("tick_p95", 60.0, 31.0)` | `SUPPRESSED` | `1.0 < 60` |
| `evaluate("tick_p95", 60.0, 89.99)` | `SUPPRESSED` | `59.99 < 60` |
| `evaluate("tick_p95", 60.0, 90.0)` | `FIRING` | `60.0 >= 60`，`last_fired=90.0` |
| `evaluate("tick_p95", 10.0, 95.0)` | `OK` | 条件不满足；`state("tick_p95") == "OK"` |
| `evaluate("tick_p95", 60.0, 100.0)` | `PENDING` | 重置后重新计时（`last_fired` 不参与该分支） |
| `evaluate("queue", 100.0, 100.0)` | `OK` | `>` 严格大于不成立 |
| `evaluate("queue", 100.01, 101.0)` | `FIRING` | `for_sec=0` 立即触发 |

浮点漂移例：`for_sec=0.2, cooldown_sec=0.2`：`evaluate(name, 5, 0.1)` → `PENDING`；`evaluate(name, 5, 0.3)` → `FIRING`（`round(0.3-0.1, 9) = 0.2 >= 0.2`）；`evaluate(name, 5, 0.4)` → `SUPPRESSED`；`evaluate(name, 5, 0.5)` → `FIRING`；`evaluate(name, 5, 0.6)` → `SUPPRESSED`。

### 9.3 `state(name) -> str`

- `name` 未注册（含非 `str`）→ `UnknownAlert(name)`。
- 返回当前内部状态：`"OK"`、`"PENDING"` 或 `"FIRING"`（永远不会返回 `"SUPPRESSED"`）。

## 10. `slo_error_budget(total_requests, failed_requests, target_bp) -> dict`

校验顺序（严格按此顺序）：

1. `total_requests` 必须是整数（`int`，非 `bool`）且 `>= 0`，否则 `ValueError`。
2. `failed_requests` 必须是整数（`int`，非 `bool`）且 `>= 0`，否则 `ValueError`。
3. 若 `failed_requests > total_requests` → `InvalidCounts("failed_requests exceeds total_requests")`（`args == ("failed_requests exceeds total_requests",)`）。
4. `target_bp` 必须是整数（`int`，非 `bool`）且 `1 <= target_bp <= 10000`，否则 `ValueError`。

公式（全部基于整数运算；`//` 为 Python 向下取整除法）：

```python
allowed_failed = total_requests * (10000 - target_bp) // 10000
remaining = allowed_failed - failed_requests
exhausted = remaining <= 0            # 等号即耗尽：remaining == 0 -> True
burn_rate = round(failed_requests / allowed_failed, 4) if allowed_failed > 0 else None
achieved_bp = (total_requests - failed_requests) * 10000 // total_requests if total_requests > 0 else 10000
```

返回恰好 5 个键的字典：

```python
{"allowed_failed": int, "remaining": int, "exhausted": bool, "burn_rate": float | None, "achieved_bp": int}
```

确定性示例：

| 调用 | 返回 |
|---|---|
| `(1000, 5, 9900)` | `{"allowed_failed": 10, "remaining": 5, "exhausted": False, "burn_rate": 0.5, "achieved_bp": 9950}` |
| `(1000, 10, 9900)` | `{"allowed_failed": 10, "remaining": 0, "exhausted": True, "burn_rate": 1.0, "achieved_bp": 9900}` |
| `(1000, 11, 9900)` | `{"allowed_failed": 10, "remaining": -1, "exhausted": True, "burn_rate": 1.1, "achieved_bp": 9890}` |
| `(0, 0, 9990)` | `{"allowed_failed": 0, "remaining": 0, "exhausted": True, "burn_rate": None, "achieved_bp": 10000}` |
| `(10000, 10, 9990)` | `{"allowed_failed": 10, "remaining": 0, "exhausted": True, "burn_rate": 1.0, "achieved_bp": 9990}` |
| `(10000, 9, 9990)` | `{"allowed_failed": 10, "remaining": 1, "exhausted": False, "burn_rate": 0.9, "achieved_bp": 9991}` |
| `(7, 2, 9950)` | `{"allowed_failed": 0, "remaining": -2, "exhausted": True, "burn_rate": None, "achieved_bp": 7142}` |
| `(3, 1, 9999)` | `{"allowed_failed": 0, "remaining": -1, "exhausted": True, "burn_rate": None, "achieved_bp": 6666}` |
| `(100, 0, 10000)` | `{"allowed_failed": 0, "remaining": 0, "exhausted": True, "burn_rate": None, "achieved_bp": 10000}` |
| `(100, 100, 1)` | `{"allowed_failed": 99, "remaining": -1, "exhausted": True, "burn_rate": 1.0101, "achieved_bp": 0}` |

注意：`target_bp = 10000` 时 `allowed_failed` 恒为 0（→ `burn_rate is None`）；`total_requests == 0` 时 `allowed_failed = 0`、`remaining = 0`、`exhausted is True`、`burn_rate is None`、`achieved_bp == 10000`。

## 11. 边界速查表

| 场景 | 结果 |
|---|---|
| `value_ms == bucket`（如 `25.0` 对 `25`） | 落入该桶（含等号） |
| `value_ms > 最大桶` | 落入 `+Inf` 桶 |
| 桶重复/降序/含 `0`/含负数/含 `NaN`/空序列/非 list-tuple | `ValueError` |
| 同一 `(name, labels)` 用不同桶布局再次 `observe` | `ValueError`（不重置） |
| 同一指标名混用 counter/gauge/histogram | `ValueError` |
| `inc(..., value=-1)` / `value=NaN` / `value=True` | `ValueError` |
| `inc(..., value=0)` | 合法，返回原值（新键创建为 `0.0`） |
| 标签值含 `"`、`\`、换行 | `prometheus_text` 按 `\"`、`\\`、`\n` 转义 |
| `Tracer(max_spans=0)` / `True` / `2.5` | `ValueError` |
| `Tracer(sample_rate=0)` / `1.01` / `NaN` / `True` | `ValueError` |
| `sample_rate=1.0` | 永远采样 |
| `start_span` 父不存在 / 父跨 trace / 父已结束 | `UnknownParent(parent_id)` |
| 存活 span 数到 `max_spans` 再 `start_span` | 淘汰最早插入者（FIFO） |
| `end_span(now == started_at)` | 合法，`duration_ms == 0.0` |
| `end_span(now < started_at)` | `ValueError` |
| `end_span` 已结束 span | 返回原值（首次结束为准） |
| `end_span(status="WAT")` / `status=None` | `ValueError` |
| `spans` 中 `started_at` 相同 | 按 `span_id` 升序 |
| `trace_summary` 无存活 span | `UnknownTrace(trace_id)` |
| `trace_summary` 无已结束 span | `duration_ms is None` |
| `trace_summary` 无根 span（根被淘汰） | `root_span is None` |
| `emit(level="TRACE")` / `"info"` | `InvalidLevel(level)` |
| `emit(message="")` / `"   "` / 非 `str` | `ValueError` |
| `query(since=x, until=x)` | 含等号的 `ts == x` 记录 |
| `query(since > until)` | `[]` |
| `error_rate(window, now)` 窗口 `(now-window, now]` | 左开右闭；空窗口 `0.0`；`round(...,4)` |
| `error_rate(0, now)` / 负数 / `NaN` | `ValueError` |
| `evaluate` 条件不满足 | 返回 `"OK"`，清 `pending_since`，`last_fired` 保留 |
| `now - pending_since == for_sec` | `FIRING` |
| `now - last_fired == cooldown_sec` | `FIRING`（不再是 `SUPPRESSED`） |
| `evaluate` 未知告警 | `UnknownAlert(name)` |
| `slo_error_budget(10, 11, 9900)` | `InvalidCounts("failed_requests exceeds total_requests")` |
| `slo_error_budget(total, failed, 0)` / `10001` | `ValueError` |
| `remaining == 0` | `exhausted is True` |
| `allowed_failed == 0` | `burn_rate is None` |
| `total_requests == 0` | `achieved_bp == 10000` |

## 12. 判分与交付物

判分命令（在任务包根目录执行）：

```sh
HARBOR_WORKDIR=<submission> python3 -m pytest tests/test_outputs.py -v
```

`HARBOR_WORKDIR` 指向提交根目录（根目录下必须有 `app/__init__.py` 与 `app/game_observability.py`）。

判分包含以下 6 项验收标准（AC）：

1. **一个 Harbor 任务环境「游戏后端·可观测性建设」**：任务说明（`instruction.md`）、环境（`task.yaml`、`environment/`、`pyproject.toml`）、参考解（`solution/solve.sh` + `solution/app/game_observability.py`）、判分测试（`tests/test_outputs.py`）齐全，环境可稳定复现（`scripts/run.sh` 一键复现 gates，`environment/check_env.py` 自检）。
2. **参考解通过判分，空提交不通过**：`starter/` 桩（只含 `NotImplementedError`）作为提交必须使判分失败；参考解注入后全量测试通过。
3. **测试经变异测试验证并附结果**：`scripts/mutation_check.py` 对参考解施加语义变异体并逐个运行判分测试，全部被杀死（`kill_rate == 1.0`），结果写入 `docs/mutation_report.json`。
4. **附里程碑拆解、依赖图、各里程碑检查点**：`milestones.json`（M1–M6、`depends_on`、显式 `edges`、每个里程碑的 `checkpoint` 与 `check`、8 个遥测字段）与 `docs/dag.md`（Mermaid 依赖图）；`scripts/run_milestones.py` 按拓扑序回放并写 `docs/run-telemetry.jsonl`（每行含 `milestone_id`、`timestamp`、`started_at`、`finished_at`、`wait_ms`、`tokens_in`、`tokens_out`、`agent_turns`）。
5. **交付前完成一次模型试做与反作弊审计并附记录**：`docs/model-trial.md`、`docs/anti-cheat-audit.md`、`docs/audit_record.json`（`model_trial` 与 `anti_cheat` 均为已完成/通过）。
6. **附来源与授权说明**：`docs/SOURCES.md`、`docs/PROVENANCE.md`、根目录 `LICENSE`（允许 AI 模型训练与评测、修改与再分发；无真实生产数据与凭证）。

补充要求：

- `tests/test_outputs.py` 的 autouse 夹具会禁用 `socket.socket` / `socket.create_connection`；参考解不得导入网络、数据库、文件系统或时钟/随机模块。
- 参考解内不得出现测试夹具字面量（如 `"hits"`、`"tick_ms"`、`"t1"`、`"tick_p95"` 等测试数据）或任何凭证形态字符串；所有状态由输入驱动。
- 包内所有文档与脚本不得包含绝对路径（`/workspace` 等）或凭证。

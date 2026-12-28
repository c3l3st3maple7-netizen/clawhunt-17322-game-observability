"""Reference solution for Harbor task #17322 (游戏后端 · 可观测性建设).

In-memory observability toolkit for a game backend: labelled metrics registry with
histograms and Prometheus text exposition, trace spans with parent checks and summaries,
log correlation with error-rate windows, alert rule state machine with cooldown and an
SLO error-budget calculator.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import deque
from typing import Any

DEFAULT_BUCKETS: tuple[float, ...] = (5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)
LOG_LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")
SPAN_STATUSES = ("OK", "ERROR")

_METRIC_NAME_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
_LABEL_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


class DuplicateSpan(Exception):
    pass


class UnknownParent(Exception):
    pass


class UnknownSpan(Exception):
    pass


class UnknownTrace(Exception):
    pass


class InvalidLevel(Exception):
    pass


class UnknownAlert(Exception):
    pass


class InvalidCounts(Exception):
    pass


def _require_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _require_optional_text(value: object, field: str) -> str | None:
    if value is None:
        return None
    return _require_text(value, field)


def _require_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a finite number")
    return number


def _require_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an integer")
    return value


def _require_metric_name(name: object) -> str:
    if not isinstance(name, str) or not _METRIC_NAME_RE.match(name):
        raise ValueError("metric name must match [a-zA-Z_:][a-zA-Z0-9_:]*")
    return name


def _require_labels(labels: object) -> tuple[tuple[str, str], ...]:
    if labels is None:
        return ()
    if not isinstance(labels, dict):
        raise ValueError("labels must be a dict of label name to string value")
    pairs: list[tuple[str, str]] = []
    for key, value in labels.items():
        if not isinstance(key, str) or not _LABEL_NAME_RE.match(key):
            raise ValueError("label names must match [a-zA-Z_][a-zA-Z0-9_]*")
        if not isinstance(value, str):
            raise ValueError("label values must be strings")
        pairs.append((key, value))
    return tuple(sorted(pairs))


def _require_buckets(buckets: object) -> tuple[float, ...]:
    if not isinstance(buckets, (list, tuple)) or not buckets:
        raise ValueError("buckets must be a non-empty list or tuple of strictly ascending positive numbers")
    out: list[float] = []
    previous: float | None = None
    for item in buckets:
        number = _require_number(item, "bucket")
        if number <= 0:
            raise ValueError("buckets must be positive")
        if previous is not None and number <= previous:
            raise ValueError("buckets must be strictly ascending")
        out.append(number)
        previous = number
    return tuple(out)


def _escape_label_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _fmt(value: float) -> str:
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return repr(round(number, 9))


def _label_text(key: tuple[tuple[str, str], ...], extra: str = "") -> str:
    parts = [f'{k}="{_escape_label_value(v)}"' for k, v in key]
    if extra:
        parts.append(extra)
    return "{" + ",".join(parts) + "}" if parts else ""


class MetricRegistry:
    def __init__(self) -> None:
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._histograms: dict[tuple[str, tuple[tuple[str, str], ...]], dict[str, Any]] = {}
        self._kinds: dict[str, str] = {}

    def _claim(self, name: str, kind: str) -> None:
        existing = self._kinds.get(name)
        if existing is not None and existing != kind:
            raise ValueError(f"metric {name} is already registered as a {existing}")
        self._kinds[name] = kind

    def inc(self, name: str, labels: dict[str, str] | None = None, value: float = 1) -> float:
        _require_metric_name(name)
        key_labels = _require_labels(labels)
        step = _require_number(value, "value")
        if step < 0:
            raise ValueError("counter increment must be >= 0")
        self._claim(name, "counter")
        key = (name, key_labels)
        self._counters[key] = self._counters.get(key, 0.0) + step
        return self._counters[key]

    def set_gauge(self, name: str, value: float, labels: dict[str, str] | None = None) -> None:
        _require_metric_name(name)
        key_labels = _require_labels(labels)
        number = _require_number(value, "value")
        self._claim(name, "gauge")
        self._gauges[(name, key_labels)] = number

    def observe(
        self, name: str, value_ms: float, labels: dict[str, str] | None = None,
        buckets: tuple[float, ...] = DEFAULT_BUCKETS,
    ) -> None:
        _require_metric_name(name)
        key_labels = _require_labels(labels)
        value = _require_number(value_ms, "value_ms")
        if value < 0:
            raise ValueError("value_ms must be >= 0")
        layout = _require_buckets(buckets)
        key = (name, key_labels)
        hist = self._histograms.get(key)
        if hist is not None and tuple(hist["buckets"]) != layout:
            raise ValueError("buckets differ from the histogram's existing bucket layout")
        self._claim(name, "histogram")
        if hist is None:
            hist = {"buckets": layout, "counts": [0] * (len(layout) + 1), "sum": 0.0, "count": 0}
            self._histograms[key] = hist
        for i, bucket in enumerate(layout):
            if value <= bucket:
                hist["counts"][i] += 1
                break
        else:
            hist["counts"][-1] += 1
        hist["sum"] = float(hist["sum"]) + value
        hist["count"] = int(hist["count"]) + 1

    def histogram_stats(self, name: str, labels: dict[str, str] | None = None) -> dict[str, Any]:
        _require_metric_name(name)
        key_labels = _require_labels(labels)
        hist = self._histograms.get((name, key_labels))
        if hist is None:
            return {"count": 0, "sum": 0.0, "buckets": []}
        running = 0
        buckets_out: list[dict[str, Any]] = []
        for i, bucket in enumerate(hist["buckets"]):
            running += int(hist["counts"][i])
            buckets_out.append({"le": float(bucket), "count": running})
        buckets_out.append({"le": "+Inf", "count": int(hist["count"])})
        return {"count": int(hist["count"]), "sum": float(hist["sum"]), "buckets": buckets_out}

    def snapshot(self) -> dict[str, Any]:
        counters: list[dict[str, Any]] = [
            {"name": name, "labels": dict(labels), "value": self._counters[(name, labels)]}
            for name, labels in sorted(self._counters)
        ]
        gauges: list[dict[str, Any]] = [
            {"name": name, "labels": dict(labels), "value": self._gauges[(name, labels)]}
            for name, labels in sorted(self._gauges)
        ]
        histograms: list[dict[str, Any]] = []
        for name, labels in sorted(self._histograms):
            histograms.append({"name": name, "labels": dict(labels), **self.histogram_stats(name, dict(labels))})
        return {"counters": counters, "gauges": gauges, "histograms": histograms}

    def prometheus_text(self) -> str:
        lines: list[str] = []
        for name, labels in sorted(self._counters):
            lines.append(f"{name}{_label_text(labels)} {_fmt(self._counters[(name, labels)])}")
        for name, labels in sorted(self._gauges):
            lines.append(f"{name}{_label_text(labels)} {_fmt(self._gauges[(name, labels)])}")
        for name, labels in sorted(self._histograms):
            hist = self._histograms[(name, labels)]
            running = 0
            for i, bucket in enumerate(hist["buckets"]):
                running += int(hist["counts"][i])
                le_text = f"le={_fmt(float(bucket))}"
                lines.append(f"{name}_bucket{_label_text(labels, le_text)} {running}")
            lines.append(f"{name}_bucket{_label_text(labels, 'le=+Inf')} {int(hist['count'])}")
            lines.append(f"{name}_sum{_label_text(labels)} {_fmt(float(hist['sum']))}")
            lines.append(f"{name}_count{_label_text(labels)} {int(hist['count'])}")
        return "\n".join(lines) + ("\n" if lines else "")


class Tracer:
    def __init__(self, max_spans: int = 1000, sample_rate: float = 1.0) -> None:
        self.max_spans = _require_int(max_spans, "max_spans")
        if self.max_spans < 1:
            raise ValueError("max_spans must be >= 1")
        rate = _require_number(sample_rate, "sample_rate")
        if not (0 < rate <= 1):
            raise ValueError("sample_rate must be in (0, 1]")
        self.sample_rate = rate
        self._spans: dict[tuple[str, str], dict[str, Any]] = {}
        self._order: deque[tuple[str, str]] = deque()

    def should_sample(self, trace_id: str) -> bool:
        _require_text(trace_id, "trace_id")
        digest = hashlib.sha256(trace_id.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:8], "big") % 10000
        return bucket < round(self.sample_rate * 10000)

    def start_span(
        self, trace_id: str, span_id: str, parent_id: str | None, name: str, now: float
    ) -> dict[str, Any]:
        _require_text(trace_id, "trace_id")
        _require_text(span_id, "span_id")
        _require_text(name, "name")
        _require_optional_text(parent_id, "parent_id")
        moment = _require_number(now, "now")
        key = (trace_id, span_id)
        if key in self._spans:
            raise DuplicateSpan(span_id)
        if parent_id is not None:
            parent = self._spans.get((trace_id, parent_id))
            if parent is None or parent["ended_at"] is not None:
                raise UnknownParent(parent_id)
        if len(self._order) >= self.max_spans:
            oldest = self._order.popleft()
            self._spans.pop(oldest, None)
        span = {
            "trace_id": trace_id, "span_id": span_id, "parent_id": parent_id, "name": name,
            "started_at": moment, "ended_at": None, "duration_ms": None, "status": None,
        }
        self._spans[key] = span
        self._order.append(key)
        return dict(span)

    def end_span(self, trace_id: str, span_id: str, now: float, status: str = "OK") -> dict[str, Any]:
        _require_text(trace_id, "trace_id")
        _require_text(span_id, "span_id")
        moment = _require_number(now, "now")
        span = self._spans.get((trace_id, span_id))
        if span is None:
            raise UnknownSpan(span_id)
        if not isinstance(status, str) or status not in SPAN_STATUSES:
            raise ValueError("status must be OK or ERROR")
        if moment < float(span["started_at"]):
            raise ValueError("now must not precede started_at")
        if span["ended_at"] is None:
            span["ended_at"] = moment
            span["duration_ms"] = round((moment - float(span["started_at"])) * 1000.0, 3)
            span["status"] = status
        return dict(span)

    def spans(self, trace_id: str) -> list[dict[str, Any]]:
        _require_text(trace_id, "trace_id")
        found = [s for (t, _sid), s in self._spans.items() if t == trace_id]
        ordered = sorted(found, key=lambda s: (float(s["started_at"]), str(s["span_id"])))
        return [dict(s) for s in ordered]

    def trace_summary(self, trace_id: str) -> dict[str, Any]:
        _require_text(trace_id, "trace_id")
        found = [s for (t, _sid), s in self._spans.items() if t == trace_id]
        if not found:
            raise UnknownTrace(trace_id)
        finished = [s for s in found if s["ended_at"] is not None]
        duration_ms: float | None = None
        if finished:
            start = min(float(s["started_at"]) for s in finished)
            end = max(float(s["ended_at"]) for s in finished)
            duration_ms = round((end - start) * 1000.0, 3)
        roots = [s for s in found if s["parent_id"] is None]
        root_span: str | None = None
        if roots:
            root = min(roots, key=lambda s: (float(s["started_at"]), str(s["span_id"])))
            root_span = str(root["span_id"])
        return {
            "trace_id": trace_id,
            "span_count": len(found),
            "error_count": sum(1 for s in found if s["status"] == "ERROR"),
            "duration_ms": duration_ms,
            "root_span": root_span,
        }


class LogCorrelator:
    def __init__(self) -> None:
        self._logs: list[dict[str, Any]] = []

    def emit(
        self, level: str, message: str, trace_id: str | None = None,
        span_id: str | None = None, now: float = 0.0,
    ) -> dict[str, Any]:
        if not isinstance(level, str) or level not in LOG_LEVELS:
            raise InvalidLevel(level)
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message must be non-empty text")
        _require_optional_text(trace_id, "trace_id")
        _require_optional_text(span_id, "span_id")
        ts = _require_number(now, "now")
        record = {
            "level": level, "message": message, "trace_id": trace_id,
            "span_id": span_id, "ts": ts,
        }
        self._logs.append(record)
        return dict(record)

    def query(
        self, level: str | None = None, trace_id: str | None = None,
        since: float | None = None, until: float | None = None,
    ) -> list[dict[str, Any]]:
        if level is not None and (not isinstance(level, str) or level not in LOG_LEVELS):
            raise InvalidLevel(level)
        _require_optional_text(trace_id, "trace_id")
        low = None if since is None else _require_number(since, "since")
        high = None if until is None else _require_number(until, "until")
        out: list[dict[str, Any]] = []
        for rec in self._logs:
            if level is not None and rec["level"] != level:
                continue
            if trace_id is not None and rec["trace_id"] != trace_id:
                continue
            if low is not None and rec["ts"] < low:
                continue
            if high is not None and rec["ts"] > high:
                continue
            out.append(dict(rec))
        return out

    def error_rate(self, window_sec: float, now: float) -> float:
        window = _require_number(window_sec, "window_sec")
        if window <= 0:
            raise ValueError("window_sec must be positive")
        moment = _require_number(now, "now")
        cutoff = round(moment - window, 9)
        in_window = [r for r in self._logs if cutoff < r["ts"] <= moment]
        if not in_window:
            return 0.0
        errors = sum(1 for r in in_window if r["level"] == "ERROR")
        return round(errors / len(in_window), 4)

    def stats(self) -> dict[str, int]:
        return {lvl: sum(1 for r in self._logs if r["level"] == lvl) for lvl in LOG_LEVELS}


class AlertEvaluator:
    def __init__(self, rules: dict[str, dict[str, Any]]) -> None:
        if not isinstance(rules, dict):
            raise ValueError("rules must be a dict")
        self.rules: dict[str, dict[str, Any]] = {}
        self._state: dict[str, dict[str, Any]] = {}
        for name, rule in rules.items():
            _require_text(name, "alert name")
            if not isinstance(rule, dict):
                raise ValueError(f"rule for {name} must be a dict")
            comparator = rule.get("comparator")
            if not isinstance(comparator, str) or comparator not in (">", ">="):
                raise ValueError(f"invalid comparator for {name}")
            if "threshold" not in rule:
                raise ValueError(f"threshold is required for {name}")
            threshold = _require_number(rule["threshold"], "threshold")
            for_sec = _require_number(rule.get("for_sec", 0), "for_sec")
            cooldown_sec = _require_number(rule.get("cooldown_sec", 0), "cooldown_sec")
            if for_sec < 0 or cooldown_sec < 0:
                raise ValueError(f"negative duration for {name}")
            self.rules[name] = {
                "threshold": threshold, "comparator": comparator,
                "for_sec": for_sec, "cooldown_sec": cooldown_sec,
            }
            self._state[name] = {"state": "OK", "pending_since": None, "last_fired": None}

    def evaluate(self, name: str, value: float, now: float) -> str:
        if not isinstance(name, str) or name not in self.rules:
            raise UnknownAlert(name)
        number = _require_number(value, "value")
        moment = _require_number(now, "now")
        rule = self.rules[name]
        st = self._state[name]
        condition = number > rule["threshold"] if rule["comparator"] == ">" else number >= rule["threshold"]
        if not condition:
            st["state"] = "OK"
            st["pending_since"] = None
            return "OK"
        if st["state"] == "FIRING":
            if st["last_fired"] is not None and round(moment - float(st["last_fired"]), 9) < rule["cooldown_sec"]:
                return "SUPPRESSED"
            st["last_fired"] = moment
            return "FIRING"
        if st["pending_since"] is None:
            st["pending_since"] = moment
        if round(moment - float(st["pending_since"]), 9) >= rule["for_sec"]:
            st["state"] = "FIRING"
            st["last_fired"] = moment
            return "FIRING"
        st["state"] = "PENDING"
        return "PENDING"

    def state(self, name: str) -> str:
        if not isinstance(name, str) or name not in self.rules:
            raise UnknownAlert(name)
        return str(self._state[name]["state"])


def slo_error_budget(total_requests: int, failed_requests: int, target_bp: int) -> dict[str, Any]:
    total = _require_int(total_requests, "total_requests")
    if total < 0:
        raise ValueError("total_requests must be >= 0")
    failed = _require_int(failed_requests, "failed_requests")
    if failed < 0:
        raise ValueError("failed_requests must be >= 0")
    if failed > total:
        raise InvalidCounts("failed_requests exceeds total_requests")
    bp = _require_int(target_bp, "target_bp")
    if bp < 1 or bp > 10000:
        raise ValueError("target_bp must be in 1..10000")
    allowed_failed = total * (10000 - bp) // 10000
    remaining = allowed_failed - failed
    exhausted = remaining <= 0
    burn_rate = round(failed / allowed_failed, 4) if allowed_failed > 0 else None
    achieved_bp = (total - failed) * 10000 // total if total > 0 else 10000
    return {
        "allowed_failed": allowed_failed,
        "remaining": remaining,
        "exhausted": exhausted,
        "burn_rate": burn_rate,
        "achieved_bp": achieved_bp,
    }

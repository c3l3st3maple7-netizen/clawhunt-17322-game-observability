#!/usr/bin/env python3
"""Mutation testing for #17322: apply semantic mutants to the reference module and require every one to be killed.

Writes docs/mutation_report.json with per-mutant label, module, description, status and failing tests.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
MODULE = "app/game_observability.py"

MUTANTS: list[dict[str, str]] = [
    # --- shared validation helpers ------------------------------------------
    {
        "label": "bool_accepted_as_number",
        "description": "_require_number accepts bool True/False as a number",
        "old": "    if isinstance(value, bool) or not isinstance(value, (int, float)):",
        "new": "    if not isinstance(value, (int, float)):",
    },
    {
        "label": "bool_accepted_as_int",
        "description": "_require_int accepts bool True/False as an integer",
        "old": "    if isinstance(value, bool) or not isinstance(value, int):",
        "new": "    if not isinstance(value, int):",
    },
    {
        "label": "nan_accepted_as_number",
        "description": "_require_number skips math.isfinite and accepts NaN/Inf",
        "old": "    if not math.isfinite(number):",
        "new": "    if False:",
    },
    {
        "label": "whitespace_text_allowed",
        "description": "_require_text only rejects empty strings, not whitespace-only strings",
        "old": "    if not isinstance(value, str) or not value.strip():",
        "new": "    if not isinstance(value, str) or not value:",
    },
    {
        "label": "optional_text_unchecked",
        "description": "_require_optional_text returns non-None values without validation",
        "old": "    if value is None:\n        return None\n    return _require_text(value, field)",
        "new": "    return None if value is None else value",
    },
    {
        "label": "metric_name_regex_loose",
        "description": "metric name regex accepts any non-empty text",
        "old": '_METRIC_NAME_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")',
        "new": '_METRIC_NAME_RE = re.compile(r"^.+$")',
    },
    {
        "label": "label_name_regex_loose",
        "description": "label name regex accepts any non-empty text",
        "old": '_LABEL_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")',
        "new": '_LABEL_NAME_RE = re.compile(r"^.+$")',
    },
    {
        "label": "labels_not_sorted",
        "description": "_require_labels keeps insertion order instead of sorting label pairs",
        "old": "        pairs.append((key, value))\n    return tuple(sorted(pairs))",
        "new": "        pairs.append((key, value))\n    return tuple(pairs)",
    },
    {
        "label": "label_value_non_str_allowed",
        "description": "_require_labels accepts non-str label values",
        "old": '        if not isinstance(value, str):\n            raise ValueError("label values must be strings")',
        "new": '        if False:\n            raise ValueError("label values must be strings")',
    },
    {
        "label": "buckets_allow_duplicates",
        "description": "_require_buckets allows equal adjacent buckets",
        "old": "        if previous is not None and number <= previous:",
        "new": "        if previous is not None and number < previous:",
    },
    {
        "label": "buckets_accept_nonpositive",
        "description": "_require_buckets accepts bucket values <= 0",
        "old": '        if number <= 0:\n            raise ValueError("buckets must be positive")',
        "new": '        if number < 0:\n            raise ValueError("buckets must be positive")',
    },
    {
        "label": "buckets_accept_non_sequence",
        "description": "_require_buckets skips the list/tuple type check",
        "old": "    if not isinstance(buckets, (list, tuple)) or not buckets:",
        "new": "    if not buckets:",
    },
    {
        "label": "escape_double_quote_removed",
        "description": "_escape_label_value does not escape double quotes",
        "old": r'''    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")''',
        "new": r'''    return value.replace("\\", "\\\\").replace("\n", "\\n")''',
    },
    {
        "label": "escape_backslash_removed",
        "description": "_escape_label_value does not escape backslashes",
        "old": r'''    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")''',
        "new": r'''    return value.replace('"', '\\"').replace("\n", "\\n")''',
    },
    {
        "label": "escape_newline_removed",
        "description": "_escape_label_value does not escape newlines",
        "old": r'''    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")''',
        "new": r'''    return value.replace("\\", "\\\\").replace('"', '\\"')''',
    },
    {
        "label": "fmt_no_round",
        "description": "_fmt drops round(v, 9) and leaks float drift into text",
        "old": "    return repr(round(number, 9))",
        "new": "    return repr(number)",
    },
    {
        "label": "fmt_rounds_to_4",
        "description": "_fmt rounds to 4 decimals instead of 9",
        "old": "    return repr(round(number, 9))",
        "new": "    return repr(round(number, 4))",
    },
    {
        "label": "fmt_integer_branch_disabled",
        "description": "_fmt no longer collapses integer-valued floats to int text",
        "old": "    if number.is_integer():\n        return str(int(number))",
        "new": "    if False:\n        return str(int(number))",
    },
    {
        "label": "fmt_int_keeps_float_repr",
        "description": "_fmt returns str(float) instead of str(int) for integer values",
        "old": "        return str(int(number))",
        "new": "        return str(number)",
    },
    {
        "label": "label_le_placed_first",
        "description": "_label_text puts the le= extra before the sorted labels",
        "old": "    if extra:\n        parts.append(extra)",
        "new": "    if extra:\n        parts.insert(0, extra)",
    },
    {
        "label": "label_block_dropped_without_key",
        "description": "_label_text emits no braces when there are no labels even if le= is present",
        "old": '    return "{" + ",".join(parts) + "}" if parts else ""',
        "new": '    return "{" + ",".join(parts) + "}" if key else ""',
    },
    # --- MetricRegistry ------------------------------------------------------
    {
        "label": "inc_allows_negative",
        "description": "inc accepts a negative increment",
        "old": '        if step < 0:\n            raise ValueError("counter increment must be >= 0")',
        "new": '        if False:\n            raise ValueError("counter increment must be >= 0")',
    },
    {
        "label": "inc_overwrites_instead_of_accumulates",
        "description": "inc replaces the counter value instead of adding to it",
        "old": "        self._counters[key] = self._counters.get(key, 0.0) + step",
        "new": "        self._counters[key] = step",
    },
    {
        "label": "inc_returns_step",
        "description": "inc returns the increment instead of the accumulated total",
        "old": "        self._counters[key] = self._counters.get(key, 0.0) + step\n        return self._counters[key]",
        "new": "        self._counters[key] = self._counters.get(key, 0.0) + step\n        return step",
    },
    {
        "label": "claim_does_not_bind_kind",
        "description": "_claim forgets the metric kind binding",
        "old": "        self._kinds[name] = kind",
        "new": "        pass",
    },
    {
        "label": "claim_allows_conflict",
        "description": "_claim allows mixing counter/gauge/histogram under one name",
        "old": "        if existing is not None and existing != kind:",
        "new": "        if False:",
    },
    {
        "label": "gauge_rejects_negative",
        "description": "set_gauge rejects negative gauge values",
        "old": '        number = _require_number(value, "value")\n        self._claim(name, "gauge")\n        self._gauges[(name, key_labels)] = number',
        "new": '        number = _require_number(value, "value")\n        if number < 0:\n            raise ValueError("gauge must be >= 0")\n        self._claim(name, "gauge")\n        self._gauges[(name, key_labels)] = number',
    },
    {
        "label": "observe_allows_negative",
        "description": "observe accepts a negative value_ms",
        "old": '        if value < 0:\n            raise ValueError("value_ms must be >= 0")',
        "new": '        if False:\n            raise ValueError("value_ms must be >= 0")',
    },
    {
        "label": "observe_bucket_strict_upper",
        "description": "observe sends value_ms == bucket to the next bucket (strict <)",
        "old": '            if value <= bucket:\n                hist["counts"][i] += 1\n                break',
        "new": '            if value < bucket:\n                hist["counts"][i] += 1\n                break',
    },
    {
        "label": "observe_layout_mismatch_ignored",
        "description": "observe silently ignores a different bucket layout for the same series",
        "old": '        if hist is not None and tuple(hist["buckets"]) != layout:\n            raise ValueError("buckets differ from the histogram\'s existing bucket layout")',
        "new": '        if False:\n            raise ValueError("buckets differ from the histogram\'s existing bucket layout")',
    },
    {
        "label": "observe_layout_same_rejected",
        "description": "observe rejects a matching bucket layout instead of a mismatching one",
        "old": '        if hist is not None and tuple(hist["buckets"]) != layout:',
        "new": '        if hist is not None and tuple(hist["buckets"]) == layout:',
    },
    {
        "label": "observe_double_counts_without_break",
        "description": "observe does not break after the matching bucket, double counting the sample",
        "old": '            if value <= bucket:\n                hist["counts"][i] += 1\n                break\n        else:\n            hist["counts"][-1] += 1',
        "new": '            if value <= bucket:\n                hist["counts"][i] += 1\n                continue\n            hist["counts"][-1] += 1',
    },
    {
        "label": "observe_sum_overwritten",
        "description": "observe stores the last value instead of accumulating the sum",
        "old": '        hist["sum"] = float(hist["sum"]) + value',
        "new": '        hist["sum"] = value',
    },
    {
        "label": "observe_count_overwritten",
        "description": "observe always sets count to 1 instead of incrementing",
        "old": '        hist["count"] = int(hist["count"]) + 1',
        "new": '        hist["count"] = 1',
    },
    {
        "label": "observe_overflow_to_first_bucket",
        "description": "observe puts values above the last bucket into the first bucket",
        "old": '        else:\n            hist["counts"][-1] += 1',
        "new": '        else:\n            hist["counts"][0] += 1',
    },
    {
        "label": "hist_stats_not_cumulative",
        "description": "histogram_stats reports non-cumulative bucket counts",
        "old": '        for i, bucket in enumerate(hist["buckets"]):\n            running += int(hist["counts"][i])\n            buckets_out.append({"le": float(bucket), "count": running})',
        "new": '        for i, bucket in enumerate(hist["buckets"]):\n            running = int(hist["counts"][i])\n            buckets_out.append({"le": float(bucket), "count": running})',
    },
    {
        "label": "hist_stats_unknown_shape",
        "description": "histogram_stats returns a non-empty bucket list for an unknown histogram",
        "old": '        if hist is None:\n            return {"count": 0, "sum": 0.0, "buckets": []}',
        "new": '        if hist is None:\n            return {"count": 0, "sum": 0.0, "buckets": [{"le": "+Inf", "count": 0}]}',
    },
    {
        "label": "hist_stats_le_as_text",
        "description": "histogram_stats returns le as formatted text instead of float",
        "old": '            buckets_out.append({"le": float(bucket), "count": running})',
        "new": '            buckets_out.append({"le": _fmt(float(bucket)), "count": running})',
    },
    {
        "label": "hist_stats_sum_rounded",
        "description": "histogram_stats rounds the raw sum to 9 decimals",
        "old": '        return {"count": int(hist["count"]), "sum": float(hist["sum"]), "buckets": buckets_out}',
        "new": '        return {"count": int(hist["count"]), "sum": round(float(hist["sum"]), 9), "buckets": buckets_out}',
    },
    {
        "label": "hist_stats_inf_count_off_by_one",
        "description": "histogram_stats +Inf bucket count is off by one",
        "old": '        buckets_out.append({"le": "+Inf", "count": int(hist["count"])})',
        "new": '        buckets_out.append({"le": "+Inf", "count": int(hist["count"]) + 1})',
    },
    {
        "label": "snapshot_counters_unsorted",
        "description": "snapshot returns counters in insertion order instead of sorted",
        "old": '        counters: list[dict[str, Any]] = [\n            {"name": name, "labels": dict(labels), "value": self._counters[(name, labels)]}\n            for name, labels in sorted(self._counters)\n        ]',
        "new": '        counters: list[dict[str, Any]] = [\n            {"name": name, "labels": dict(labels), "value": self._counters[(name, labels)]}\n            for name, labels in self._counters\n        ]',
    },
    {
        "label": "snapshot_counters_labels_raw_tuple",
        "description": "snapshot exposes the internal label tuple instead of a dict copy",
        "old": '            {"name": name, "labels": dict(labels), "value": self._counters[(name, labels)]}',
        "new": '            {"name": name, "labels": labels, "value": self._counters[(name, labels)]}',
    },
    {
        "label": "snapshot_gauges_unsorted",
        "description": "snapshot returns gauges in insertion order instead of sorted",
        "old": '        gauges: list[dict[str, Any]] = [\n            {"name": name, "labels": dict(labels), "value": self._gauges[(name, labels)]}\n            for name, labels in sorted(self._gauges)\n        ]',
        "new": '        gauges: list[dict[str, Any]] = [\n            {"name": name, "labels": dict(labels), "value": self._gauges[(name, labels)]}\n            for name, labels in self._gauges\n        ]',
    },
    {
        "label": "snapshot_histograms_unsorted",
        "description": "snapshot returns histograms in insertion order instead of sorted",
        "old": "        for name, labels in sorted(self._histograms):\n            histograms.append(",
        "new": "        for name, labels in self._histograms:\n            histograms.append(",
    },
    {
        "label": "snapshot_hist_missing_stats",
        "description": "snapshot histogram entries omit count/sum/buckets",
        "old": '            histograms.append({"name": name, "labels": dict(labels), **self.histogram_stats(name, dict(labels))})',
        "new": '            histograms.append({"name": name, "labels": dict(labels)})',
    },
    {
        "label": "prometheus_gauge_value_int_cast",
        "description": "prometheus_text truncates gauge values with int()",
        "old": '        for name, labels in sorted(self._gauges):\n            lines.append(f"{name}{_label_text(labels)} {_fmt(self._gauges[(name, labels)])}")',
        "new": '        for name, labels in sorted(self._gauges):\n            lines.append(f"{name}{_label_text(labels)} {_fmt(float(int(self._gauges[(name, labels)])))}")',
    },
    {
        "label": "prometheus_hist_sum_int_cast",
        "description": "prometheus_text truncates the histogram _sum with int()",
        "old": '            lines.append(f"{name}_sum{_label_text(labels)} {_fmt(float(hist[\'sum\']))}")',
        "new": '            lines.append(f"{name}_sum{_label_text(labels)} {_fmt(float(int(hist[\'sum\'])))}")',
    },
    {
        "label": "prometheus_hist_count_uses_sum",
        "description": "prometheus_text prints the sum in place of the _count",
        "old": '            lines.append(f"{name}_count{_label_text(labels)} {int(hist[\'count\'])}")',
        "new": '            lines.append(f"{name}_count{_label_text(labels)} {int(hist[\'sum\'])}")',
    },
    {
        "label": "prometheus_inf_label_wrong",
        "description": "prometheus_text writes le=Inf instead of le=+Inf",
        "old": '            lines.append(f"{name}_bucket{_label_text(labels, \'le=+Inf\')} {int(hist[\'count\'])}")',
        "new": '            lines.append(f"{name}_bucket{_label_text(labels, \'le=Inf\')} {int(hist[\'count\'])}")',
    },
    {
        "label": "prometheus_no_trailing_newline",
        "description": "prometheus_text omits the trailing newline on non-empty output",
        "old": '        return "\\n".join(lines) + ("\\n" if lines else "")',
        "new": '        return "\\n".join(lines)',
    },
    {
        "label": "prometheus_empty_gets_newline",
        "description": "prometheus_text returns a newline for an empty registry",
        "old": '        return "\\n".join(lines) + ("\\n" if lines else "")',
        "new": '        return "\\n".join(lines) + "\\n"',
    },
    {
        "label": "prometheus_bucket_not_cumulative",
        "description": "prometheus_text prints non-cumulative bucket counts",
        "old": '                running += int(hist["counts"][i])\n                le_text = f"le={_fmt(float(bucket))}"',
        "new": '                running = int(hist["counts"][i])\n                le_text = f"le={_fmt(float(bucket))}"',
    },
    # --- Tracer ---------------------------------------------------------------
    {
        "label": "tracer_max_spans_zero_allowed",
        "description": "Tracer accepts max_spans = 0",
        "old": '        if self.max_spans < 1:\n            raise ValueError("max_spans must be >= 1")',
        "new": '        if self.max_spans < 0:\n            raise ValueError("max_spans must be >= 1")',
    },
    {
        "label": "tracer_rate_zero_allowed",
        "description": "Tracer accepts sample_rate = 0",
        "old": "        if not (0 < rate <= 1):",
        "new": "        if not (0 <= rate <= 1):",
    },
    {
        "label": "tracer_rate_one_rejected",
        "description": "Tracer rejects sample_rate = 1.0",
        "old": "        if not (0 < rate <= 1):",
        "new": "        if not (0 < rate < 1):",
    },
    {
        "label": "sample_little_endian",
        "description": "should_sample decodes the sha256 prefix as little-endian",
        "old": '        bucket = int.from_bytes(digest[:8], "big") % 10000',
        "new": '        bucket = int.from_bytes(digest[:8], "little") % 10000',
    },
    {
        "label": "sample_tail_bytes",
        "description": "should_sample uses the last 8 digest bytes instead of the first 8",
        "old": '        bucket = int.from_bytes(digest[:8], "big") % 10000',
        "new": '        bucket = int.from_bytes(digest[-8:], "big") % 10000',
    },
    {
        "label": "sample_mod_1000",
        "description": "should_sample takes the bucket modulo 1000 instead of 10000",
        "old": '        bucket = int.from_bytes(digest[:8], "big") % 10000',
        "new": '        bucket = int.from_bytes(digest[:8], "big") % 1000',
    },
    {
        "label": "sample_le_instead_of_lt",
        "description": "should_sample uses <= so bucket == threshold is sampled",
        "old": "        return bucket < round(self.sample_rate * 10000)",
        "new": "        return bucket <= round(self.sample_rate * 10000)",
    },
    {
        "label": "sample_int_instead_of_round",
        "description": "should_sample truncates rate*10000 with int() instead of round()",
        "old": "        return bucket < round(self.sample_rate * 10000)",
        "new": "        return bucket < int(self.sample_rate * 10000)",
    },
    {
        "label": "should_sample_skips_validation",
        "description": "should_sample does not validate trace_id",
        "old": '    def should_sample(self, trace_id: str) -> bool:\n        _require_text(trace_id, "trace_id")',
        "new": "    def should_sample(self, trace_id: str) -> bool:\n        pass",
    },
    {
        "label": "start_span_duplicate_ignored",
        "description": "start_span silently allows a duplicate (trace_id, span_id)",
        "old": "        if key in self._spans:\n            raise DuplicateSpan(span_id)",
        "new": "        if False:\n            raise DuplicateSpan(span_id)",
    },
    {
        "label": "duplicate_exception_arg_wrong",
        "description": "DuplicateSpan carries trace_id instead of span_id",
        "old": "            raise DuplicateSpan(span_id)",
        "new": "            raise DuplicateSpan(trace_id)",
    },
    {
        "label": "unknown_parent_allows_ended",
        "description": "start_span accepts an ended parent span",
        "old": '            if parent is None or parent["ended_at"] is not None:',
        "new": "            if parent is None:",
    },
    {
        "label": "unknown_parent_any_trace",
        "description": "start_span looks up the parent across all traces",
        "old": "            parent = self._spans.get((trace_id, parent_id))",
        "new": "            parent = next((s for (_t, sid), s in self._spans.items() if sid == parent_id), None)",
    },
    {
        "label": "eviction_picks_latest_started",
        "description": "capacity eviction removes the span with the largest started_at instead of FIFO",
        "old": "        if len(self._order) >= self.max_spans:\n            oldest = self._order.popleft()\n            self._spans.pop(oldest, None)",
        "new": '        if len(self._order) >= self.max_spans:\n            oldest = max(self._order, key=lambda k: float(self._spans[k]["started_at"]))\n            self._order.remove(oldest)\n            self._spans.pop(oldest, None)',
    },
    {
        "label": "eviction_condition_strict",
        "description": "start_span only evicts when len > max_spans (one span too many)",
        "old": "        if len(self._order) >= self.max_spans:",
        "new": "        if len(self._order) > self.max_spans:",
    },
    {
        "label": "eviction_keeps_span_dict",
        "description": "capacity eviction pops the order queue but keeps the span entry",
        "old": "            oldest = self._order.popleft()\n            self._spans.pop(oldest, None)",
        "new": "            oldest = self._order.popleft()",
    },
    {
        "label": "start_span_returns_internal_dict",
        "description": "start_span returns the internal span dict instead of a copy",
        "old": "        self._spans[key] = span\n        self._order.append(key)\n        return dict(span)",
        "new": "        self._spans[key] = span\n        self._order.append(key)\n        return span",
    },
    {
        "label": "start_span_name_not_validated",
        "description": "start_span skips validation of the span name",
        "old": '        _require_text(trace_id, "trace_id")\n        _require_text(span_id, "span_id")\n        _require_text(name, "name")\n        _require_optional_text(parent_id, "parent_id")\n        moment = _require_number(now, "now")\n        key = (trace_id, span_id)',
        "new": '        _require_text(trace_id, "trace_id")\n        _require_text(span_id, "span_id")\n        _require_optional_text(parent_id, "parent_id")\n        moment = _require_number(now, "now")\n        key = (trace_id, span_id)',
    },
    {
        "label": "start_span_parent_id_not_validated",
        "description": "start_span skips validation of parent_id",
        "old": '        _require_optional_text(parent_id, "parent_id")\n        moment = _require_number(now, "now")',
        "new": '        moment = _require_number(now, "now")',
    },
    {
        "label": "end_span_unknown_silent",
        "description": "end_span returns {} instead of raising UnknownSpan",
        "old": "        if span is None:\n            raise UnknownSpan(span_id)",
        "new": "        if span is None:\n            return {}",
    },
    {
        "label": "end_span_status_unchecked",
        "description": "end_span accepts any status string",
        "old": '        if not isinstance(status, str) or status not in SPAN_STATUSES:\n            raise ValueError("status must be OK or ERROR")',
        "new": '        if False:\n            raise ValueError("status must be OK or ERROR")',
    },
    {
        "label": "end_span_now_before_allowed",
        "description": "end_span accepts now before started_at",
        "old": '        if moment < float(span["started_at"]):\n            raise ValueError("now must not precede started_at")',
        "new": '        if False:\n            raise ValueError("now must not precede started_at")',
    },
    {
        "label": "end_span_equal_now_rejected",
        "description": "end_span rejects now == started_at instead of allowing zero duration",
        "old": '        if moment < float(span["started_at"]):',
        "new": '        if moment <= float(span["started_at"]):',
    },
    {
        "label": "end_span_overwrites_on_second_call",
        "description": "end_span lets a second call overwrite the first end",
        "old": '        if span["ended_at"] is None:\n            span["ended_at"] = moment',
        "new": '        if True:\n            span["ended_at"] = moment',
    },
    {
        "label": "duration_no_round",
        "description": "end_span computes duration_ms without round(..., 3)",
        "old": '            span["duration_ms"] = round((moment - float(span["started_at"])) * 1000.0, 3)',
        "new": '            span["duration_ms"] = (moment - float(span["started_at"])) * 1000.0',
    },
    {
        "label": "duration_in_seconds",
        "description": "end_span stores duration in seconds instead of milliseconds",
        "old": '            span["duration_ms"] = round((moment - float(span["started_at"])) * 1000.0, 3)',
        "new": '            span["duration_ms"] = round(moment - float(span["started_at"]), 3)',
    },
    {
        "label": "end_span_status_always_ok",
        "description": "end_span always records status OK",
        "old": '            span["status"] = status',
        "new": '            span["status"] = "OK"',
    },
    {
        "label": "end_span_returns_internal_dict",
        "description": "end_span returns the internal span dict instead of a copy",
        "old": '            span["status"] = status\n        return dict(span)',
        "new": '            span["status"] = status\n        return span',
    },
    {
        "label": "spans_unsorted",
        "description": "spans returns insertion order instead of (started_at, span_id) order",
        "old": '        ordered = sorted(found, key=lambda s: (float(s["started_at"]), str(s["span_id"])))',
        "new": "        ordered = list(found)",
    },
    {
        "label": "spans_tie_ignores_span_id",
        "description": "spans sorts by started_at only, ignoring span_id ties",
        "old": '        ordered = sorted(found, key=lambda s: (float(s["started_at"]), str(s["span_id"])))',
        "new": '        ordered = sorted(found, key=lambda s: float(s["started_at"]))',
    },
    {
        "label": "spans_returns_internal_dicts",
        "description": "spans returns internal span dicts instead of copies",
        "old": "        return [dict(s) for s in ordered]",
        "new": "        return ordered",
    },
    {
        "label": "summary_unknown_silent",
        "description": "trace_summary returns {} instead of raising UnknownTrace",
        "old": "        if not found:\n            raise UnknownTrace(trace_id)",
        "new": "        if not found:\n            return {}",
    },
    {
        "label": "summary_span_count_only_finished",
        "description": "trace_summary counts only finished spans",
        "old": '            "span_count": len(found),',
        "new": '            "span_count": len(finished),',
    },
    {
        "label": "summary_error_count_counts_ok",
        "description": "trace_summary error_count counts OK spans instead of ERROR spans",
        "old": '            "error_count": sum(1 for s in found if s["status"] == "ERROR"),',
        "new": '            "error_count": sum(1 for s in found if s["status"] == "OK"),',
    },
    {
        "label": "summary_duration_includes_running",
        "description": "trace_summary duration includes unfinished spans",
        "old": "        finished = [s for s in found if s[\"ended_at\"] is not None]\n        duration_ms: float | None = None",
        "new": "        finished = list(found)\n        duration_ms: float | None = None",
    },
    {
        "label": "summary_duration_no_round",
        "description": "trace_summary duration_ms is not rounded to 3 decimals",
        "old": "            duration_ms = round((end - start) * 1000.0, 3)",
        "new": "            duration_ms = (end - start) * 1000.0",
    },
    {
        "label": "root_tie_ignores_span_id",
        "description": "root_span tie-break ignores span_id",
        "old": '            root = min(roots, key=lambda s: (float(s["started_at"]), str(s["span_id"])))',
        "new": '            root = min(roots, key=lambda s: float(s["started_at"]))',
    },
    {
        "label": "root_ignores_parent",
        "description": "root_span selection considers child spans too",
        "old": '        roots = [s for s in found if s["parent_id"] is None]',
        "new": "        roots = list(found)",
    },
    # --- LogCorrelator --------------------------------------------------------
    {
        "label": "log_level_unchecked",
        "description": "emit accepts any level",
        "old": "        if not isinstance(level, str) or level not in LOG_LEVELS:\n            raise InvalidLevel(level)",
        "new": "        if False:\n            raise InvalidLevel(level)",
    },
    {
        "label": "log_level_case_insensitive",
        "description": "emit upper-cases the level before validating",
        "old": "        if not isinstance(level, str) or level not in LOG_LEVELS:\n            raise InvalidLevel(level)",
        "new": "        if not isinstance(level, str) or level.upper() not in LOG_LEVELS:\n            raise InvalidLevel(level)",
    },
    {
        "label": "invalid_level_arg_stringified",
        "description": "InvalidLevel carries str(level) instead of the original value",
        "old": "            raise InvalidLevel(level)\n        if not isinstance(message, str) or not message.strip():",
        "new": "            raise InvalidLevel(str(level))\n        if not isinstance(message, str) or not message.strip():",
    },
    {
        "label": "log_message_whitespace_allowed",
        "description": "emit accepts whitespace-only messages",
        "old": '        if not isinstance(message, str) or not message.strip():\n            raise ValueError("message must be non-empty text")',
        "new": '        if not isinstance(message, str) or not message:\n            raise ValueError("message must be non-empty text")',
    },
    {
        "label": "log_message_stripped",
        "description": "emit stores message.strip() instead of the original message",
        "old": '            "level": level, "message": message, "trace_id": trace_id,',
        "new": '            "level": level, "message": message.strip(), "trace_id": trace_id,',
    },
    {
        "label": "log_record_key_now",
        "description": "emit names the timestamp key now instead of ts",
        "old": '            "span_id": span_id, "ts": ts,',
        "new": '            "span_id": span_id, "now": ts,',
    },
    {
        "label": "log_emit_returns_internal",
        "description": "emit returns the internal record dict instead of a copy",
        "old": "        self._logs.append(record)\n        return dict(record)",
        "new": "        self._logs.append(record)\n        return record",
    },
    {
        "label": "query_level_unchecked",
        "description": "query accepts an unknown level filter",
        "old": "        if level is not None and (not isinstance(level, str) or level not in LOG_LEVELS):\n            raise InvalidLevel(level)",
        "new": "        if False:\n            raise InvalidLevel(level)",
    },
    {
        "label": "query_since_exclusive",
        "description": "query treats since as exclusive",
        "old": '            if low is not None and rec["ts"] < low:',
        "new": '            if low is not None and rec["ts"] <= low:',
    },
    {
        "label": "query_until_exclusive",
        "description": "query treats until as exclusive",
        "old": '            if high is not None and rec["ts"] > high:',
        "new": '            if high is not None and rec["ts"] >= high:',
    },
    {
        "label": "query_trace_filter_removed",
        "description": "query ignores the trace_id filter",
        "old": '            if trace_id is not None and rec["trace_id"] != trace_id:\n                continue',
        "new": "            if False:\n                continue",
    },
    {
        "label": "query_sorted_by_ts",
        "description": "query returns records sorted by ts instead of emit order",
        "old": '            out.append(dict(rec))\n        return out',
        "new": '            out.append(dict(rec))\n        return sorted(out, key=lambda r: r["ts"])',
    },
    {
        "label": "query_returns_internal",
        "description": "query returns internal record dicts instead of copies",
        "old": "            out.append(dict(rec))",
        "new": "            out.append(rec)",
    },
    {
        "label": "error_rate_left_inclusive",
        "description": "error_rate window includes ts == now - window_sec",
        "old": '        in_window = [r for r in self._logs if cutoff < r["ts"] <= moment]',
        "new": '        in_window = [r for r in self._logs if cutoff <= r["ts"] <= moment]',
    },
    {
        "label": "error_rate_right_open",
        "description": "error_rate window excludes ts == now",
        "old": '        in_window = [r for r in self._logs if cutoff < r["ts"] <= moment]',
        "new": '        in_window = [r for r in self._logs if cutoff < r["ts"] < moment]',
    },
    {
        "label": "error_rate_no_round9",
        "description": "error_rate computes cutoff without round(..., 9)",
        "old": "        cutoff = round(moment - window, 9)",
        "new": "        cutoff = moment - window",
    },
    {
        "label": "error_rate_empty_returns_one",
        "description": "error_rate returns 1.0 for an empty window",
        "old": "        if not in_window:\n            return 0.0",
        "new": "        if not in_window:\n            return 1.0",
    },
    {
        "label": "error_rate_round2",
        "description": "error_rate rounds to 2 decimals instead of 4",
        "old": "        return round(errors / len(in_window), 4)",
        "new": "        return round(errors / len(in_window), 2)",
    },
    {
        "label": "error_rate_window_zero_allowed",
        "description": "error_rate accepts window_sec = 0",
        "old": '        if window <= 0:\n            raise ValueError("window_sec must be positive")',
        "new": '        if window < 0:\n            raise ValueError("window_sec must be positive")',
    },
    {
        "label": "error_rate_denominator_errors_only",
        "description": "error_rate counts only ERROR records in the window denominator",
        "old": '        in_window = [r for r in self._logs if cutoff < r["ts"] <= moment]',
        "new": '        in_window = [r for r in self._logs if cutoff < r["ts"] <= moment and r["level"] == "ERROR"]',
    },
    {
        "label": "stats_omits_unused_levels",
        "description": "stats omits levels with zero count",
        "old": '        return {lvl: sum(1 for r in self._logs if r["level"] == lvl) for lvl in LOG_LEVELS}',
        "new": '        return {lvl: sum(1 for r in self._logs if r["level"] == lvl) for lvl in LOG_LEVELS if any(r["level"] == lvl for r in self._logs)}',
    },
    {
        "label": "stats_reversed_order",
        "description": "stats returns level keys in reversed order",
        "old": '        return {lvl: sum(1 for r in self._logs if r["level"] == lvl) for lvl in LOG_LEVELS}',
        "new": '        return {lvl: sum(1 for r in self._logs if r["level"] == lvl) for lvl in reversed(LOG_LEVELS)}',
    },
    # --- AlertEvaluator -------------------------------------------------------
    {
        "label": "alert_comparator_unchecked",
        "description": "AlertEvaluator accepts any comparator",
        "old": '            if not isinstance(comparator, str) or comparator not in (">", ">="):\n                raise ValueError(f"invalid comparator for {name}")',
        "new": '            if False:\n                raise ValueError(f"invalid comparator for {name}")',
    },
    {
        "label": "alert_threshold_missing_silent",
        "description": "AlertEvaluator does not report a missing threshold as ValueError",
        "old": '            if "threshold" not in rule:\n                raise ValueError(f"threshold is required for {name}")',
        "new": '            if False:\n                raise ValueError(f"threshold is required for {name}")',
    },
    {
        "label": "alert_for_sec_negative_allowed",
        "description": "AlertEvaluator accepts a negative for_sec",
        "old": "            if for_sec < 0 or cooldown_sec < 0:",
        "new": "            if cooldown_sec < 0:",
    },
    {
        "label": "alert_cooldown_negative_allowed",
        "description": "AlertEvaluator accepts a negative cooldown_sec",
        "old": "            if for_sec < 0 or cooldown_sec < 0:",
        "new": "            if for_sec < 0:",
    },
    {
        "label": "alert_rules_not_normalized",
        "description": "AlertEvaluator.rules stores the raw input rule dict",
        "old": '            self.rules[name] = {\n                "threshold": threshold, "comparator": comparator,\n                "for_sec": for_sec, "cooldown_sec": cooldown_sec,\n            }',
        "new": "            self.rules[name] = rule",
    },
    {
        "label": "alert_for_sec_default_one",
        "description": "AlertEvaluator defaults for_sec to 1 instead of 0",
        "old": '            for_sec = _require_number(rule.get("for_sec", 0), "for_sec")',
        "new": '            for_sec = _require_number(rule.get("for_sec", 1), "for_sec")',
    },
    {
        "label": "alert_cooldown_default_one",
        "description": "AlertEvaluator defaults cooldown_sec to 1 instead of 0",
        "old": '            cooldown_sec = _require_number(rule.get("cooldown_sec", 0), "cooldown_sec")',
        "new": '            cooldown_sec = _require_number(rule.get("cooldown_sec", 1), "cooldown_sec")',
    },
    {
        "label": "evaluate_ge_used_for_gt",
        "description": "evaluate uses >= even for the strict > comparator",
        "old": '        condition = number > rule["threshold"] if rule["comparator"] == ">" else number >= rule["threshold"]',
        "new": '        condition = number >= rule["threshold"]',
    },
    {
        "label": "evaluate_gt_used_for_ge",
        "description": "evaluate uses > even for the >= comparator",
        "old": '        condition = number > rule["threshold"] if rule["comparator"] == ">" else number >= rule["threshold"]',
        "new": '        condition = number > rule["threshold"]',
    },
    {
        "label": "evaluate_pending_since_reset_each_call",
        "description": "evaluate restarts pending_since on every pending call",
        "old": '        if st["pending_since"] is None:\n            st["pending_since"] = moment',
        "new": "        if True:\n            st[\"pending_since\"] = moment",
    },
    {
        "label": "evaluate_for_boundary_strict",
        "description": "evaluate requires now - pending_since > for_sec (strict) instead of >==",
        "old": '        if round(moment - float(st["pending_since"]), 9) >= rule["for_sec"]:',
        "new": '        if round(moment - float(st["pending_since"]), 9) > rule["for_sec"]:',
    },
    {
        "label": "evaluate_for_no_round9",
        "description": "evaluate compares now - pending_since without round(..., 9)",
        "old": '        if round(moment - float(st["pending_since"]), 9) >= rule["for_sec"]:',
        "new": '        if moment - float(st["pending_since"]) >= rule["for_sec"]:',
    },
    {
        "label": "evaluate_cooldown_boundary_strict",
        "description": "evaluate suppresses when now - last_fired == cooldown_sec",
        "old": '            if st["last_fired"] is not None and round(moment - float(st["last_fired"]), 9) < rule["cooldown_sec"]:',
        "new": '            if st["last_fired"] is not None and round(moment - float(st["last_fired"]), 9) <= rule["cooldown_sec"]:',
    },
    {
        "label": "evaluate_cooldown_no_round9",
        "description": "evaluate compares now - last_fired without round(..., 9)",
        "old": '            if st["last_fired"] is not None and round(moment - float(st["last_fired"]), 9) < rule["cooldown_sec"]:',
        "new": '            if st["last_fired"] is not None and moment - float(st["last_fired"]) < rule["cooldown_sec"]:',
    },
    {
        "label": "evaluate_refire_does_not_update_last_fired",
        "description": "evaluate does not refresh last_fired when re-firing after cooldown",
        "old": '            st["last_fired"] = moment\n            return "FIRING"\n        if st["pending_since"] is None:',
        "new": '            return "FIRING"\n        if st["pending_since"] is None:',
    },
    {
        "label": "evaluate_first_fire_does_not_set_last_fired",
        "description": "evaluate does not record last_fired on the pending -> FIRING transition",
        "old": '            st["state"] = "FIRING"\n            st["last_fired"] = moment\n            return "FIRING"\n        st["state"] = "PENDING"',
        "new": '            st["state"] = "FIRING"\n            return "FIRING"\n        st["state"] = "PENDING"',
    },
    {
        "label": "evaluate_reset_keeps_pending_since",
        "description": "evaluate resets state to OK but keeps pending_since",
        "old": '            st["state"] = "OK"\n            st["pending_since"] = None\n            return "OK"',
        "new": '            st["state"] = "OK"\n            return "OK"',
    },
    {
        "label": "evaluate_reset_state_not_ok",
        "description": "evaluate clears pending_since on reset but leaves state PENDING/FIRING",
        "old": '            st["state"] = "OK"\n            st["pending_since"] = None\n            return "OK"',
        "new": '            st["pending_since"] = None\n            return "OK"',
    },
    {
        "label": "evaluate_suppressed_writes_state",
        "description": "evaluate stores SUPPRESSED as the internal state",
        "old": '                return "SUPPRESSED"',
        "new": '                st["state"] = "SUPPRESSED"\n                return "SUPPRESSED"',
    },
    {
        "label": "evaluate_unknown_alert_unchecked",
        "description": "evaluate does not raise UnknownAlert for an unregistered name",
        "old": '        if not isinstance(name, str) or name not in self.rules:\n            raise UnknownAlert(name)\n        number = _require_number(value, "value")',
        "new": '        if False:\n            raise UnknownAlert(name)\n        number = _require_number(value, "value")',
    },
    {
        "label": "evaluate_number_validation_skipped",
        "description": "evaluate coerces value/now with float() instead of validating them",
        "old": '        number = _require_number(value, "value")\n        moment = _require_number(now, "now")',
        "new": "        number = float(value)\n        moment = float(now)",
    },
    {
        "label": "state_unknown_unchecked",
        "description": "state() does not raise UnknownAlert for an unregistered name",
        "old": '    def state(self, name: str) -> str:\n        if not isinstance(name, str) or name not in self.rules:\n            raise UnknownAlert(name)\n        return str(self._state[name]["state"])',
        "new": '    def state(self, name: str) -> str:\n        return str(self._state[name]["state"])',
    },
    # --- slo_error_budget -----------------------------------------------------
    {
        "label": "slo_negative_total_allowed",
        "description": "slo_error_budget accepts a negative total_requests",
        "old": '    if total < 0:\n        raise ValueError("total_requests must be >= 0")',
        "new": '    if False:\n        raise ValueError("total_requests must be >= 0")',
    },
    {
        "label": "slo_negative_failed_allowed",
        "description": "slo_error_budget accepts a negative failed_requests",
        "old": '    if failed < 0:\n        raise ValueError("failed_requests must be >= 0")',
        "new": '    if False:\n        raise ValueError("failed_requests must be >= 0")',
    },
    {
        "label": "slo_invalid_counts_silent",
        "description": "slo_error_budget does not raise InvalidCounts when failed > total",
        "old": '    if failed > total:\n        raise InvalidCounts("failed_requests exceeds total_requests")',
        "new": '    if False:\n        raise InvalidCounts("failed_requests exceeds total_requests")',
    },
    {
        "label": "slo_invalid_counts_message",
        "description": "InvalidCounts carries a different message",
        "old": '        raise InvalidCounts("failed_requests exceeds total_requests")',
        "new": '        raise InvalidCounts("failed_requests > total_requests")',
    },
    {
        "label": "slo_target_bp_low",
        "description": "slo_error_budget accepts target_bp = 0",
        "old": "    if bp < 1 or bp > 10000:",
        "new": "    if bp < 0 or bp > 10000:",
    },
    {
        "label": "slo_target_bp_high",
        "description": "slo_error_budget accepts target_bp = 10001",
        "old": "    if bp < 1 or bp > 10000:",
        "new": "    if bp < 1 or bp > 10001:",
    },
    {
        "label": "slo_allowed_round_instead_of_floor",
        "description": "allowed_failed rounds instead of integer floor division",
        "old": "    allowed_failed = total * (10000 - bp) // 10000",
        "new": "    allowed_failed = round(total * (10000 - bp) / 10000)",
    },
    {
        "label": "slo_exhausted_strict",
        "description": "exhausted is False when remaining == 0",
        "old": "    exhausted = remaining <= 0",
        "new": "    exhausted = remaining < 0",
    },
    {
        "label": "slo_burn_zero_allowed_division",
        "description": "burn_rate divides by allowed_failed even when it is 0",
        "old": "    burn_rate = round(failed / allowed_failed, 4) if allowed_failed > 0 else None",
        "new": "    burn_rate = round(failed / allowed_failed, 4) if allowed_failed >= 0 else None",
    },
    {
        "label": "slo_burn_round2",
        "description": "burn_rate rounds to 2 decimals instead of 4",
        "old": "    burn_rate = round(failed / allowed_failed, 4) if allowed_failed > 0 else None",
        "new": "    burn_rate = round(failed / allowed_failed, 2) if allowed_failed > 0 else None",
    },
    {
        "label": "slo_achieved_round_instead_of_floor",
        "description": "achieved_bp rounds instead of integer floor division",
        "old": "    achieved_bp = (total - failed) * 10000 // total if total > 0 else 10000",
        "new": "    achieved_bp = round((total - failed) * 10000 / total) if total > 0 else 10000",
    },
    {
        "label": "slo_achieved_zero_total_zero",
        "description": "achieved_bp is 0 instead of 10000 when total_requests == 0",
        "old": "    achieved_bp = (total - failed) * 10000 // total if total > 0 else 10000",
        "new": "    achieved_bp = (total - failed) * 10000 // total if total > 0 else 0",
    },
    {
        "label": "slo_total_type_unchecked",
        "description": "total_requests skips the integer type check",
        "old": '    total = _require_int(total_requests, "total_requests")',
        "new": "    total = total_requests",
    },
    {
        "label": "slo_bp_type_unchecked",
        "description": "target_bp skips the integer type check",
        "old": '    bp = _require_int(target_bp, "target_bp")',
        "new": "    bp = target_bp",
    },
]


def _failed_tests(output: str) -> list[str]:
    names: list[str] = []
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith("FAILED "):
            head = stripped[len("FAILED "):].split(" - ", 1)[0]
            name = head.split("::")[-1].strip()
            if name and name not in names:
                names.append(name)
    return names


def main() -> int:
    workdir = Path(sys.argv[1]).resolve()
    source = (workdir / MODULE).read_text(encoding="utf-8")
    started = time.time()
    killed = 0
    results: list[dict[str, object]] = []
    for mutant in MUTANTS:
        label = mutant["label"]
        old = mutant["old"]
        new = mutant["new"]
        occurrences = source.count(old)
        if occurrences != 1:
            results.append({"label": label, "description": mutant["description"], "module": MODULE,
                            "status": "invalid", "reason": f"pattern occurrences={occurrences}",
                            "returncode": None, "failed_tests": []})
            continue
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "work"
            shutil.copytree(workdir, copy)
            (copy / MODULE).write_text(source.replace(old, new, 1), encoding="utf-8")
            env = dict(os.environ)
            env["HARBOR_WORKDIR"] = str(copy)
            env["HARBOR_GATE_RUN"] = "1"
            env["HARBOR_MUTATION_RUN"] = "1"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "tests/test_outputs.py", "-q", "--tb=no", "-rf",
                 "-p", "no:cacheprovider"],
                cwd=TASK_ROOT, env=env, capture_output=True, text=True,
            )
            is_killed = proc.returncode != 0
            failed = _failed_tests(proc.stdout + "\n" + proc.stderr)
            if is_killed and not failed:
                failed = ["<collection or import error>"]
            killed += int(is_killed)
            results.append({
                "label": label, "description": mutant["description"], "module": MODULE,
                "status": "killed" if is_killed else "survived",
                "returncode": proc.returncode, "failed_tests": failed[:12],
            })
    total = len(MUTANTS)
    report = {
        "task_id": "17322",
        "python": platform.python_version(),
        "generated_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_sec": round(time.time() - started, 1),
        "mutants": total,
        "killed": killed,
        "kill_rate": round(killed / total, 3) if total else 0.0,
        "results": results,
    }
    out = TASK_ROOT / "docs" / "mutation_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    invalid = [r["label"] for r in results if r["status"] == "invalid"]
    survived = [r["label"] for r in results if r["status"] == "survived"]
    print(json.dumps({"mutants": total, "killed": killed, "kill_rate": report["kill_rate"],
                      "invalid": invalid, "survived": survived}, ensure_ascii=False))
    return 0 if killed == total and total >= 50 and not invalid else 1


if __name__ == "__main__":
    sys.exit(main())

"""Grading tests for Harbor task #17322 (游戏后端 · 可观测性建设)."""
from __future__ import annotations

import ast
import hashlib
import importlib
import inspect
import json
import os
import socket
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

TASK_ROOT = Path(__file__).resolve().parents[1]
WORKDIR = Path(os.environ.get("HARBOR_WORKDIR", TASK_ROOT / "solution")).resolve()
if str(WORKDIR) not in sys.path:
    sys.path.insert(0, str(WORKDIR))

go: Any = importlib.import_module("app.game_observability")

REQUIRED_FILES = (
    "task.yaml", "instruction.md", "milestones.json", "README.md", "pyproject.toml", "LICENSE",
    "starter/app/__init__.py", "starter/app/game_observability.py",
    "solution/solve.sh", "solution/app/__init__.py", "solution/app/game_observability.py",
    "tests/test_outputs.py", "scripts/run.sh", "scripts/validate_structure.py",
    "scripts/mutation_check.py", "scripts/run_milestones.py",
    "environment/README.md", "environment/requirements-dev.txt", "environment/check_env.py",
    "docs/SOURCES.md", "docs/PROVENANCE.md", "docs/audit_record.json", "docs/mutation_report.json",
    "docs/run-telemetry.jsonl", "docs/test-results.txt", "docs/dag.md",
    "docs/model-trial.md", "docs/anti-cheat-audit.md",
    ".github/workflows/ci.yml", ".gitignore",
)
TELEMETRY_FIELDS = ("milestone_id", "timestamp", "started_at", "finished_at",
                    "wait_ms", "tokens_in", "tokens_out", "agent_turns")
PUBLIC_SYMBOLS = (
    "DEFAULT_BUCKETS", "LOG_LEVELS", "SPAN_STATUSES",
    "DuplicateSpan", "UnknownParent", "UnknownSpan", "UnknownTrace", "InvalidLevel",
    "UnknownAlert", "InvalidCounts",
    "MetricRegistry", "Tracer", "LogCorrelator", "AlertEvaluator", "slo_error_budget",
    "inc", "set_gauge", "observe", "histogram_stats", "snapshot", "prometheus_text",
    "should_sample", "start_span", "end_span", "spans", "trace_summary",
    "emit", "query", "error_rate", "stats", "evaluate", "state",
    "max_spans", "sample_rate", "labels", "buckets", "value_ms", "trace_id", "span_id",
    "parent_id", "started_at", "ended_at", "duration_ms", "root_span", "error_count",
    "span_count", "window_sec", "for_sec", "cooldown_sec", "pending_since", "last_fired",
    "threshold", "comparator", "SUPPRESSED", "PENDING", "FIRING",
    "total_requests", "failed_requests", "target_bp", "allowed_failed", "remaining",
    "exhausted", "burn_rate", "achieved_bp", "HARBOR_WORKDIR",
    "max_spans: int = 1000", "sample_rate: float = 1.0", "value: float = 1",
    "buckets: tuple[float, ...] = DEFAULT_BUCKETS", "status: str = \"OK\"", "now: float = 0.0",
)
PUBLIC_PHRASES = (
    "Python 3.12", "纯内存", "无网络", "DDL 不适用", "math.isfinite", "strip()",
    "四舍五入到 9 位小数", "sha256", "大端", "前 8 字节", "int.from_bytes",
    "含等号", "左开右闭", "副本", "逐字", "确定性", "转义", "le=+Inf",
    "prometheus_text", "round(now - window_sec, 9)",
)
FORBIDDEN_IMPORTS = {"socket", "urllib", "http", "requests", "httpx", "ftplib", "smtplib", "sqlite3",
                     "os", "io", "pathlib"}
NON_DETERMINISTIC_IMPORTS = {"time", "datetime", "random", "secrets", "uuid"}
FIXTURE_LITERALS = (
    "hits", "tick_ms", "players_online", "tick_p95", "shard", "route",
    "trace-0", "trace-4", "ghost", "nope", "s1", "s2", "s3", "t1", "t2", "queue",
)
GATE_RUN = os.environ.get("HARBOR_GATE_RUN") == "1"
BOOTSTRAP = os.environ.get("HARBOR_TELEMETRY_BOOTSTRAP") == "1"
MUTATION_RUN = os.environ.get("HARBOR_MUTATION_RUN") == "1"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("network is disabled for this Harbor task")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def _bucket(trace_id: str) -> int:
    digest = hashlib.sha256(trace_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % 10000


# -- package-level checks (AC1 / AC3 / AC4 / AC5 / AC6) ----------------------
def test_task_yaml_and_layout() -> None:
    meta = yaml.safe_load((TASK_ROOT / "task.yaml").read_text(encoding="utf-8"))
    assert meta["format"] == "harbor"
    assert str(meta["id"]) == "17322"
    assert meta["runtime"]["database"] == "none"
    assert meta["runtime"]["network"] == "none"
    assert meta["grading"]["reference_must_pass"] is True
    assert meta["grading"]["empty_must_fail"] is True
    assert meta["grading"]["min_kill_rate"] == 1.0
    for rel in REQUIRED_FILES:
        if (GATE_RUN or BOOTSTRAP) and rel in ("docs/test-results.txt", "docs/mutation_report.json",
                                               "docs/run-telemetry.jsonl"):
            continue
        assert (TASK_ROOT / rel).exists(), rel
    assert (os.stat(TASK_ROOT / "scripts" / "run.sh").st_mode & 0o777) == 0o755
    assert os.access(TASK_ROOT / "solution" / "solve.sh", os.X_OK)
    assert len((TASK_ROOT / "instruction.md").read_text(encoding="utf-8")) >= 300
    assert (TASK_ROOT / "environment" / "README.md").read_text(encoding="utf-8").strip()


def test_milestones_dag() -> None:
    ms = json.loads((TASK_ROOT / "milestones.json").read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in ms["milestones"]}
    assert len(nodes) >= 5
    assert {"M1", "M6"} <= set(nodes)
    assert ms["task_id"] == "17322"
    for node in nodes.values():
        assert node["checkpoint"] and node["check"]
        assert all(dep in nodes for dep in node["depends_on"])
    derived_edges = {(dep, k) for k, v in nodes.items() for dep in v["depends_on"]}
    explicit_edges = {(e["from"], e["to"]) for e in ms["edges"]}
    assert explicit_edges == derived_edges, "edges must match depends_on"
    indeg = {k: len(v["depends_on"]) for k, v in nodes.items()}
    children: dict[str, list[str]] = {k: [] for k in nodes}
    for k, v in nodes.items():
        for dep in v["depends_on"]:
            children[dep].append(k)
    stack = [k for k, d in indeg.items() if d == 0]
    visited = 0
    while stack:
        cur = stack.pop()
        visited += 1
        for nxt in children[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                stack.append(nxt)
    assert visited == len(nodes)
    fields = " ".join(ms["telemetry"]["fields"]).lower()
    for need in ("milestone_id", "timestamp", "started_at", "finished_at", "wait_ms", "token"):
        assert need in fields, need
    assert ms["telemetry"]["log_path"] == "docs/run-telemetry.jsonl"


def test_telemetry_records() -> None:
    ms = json.loads((TASK_ROOT / "milestones.json").read_text(encoding="utf-8"))
    telemetry_path = TASK_ROOT / "docs" / "run-telemetry.jsonl"
    if (GATE_RUN or BOOTSTRAP) and not telemetry_path.exists():
        return
    lines = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    ids = {m["id"] for m in ms["milestones"]}
    if not GATE_RUN and not BOOTSTRAP:
        assert len(lines) == len(ids)
        assert {row["milestone_id"] for row in lines} == ids
    for row in lines:
        for field in TELEMETRY_FIELDS:
            assert field in row, field
        for field in ("tokens_in", "tokens_out", "agent_turns"):
            assert isinstance(row[field], int) and row[field] >= 0
        assert isinstance(row["wait_ms"], int) and row["wait_ms"] >= 0
        assert datetime.fromisoformat(str(row["started_at"]).replace("Z", "+00:00"))
        assert datetime.fromisoformat(str(row["finished_at"]).replace("Z", "+00:00"))
        assert datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
        assert isinstance(row.get("exit_code"), int)


def test_mutation_report() -> None:
    if MUTATION_RUN:
        return
    report = json.loads((TASK_ROOT / "docs" / "mutation_report.json").read_text(encoding="utf-8"))
    assert report["task_id"] == "17322"
    assert report["mutants"] >= 50
    assert report["killed"] == report["mutants"] and report["kill_rate"] == 1.0
    assert all(r["status"] == "killed" for r in report["results"])
    assert len({r["label"] for r in report["results"]}) == report["mutants"]
    assert all(r.get("description") and r.get("module") for r in report["results"])
    assert all(r.get("failed_tests") for r in report["results"])
    assert report.get("python", "").startswith("3.12")


def test_audit_record_schema() -> None:
    audit = json.loads((TASK_ROOT / "docs" / "audit_record.json").read_text(encoding="utf-8"))
    assert audit["task_id"] == "17322"
    trial = audit["model_trial"]
    assert trial["status"] == "completed"
    assert trial["result"] == "passed"
    assert trial["run_at"]
    assert trial["duration_sec"] > 0
    assert trial["tokens_in"] > 0 and trial["tokens_out"] > 0
    assert "passed" in trial["pytest"]
    assert trial.get("notes")
    anti = audit["anti_cheat"]
    assert anti["status"] == "passed"
    assert len(anti["checks"]) >= 5
    assert all(c["result"] == "pass" and c["method"] and c["evidence"] for c in anti["checks"])


def test_sources_license() -> None:
    text = (TASK_ROOT / "docs" / "SOURCES.md").read_text(encoding="utf-8")
    for kw in ("原创", "AI 训练", "授权", "许可", "不含任何真实生产数据"):
        assert kw in text, kw
    for stale in ("患者", "租户", "SQLite"):
        assert stale not in text, stale
    lic = (TASK_ROOT / "LICENSE").read_text(encoding="utf-8")
    for kw in ("AI", "training", "evaluation", "modify", "redistribute"):
        assert kw.lower() in lic.lower(), kw
    prov = (TASK_ROOT / "docs" / "PROVENANCE.md").read_text(encoding="utf-8")
    assert "17322" in prov and "原创" in prov
    for item in ("| 1 |", "| 2 |", "| 3 |", "| 4 |", "| 5 |", "| 6 |", "| 7 |", "| 8 |",
                 "| 9 |", "| 10 |", "| 11 |", "| 12 |"):
        assert item in prov, item


def test_instruction_documents_public_api() -> None:
    text = (TASK_ROOT / "instruction.md").read_text(encoding="utf-8")
    for sym in PUBLIC_SYMBOLS:
        assert sym in text, sym
    for phrase in PUBLIC_PHRASES:
        assert phrase in text, phrase


def test_environment_manifest() -> None:
    readme = (TASK_ROOT / "environment" / "README.md").read_text(encoding="utf-8")
    req = (TASK_ROOT / "environment" / "requirements-dev.txt").read_text(encoding="utf-8")
    for kw in ("3.12", "无网络", "no network"):
        assert kw in readme, kw
    for pkg in ("pytest", "ruff", "mypy", "PyYAML"):
        assert pkg.lower() in req.lower(), pkg
    ci = (TASK_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripts/run.sh" in ci and "3.12" in ci and "run_milestones.py" in ci


def test_no_network_dependencies() -> None:
    modules = [p for p in (WORKDIR / "app").glob("*.py") if p.name != "__init__.py"]
    assert len(modules) >= 1
    for mod in modules:
        imports = _imports(mod)
        assert not imports & FORBIDDEN_IMPORTS, mod.name
        assert not imports & NON_DETERMINISTIC_IMPORTS, mod.name
        text = mod.read_text(encoding="utf-8")
        assert "tests" not in text, mod.name
        assert "HARBOR_WORKDIR" not in text, mod.name


def test_starter_is_stub() -> None:
    stub = (TASK_ROOT / "starter" / "app" / "game_observability.py").read_text(encoding="utf-8")
    assert "NotImplementedError" in stub and len(stub) < 300
    for sym in ("def inc", "def observe", "class MetricRegistry", "class Tracer", "def slo_error_budget"):
        assert sym not in stub


def test_test_results_artifact() -> None:
    if GATE_RUN or BOOTSTRAP:
        return
    text = (TASK_ROOT / "docs" / "test-results.txt").read_text(encoding="utf-8")
    assert "ALL GATES PASSED" in text
    assert "passed" in text
    assert "/workspace" not in text and "bounty-work" not in text
    assert "FAIL:" not in text


def test_reference_module_safety() -> None:
    path = TASK_ROOT / "solution" / "app" / "game_observability.py"
    text = path.read_text(encoding="utf-8")
    for literal in FIXTURE_LITERALS:
        assert literal not in text, literal
    for marker in ("ghp_", "github_pat_", "AKIA", "-----BEGIN", "PRIVATE KEY"):
        assert marker not in text, marker
    assert "isinstance(value, bool)" in text
    assert "math.isfinite" in text
    assert "hashlib.sha256" in text
    assert "round(" in text
    assert "int.from_bytes" in text
    assert "dict(span)" in text
    assert "DuplicateSpan" in text and "UnknownParent" in text


# -- constants, exceptions, signatures, defaults ------------------------------
def test_metrics_constants_signatures_and_defaults() -> None:
    assert go.DEFAULT_BUCKETS == (5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)
    assert isinstance(go.DEFAULT_BUCKETS, tuple) and all(isinstance(b, float) for b in go.DEFAULT_BUCKETS)
    assert go.LOG_LEVELS == ("DEBUG", "INFO", "WARN", "ERROR")
    assert go.SPAN_STATUSES == ("OK", "ERROR")
    assert inspect.signature(go.MetricRegistry.inc).parameters["value"].default == 1
    assert inspect.signature(go.MetricRegistry.inc).parameters["labels"].default is None
    assert inspect.signature(go.MetricRegistry.observe).parameters["buckets"].default == go.DEFAULT_BUCKETS
    assert inspect.signature(go.MetricRegistry.set_gauge).parameters["labels"].default is None
    assert list(inspect.signature(go.MetricRegistry.set_gauge).parameters) == ["self", "name", "value", "labels"]
    assert inspect.signature(go.Tracer).parameters["max_spans"].default == 1000
    assert inspect.signature(go.Tracer).parameters["sample_rate"].default == 1.0
    assert inspect.signature(go.Tracer.end_span).parameters["status"].default == "OK"
    assert inspect.signature(go.LogCorrelator.emit).parameters["now"].default == 0.0
    for pname in ("level", "trace_id", "since", "until"):
        assert inspect.signature(go.LogCorrelator.query).parameters[pname].default is None
    assert list(inspect.signature(go.slo_error_budget).parameters) == [
        "total_requests", "failed_requests", "target_bp"]
    for exc_name in ("DuplicateSpan", "UnknownParent", "UnknownSpan", "UnknownTrace",
                     "InvalidLevel", "UnknownAlert", "InvalidCounts"):
        exc = getattr(go, exc_name)
        assert exc.__bases__ == (Exception,), exc_name
        assert not issubclass(exc, ValueError), exc_name


# -- metrics -----------------------------------------------------------------
def test_metrics_counter_accumulation_and_labels_canonicalisation() -> None:
    reg = go.MetricRegistry()
    assert reg.inc("hits", {"route": "match"}, 2) == 2.0
    assert reg.inc("hits", {"route": "match"}, 1) == 3.0
    assert reg.inc("hits", {"route": "match"}, 0) == 3.0
    # insertion order of label keys must not matter
    assert reg.inc("hits", {"b": "2", "a": "1"}) == 1.0
    assert reg.inc("hits", {"a": "1", "b": "2"}) == 2.0
    assert reg.inc("hits", {"route": "queue"}) == 1.0
    assert reg.inc("plain") == 1.0
    assert reg.inc("empty_value", {"zone": ""}) == 1.0
    snap = reg.snapshot()
    pairs = {(c["name"], tuple(sorted(c["labels"].items()))): c["value"] for c in snap["counters"]}
    assert pairs[("hits", (("route", "match"),))] == 3.0
    assert pairs[("hits", (("a", "1"), ("b", "2")))] == 2.0
    assert pairs[("hits", (("route", "queue"),))] == 1.0
    assert pairs[("plain", ())] == 1.0
    assert pairs[("empty_value", (("zone", ""),))] == 1.0
    assert isinstance(snap["counters"][0]["value"], float)


def test_metrics_counter_validation_and_no_state_change() -> None:
    reg = go.MetricRegistry()
    reg.inc("hits", {"route": "match"}, 5)
    for bad_name in ("", "   ", "1bad", "a-b", "a b", "héllo", 123, None):
        with pytest.raises(ValueError):
            reg.inc(bad_name, value=1)
    for bad_labels in ([("a", "b")], "route=match", {"1bad": "x"}, {"a-b": "x"}, {"": "x"},
                       {"a": 1}, {"a": None}, {"a": True}, {1: "x"}):
        with pytest.raises(ValueError):
            reg.inc("hits", bad_labels, 1)
    for bad_value in (-1, -0.0001, float("nan"), float("inf"), float("-inf"), True, False, "5", None):
        with pytest.raises(ValueError):
            reg.inc("hits", {"route": "match"}, bad_value)
    # none of the failed calls changed or added any series
    assert reg.snapshot()["counters"] == [{"name": "hits", "labels": {"route": "match"}, "value": 5.0}]
    # a failed validation must not bind the metric name to a kind
    with pytest.raises(ValueError):
        reg.inc("fresh", value=-1)
    reg.set_gauge("fresh", 1)
    assert reg.snapshot()["gauges"] == [{"name": "fresh", "labels": {}, "value": 1.0}]


def test_metrics_gauge_overwrite_and_validation() -> None:
    reg = go.MetricRegistry()
    assert reg.set_gauge("players_online", 42) is None
    reg.set_gauge("players_online", 41.5)
    assert reg.snapshot()["gauges"] == [{"name": "players_online", "labels": {}, "value": 41.5}]
    reg.set_gauge("temp", -0.5, {"zone": "north"})
    reg.set_gauge("temp", 0, {"zone": "south"})
    snap = reg.snapshot()
    assert snap["gauges"][1] == {"name": "temp", "labels": {"zone": "north"}, "value": -0.5}
    assert snap["gauges"][2] == {"name": "temp", "labels": {"zone": "south"}, "value": 0.0}
    for bad in (float("nan"), float("inf"), float("-inf"), True, "1", None):
        with pytest.raises(ValueError):
            reg.set_gauge("players_online", bad)
        with pytest.raises(ValueError):
            reg.set_gauge("players_online", 1, {"bad-key": "x"})
    assert reg.snapshot()["gauges"][0]["value"] == 41.5


def test_metrics_type_conflict_binding() -> None:
    reg = go.MetricRegistry()
    reg.inc("m", value=1)
    with pytest.raises(ValueError):
        reg.set_gauge("m", 1)
    with pytest.raises(ValueError):
        reg.observe("m", 1)
    reg.set_gauge("g", 1)
    with pytest.raises(ValueError):
        reg.inc("g")
    reg.observe("h", 1)
    with pytest.raises(ValueError):
        reg.inc("h")
    with pytest.raises(ValueError):
        reg.set_gauge("h", 1)
    snap = reg.snapshot()
    assert [c["name"] for c in snap["counters"]] == ["m"]
    assert [g["name"] for g in snap["gauges"]] == ["g"]
    assert [h["name"] for h in snap["histograms"]] == ["h"]
    # histogram_stats on a counter name is a plain empty lookup, not an error
    assert reg.histogram_stats("m") == {"count": 0, "sum": 0.0, "buckets": []}


def test_metrics_observe_bucket_boundaries_inclusive() -> None:
    reg = go.MetricRegistry()
    reg.observe("tick_ms", 25.0, {"shard": "s1"})
    reg.observe("tick_ms", 25.01, {"shard": "s1"})
    reg.observe("tick_ms", 2000.0, {"shard": "s1"})
    stats = reg.histogram_stats("tick_ms", {"shard": "s1"})
    assert stats["count"] == 3 and stats["sum"] == 2050.01
    by_le = {b["le"]: b["count"] for b in stats["buckets"]}
    assert by_le[5.0] == 0 and by_le[10.0] == 0 and by_le[25.0] == 1 and by_le[50.0] == 2
    assert by_le[1000.0] == 2 and by_le["+Inf"] == 3
    assert list(by_le)[-1] == "+Inf" and isinstance(by_le["+Inf"], int)
    # inclusive upper bounds and zero value
    r2 = go.MetricRegistry()
    for v in (0.0, 5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 1000.01):
        r2.observe("lat", v)
    b2 = {b["le"]: b["count"] for b in r2.histogram_stats("lat")["buckets"]}
    assert [b2[5.0], b2[10.0], b2[25.0], b2[50.0], b2[100.0], b2[250.0], b2[500.0], b2[1000.0], b2["+Inf"]] == [
        2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert abs(r2.histogram_stats("lat")["sum"] - 2940.01) < 1e-9


def test_metrics_observe_validation_and_buckets_mismatch() -> None:
    reg = go.MetricRegistry()
    for bad_value in (-1, -0.1, float("nan"), float("inf"), True, "1", None):
        with pytest.raises(ValueError):
            reg.observe("tick_ms", bad_value)
    for bad_buckets in ((), [], (10, 5), (5, 5, 10), (0, 5), (-1, 5), (5, float("nan")),
                        (5, float("inf")), (True, 10), "5,10", 5, None):
        with pytest.raises(ValueError):
            reg.observe("tick_ms", 1, buckets=bad_buckets)
    assert reg.snapshot()["histograms"] == []
    # list and tuple layouts that describe the same buckets are equivalent
    reg.observe("lat", 2.5, buckets=[2.5, 7.5])
    reg.observe("lat", 7.5, buckets=(2.5, 7.5))
    reg.observe("lat", 7.51, buckets=(2.5, 7.5))
    stats = reg.histogram_stats("lat")
    assert [(b["le"], b["count"]) for b in stats["buckets"]] == [(2.5, 1), (7.5, 2), ("+Inf", 3)]
    with pytest.raises(ValueError):
        reg.observe("lat", 1.0, buckets=(2.5, 8.0))
    assert reg.histogram_stats("lat")["count"] == 3
    with pytest.raises(ValueError):
        reg.observe("lat", 1.0, buckets=(2.5, 7.5, 10.0))
    text = reg.prometheus_text()
    assert "lat_bucket{le=2.5} 1" in text
    assert "lat_bucket{le=7.5} 2" in text
    assert "lat_bucket{le=+Inf} 3" in text


def test_metrics_histogram_stats_unknown_and_isolation() -> None:
    reg = go.MetricRegistry()
    assert reg.histogram_stats("tick_ms") == {"count": 0, "sum": 0.0, "buckets": []}
    with pytest.raises(ValueError):
        reg.histogram_stats("bad name")
    with pytest.raises(ValueError):
        reg.histogram_stats("tick_ms", {"1bad": "x"})
    reg.observe("h", 0.1)
    reg.observe("h", 0.2)
    reg.observe("h", 5.0, {"shard": "s1"})
    stats = reg.histogram_stats("h")
    assert stats["count"] == 2 and stats["sum"] == 0.30000000000000004
    assert reg.histogram_stats("h", {"shard": "s1"})["count"] == 1
    stats["buckets"].clear()
    stats["count"] = 99
    assert reg.histogram_stats("h")["count"] == 2
    assert len(reg.histogram_stats("h")["buckets"]) == 9
    text = reg.prometheus_text()
    assert "h_sum 0.3\n" in text
    assert "h_sum{shard=\"s1\"} 5\n" in text


def test_metrics_snapshot_sorted_and_isolated() -> None:
    reg = go.MetricRegistry()
    reg.set_gauge("omega", 1)
    reg.set_gauge("delta", 2)
    reg.inc("beta", {"k": "v"}, 2)
    reg.inc("beta", None, 1)
    reg.inc("alpha", {"b": "2", "a": "1"}, 1)
    reg.observe("mid", 4.0, {"k": "v"})
    reg.observe("mid", 3.0)
    snap = reg.snapshot()
    assert [c["name"] for c in snap["counters"]] == ["alpha", "beta", "beta"]
    assert snap["counters"][0] == {"name": "alpha", "labels": {"a": "1", "b": "2"}, "value": 1.0}
    assert snap["counters"][1] == {"name": "beta", "labels": {}, "value": 1.0}
    assert snap["counters"][2] == {"name": "beta", "labels": {"k": "v"}, "value": 2.0}
    assert [g["name"] for g in snap["gauges"]] == ["delta", "omega"]
    assert snap["gauges"][0] == {"name": "delta", "labels": {}, "value": 2.0}
    assert [h["labels"] for h in snap["histograms"]] == [{}, {"k": "v"}]
    assert set(snap["histograms"][0]) == {"name", "labels", "count", "sum", "buckets"}
    assert list(snap) == ["counters", "gauges", "histograms"]
    snap["counters"][0]["labels"]["a"] = "mutated"
    snap["gauges"][0]["value"] = 999.0
    snap["histograms"][0]["buckets"].append({"le": "junk", "count": 0})
    fresh = reg.snapshot()
    assert fresh["counters"][0]["labels"]["a"] == "1"
    assert fresh["gauges"][0]["value"] == 2.0
    assert len(fresh["histograms"][0]["buckets"]) == 9


def test_metrics_prometheus_text_format() -> None:
    assert go.MetricRegistry().prometheus_text() == ""
    reg = go.MetricRegistry()
    reg.inc("hits", {"route": "match"}, 2)
    reg.inc("hits", {"route": "match"}, 1)
    reg.set_gauge("players_online", 42)
    reg.observe("tick_ms", 25.0, {"shard": "s1"})
    reg.observe("tick_ms", 25.01, {"shard": "s1"})
    reg.observe("tick_ms", 2000.0, {"shard": "s1"})
    expected = (
        'hits{route="match"} 3\n'
        "players_online 42\n"
        'tick_ms_bucket{shard="s1",le=5} 0\n'
        'tick_ms_bucket{shard="s1",le=10} 0\n'
        'tick_ms_bucket{shard="s1",le=25} 1\n'
        'tick_ms_bucket{shard="s1",le=50} 2\n'
        'tick_ms_bucket{shard="s1",le=100} 2\n'
        'tick_ms_bucket{shard="s1",le=250} 2\n'
        'tick_ms_bucket{shard="s1",le=500} 2\n'
        'tick_ms_bucket{shard="s1",le=1000} 2\n'
        'tick_ms_bucket{shard="s1",le=+Inf} 3\n'
        'tick_ms_sum{shard="s1"} 2050.01\n'
        'tick_ms_count{shard="s1"} 3\n'
    )
    assert reg.prometheus_text() == expected
    assert reg.prometheus_text() == expected
    # escaping of backslash, double quote and newline in label values
    esc = go.MetricRegistry()
    esc.inc("esc", {'q': 'a"b\\c\nd'}, 1)
    assert esc.prometheus_text() == 'esc{q="a\\"b\\\\c\\nd"} 1\n'
    # histogram without labels still emits a braces block that only holds le
    plain = go.MetricRegistry()
    plain.observe("h", 1.0)
    assert "h_bucket{le=5} 1\n" in plain.prometheus_text()
    assert "h_count 1\n" in plain.prometheus_text()


def test_metrics_prometheus_text_sort_and_fmt() -> None:
    reg = go.MetricRegistry()
    reg.inc("b", value=1)
    reg.inc("a", {"k": "v"}, 0.1)
    reg.inc("a", {"k": "v"}, 0.2)
    reg.inc("a", value=1e-05)
    reg.set_gauge("temp", -0.5)
    reg.set_gauge("zero", -0.0)
    reg.set_gauge("negint", -5)
    reg.observe("m", 0.1)
    reg.observe("m", 0.2)
    lines = reg.prometheus_text().splitlines()
    assert lines[:3] == ["a 1e-05", 'a{k="v"} 0.3', "b 1"]
    assert lines[3:6] == ["negint -5", "temp -0.5", "zero 0"]
    assert lines[6] == "m_bucket{le=5} 2"
    assert lines[-2:] == ["m_sum 0.3", "m_count 2"]
    # two label sets on one histogram sort by label tuple: {} first
    reg2 = go.MetricRegistry()
    reg2.observe("h", 1.0, {"z": "9"})
    reg2.observe("h", 1.0)
    text = reg2.prometheus_text()
    assert text.index("h_bucket{le=5} 1") < text.index('h_bucket{z="9",le=5} 1')


# -- tracer ------------------------------------------------------------------
def test_tracer_constructor_validation() -> None:
    for bad in (0, -1, True, False, 2.5, "10", None):
        with pytest.raises(ValueError):
            go.Tracer(max_spans=bad)
    for bad_rate in (0, 0.0, -0.001, 1.0001, float("nan"), float("inf"), float("-inf"), True, "1", None):
        with pytest.raises(ValueError):
            go.Tracer(sample_rate=bad_rate)
    default = go.Tracer()
    assert default.max_spans == 1000 and isinstance(default.max_spans, int)
    assert default.sample_rate == 1.0 and isinstance(default.sample_rate, float)
    custom = go.Tracer(max_spans=1, sample_rate=0.25)
    assert custom.max_spans == 1 and custom.sample_rate == 0.25


def test_tracer_should_sample_deterministic() -> None:
    tr = go.Tracer(sample_rate=0.5)
    expected = {"trace-0": True, "trace-4": False, "a": True, "b": False, "t1": True, "t2": True}
    for tid, want in expected.items():
        assert tr.should_sample(tid) is want, tid
    for rate in (1.0, 0.5, 0.25, 0.9, 0.0001, 0.12346):
        tracer = go.Tracer(sample_rate=rate)
        threshold = round(rate * 10000)
        for i in range(50):
            tid = f"trace-{i}"
            assert tracer.should_sample(tid) is (_bucket(tid) < threshold)
    assert go.Tracer(sample_rate=1.0).should_sample("anything") is True
    # exact boundary: bucket == round(rate*10000) is NOT sampled (strict <)
    assert _bucket("trace-9849") == 5000
    assert go.Tracer(sample_rate=0.5).should_sample("trace-9849") is False
    # Python round() (not int()) sets the threshold: 0.12346*10000 = 1234.6 -> 1235
    assert go.Tracer(sample_rate=0.12346).should_sample("trace-14") is True
    tiny = go.Tracer(sample_rate=0.00001)
    assert not any(tiny.should_sample(f"trace-{i}") for i in range(200))
    decisions = [tr.should_sample(f"trace-{i}") for i in range(200)]
    assert decisions == [tr.should_sample(f"trace-{i}") for i in range(200)]
    assert 60 <= sum(decisions) <= 140
    for bad in ("", "  ", None, 5):
        with pytest.raises(ValueError):
            tr.should_sample(bad)


def test_tracer_start_span_validation_and_order() -> None:
    tr = go.Tracer()
    span = tr.start_span("t1", "root", None, "match", 100)
    assert set(span) == {"trace_id", "span_id", "parent_id", "name",
                         "started_at", "ended_at", "duration_ms", "status"}
    assert span["started_at"] == 100.0 and isinstance(span["started_at"], float)
    assert span["ended_at"] is None and span["duration_ms"] is None and span["status"] is None
    span["started_at"] = 999.0
    span["span_id"] = "hacked"
    assert tr.spans("t1")[0]["started_at"] == 100.0 and tr.spans("t1")[0]["span_id"] == "root"
    with pytest.raises(go.DuplicateSpan) as excinfo:
        tr.start_span("t1", "root", None, "match", 101.0)
    assert excinfo.value.args == ("root",)
    with pytest.raises(go.UnknownParent) as excinfo:
        tr.start_span("t1", "x", "ghost", "tick", 101.0)
    assert excinfo.value.args == ("ghost",)
    # parent in another trace does not count
    tr.start_span("t2", "r2", None, "match", 100.0)
    with pytest.raises(go.UnknownParent):
        tr.start_span("t1", "y", "r2", "tick", 101.0)
    # duplicate is checked before parent existence
    with pytest.raises(go.DuplicateSpan):
        tr.start_span("t1", "root", "ghost", "match", 101.0)
    # argument validation happens before duplicate
    with pytest.raises(ValueError):
        tr.start_span("t1", "root", None, "  ", 101.0)
    for args in (("", "s", None, "n", 1.0), ("t", "", None, "n", 1.0), ("t", "s", "", "n", 1.0),
                 ("t", "s", None, "", 1.0), ("t", "s", None, "n", float("nan")),
                 ("t", "s", None, "n", float("inf")), ("t", "s", None, "n", True),
                 ("t", "s", None, "n", "1")):
        with pytest.raises(ValueError):
            tr.start_span(*args)
    # ended parent cannot accept children
    tr.end_span("t1", "root", 105.0)
    with pytest.raises(go.UnknownParent) as excinfo:
        tr.start_span("t1", "child", "root", "tick", 106.0)
    assert excinfo.value.args == ("root",)
    # failed calls never added spans
    assert len(tr.spans("t1")) == 1
    assert [s["span_id"] for s in tr.spans("t2")] == ["r2"]


def test_tracer_eviction_fifo_and_parent_rules() -> None:
    tr = go.Tracer(max_spans=2)
    tr.start_span("t", "a", None, "a", 10.0)
    tr.start_span("t", "b", None, "b", 5.0)
    tr.start_span("t", "c", None, "c", 1.0)
    # "a" was inserted first even though its started_at is not the smallest
    assert [s["span_id"] for s in tr.spans("t")] == ["c", "b"]
    with pytest.raises(go.UnknownSpan) as excinfo:
        tr.end_span("t", "a", 11.0)
    assert excinfo.value.args == ("a",)
    # an evicted id can be created again
    tr.start_span("t", "a", None, "a", 12.0)
    assert [s["span_id"] for s in tr.spans("t")] == ["c", "a"]
    # FIFO by insertion, not by started_at: inserting x@1, y@10, z@5 evicts x (not y)
    fifo = go.Tracer(max_spans=2)
    fifo.start_span("f", "x", None, "n", 1.0)
    fifo.start_span("f", "y", None, "n", 10.0)
    fifo.start_span("f", "z", None, "n", 5.0)
    assert [s["span_id"] for s in fifo.spans("f")] == ["z", "y"]
    # parent check runs before eviction: c is evicted, d (child of b) is accepted, e (child of b) evicts b? no
    tr2 = go.Tracer(max_spans=2)
    tr2.start_span("q", "a", None, "a", 10.0)
    tr2.start_span("q", "b", "a", "b", 11.0)
    tr2.start_span("q", "c", "a", "c", 12.0)  # parent a exists when checked, then a is evicted
    assert [s["span_id"] for s in tr2.spans("q")] == ["b", "c"]
    with pytest.raises(go.UnknownParent):
        tr2.start_span("q", "d", "a", "d", 13.0)
    assert tr2.spans("q")[0]["parent_id"] == "a"


def test_tracer_end_span_boundaries() -> None:
    tr = go.Tracer()
    tr.start_span("t1", "root", None, "match", 100.0)
    tr.start_span("t1", "s2", "root", "tick", 101.0)
    tr.start_span("t1", "s3", "s2", "db", 102.0)
    with pytest.raises(go.UnknownSpan) as excinfo:
        tr.end_span("t1", "missing", 105.0)
    assert excinfo.value.args == ("missing",)
    with pytest.raises(ValueError):
        tr.end_span("t1", "s3", 101.5)
    for bad_status in ("WAT", "ok", "", None, 1):
        with pytest.raises(ValueError):
            tr.end_span("t1", "s3", 103.0, status=bad_status)
    for bad_now in (float("nan"), float("inf"), True, "103", None):
        with pytest.raises(ValueError):
            tr.end_span("t1", "s3", bad_now)
    ended = tr.end_span("t1", "s3", 102.5, status="ERROR")
    assert ended["duration_ms"] == 500.0 and ended["status"] == "ERROR" and ended["ended_at"] == 102.5
    again = tr.end_span("t1", "s3", 103.0, status="OK")
    assert again["ended_at"] == 102.5 and again["duration_ms"] == 500.0 and again["status"] == "ERROR"
    with pytest.raises(ValueError):
        tr.end_span("t1", "s3", 101.0)
    with pytest.raises(ValueError):
        tr.end_span("t1", "s3", 104.0, status="WAT")
    # equal now == started_at is legal with zero duration
    tr.start_span("t1", "zero", None, "z", 200.0)
    zero = tr.end_span("t1", "zero", 200.0)
    assert zero["duration_ms"] == 0.0
    # float drift: 0.3 - 0.1 = 0.19999999999999998 -> 200.0
    drift = go.Tracer()
    drift.start_span("d", "a", None, "n", 0.1)
    assert drift.end_span("d", "a", 0.3)["duration_ms"] == 200.0
    # returned dict is a copy
    ended["duration_ms"] = -1.0
    assert tr.spans("t1")[2]["duration_ms"] == 500.0
    tr.end_span("t1", "s2", 103.0)
    tr.end_span("t1", "root", 104.0)
    assert "duration_ms" in tr.end_span("t1", "s2", 104.0)


def test_tracer_spans_and_summary_semantics() -> None:
    tr = go.Tracer(max_spans=10)
    tr.start_span("t1", "root", None, "match", 100.0)
    tr.start_span("t1", "s2", "root", "tick", 101.0)
    tr.start_span("t1", "s3", "s2", "db", 102.0)
    tr.end_span("t1", "s3", 102.5, status="ERROR")
    tr.end_span("t1", "s2", 103.0)
    tr.end_span("t1", "root", 104.0)
    spans = tr.spans("t1")
    assert [s["span_id"] for s in spans] == ["root", "s2", "s3"]
    assert [s["duration_ms"] for s in spans] == [4000.0, 2000.0, 500.0]
    assert [s["status"] for s in spans] == ["OK", "OK", "ERROR"]
    assert tr.trace_summary("t1") == {
        "trace_id": "t1", "span_count": 3, "error_count": 1, "duration_ms": 4000.0, "root_span": "root",
    }
    with pytest.raises(go.UnknownTrace) as excinfo:
        tr.trace_summary("nope")
    assert excinfo.value.args == ("nope",)
    assert tr.spans("nope") == []
    with pytest.raises(ValueError):
        tr.spans("")
    with pytest.raises(ValueError):
        tr.trace_summary("  ")
    # copies: mutating returned data must not touch the tracer
    spans[0]["span_id"] = "hacked"
    spans.clear()
    assert tr.spans("t1")[0]["span_id"] == "root"
    # running spans count in span_count and root selection but not in duration
    run = go.Tracer()
    run.start_span("x", "b", None, "n", 5.0)
    run.start_span("x", "a", None, "n", 5.0)
    run.start_span("x", "child", "a", "n", 6.0)
    summary = run.trace_summary("x")
    assert summary == {"trace_id": "x", "span_count": 3, "error_count": 0,
                       "duration_ms": None, "root_span": "a"}
    run.end_span("x", "child", 7.0, status="ERROR")
    summary = run.trace_summary("x")
    assert summary["duration_ms"] == 1000.0 and summary["error_count"] == 1 and summary["root_span"] == "a"
    # same started_at sorts by span_id
    assert [s["span_id"] for s in run.spans("x")] == ["a", "b", "child"]
    # root evicted -> root_span is None while child remains
    ev = go.Tracer(max_spans=2)
    ev.start_span("e", "root", None, "n", 1.0)
    ev.start_span("e", "child", "root", "n", 2.0)
    ev.start_span("e", "other", None, "n", 3.0)
    ev_summary = ev.trace_summary("e")
    assert ev_summary["root_span"] == "other" and ev_summary["span_count"] == 2
    ev2 = go.Tracer(max_spans=1)
    ev2.start_span("e", "child", None, "n", 2.0)
    assert ev2.trace_summary("e")["root_span"] == "child"
    # float drift in trace_summary duration: 0.3 - 0.1 -> 200.0
    sd = go.Tracer()
    sd.start_span("sd", "a", None, "n", 0.1)
    sd.end_span("sd", "a", 0.3)
    assert sd.trace_summary("sd")["duration_ms"] == 200.0


# -- logs --------------------------------------------------------------------
def test_log_emit_validation_and_record() -> None:
    lc = go.LogCorrelator()
    for bad_level in ("TRACE", "info", "", "DEBUG ", None, 3):
        with pytest.raises(go.InvalidLevel) as excinfo:
            lc.emit(bad_level, "msg", now=1.0)
        assert excinfo.value.args == (bad_level,)
    for bad_msg in ("", "   ", "\t", "\n", None, 123):
        with pytest.raises(ValueError):
            lc.emit("INFO", bad_msg, now=1.0)
    for bad_opt in ("", "  ", 5):
        with pytest.raises(ValueError):
            lc.emit("INFO", "msg", trace_id=bad_opt, now=1.0)
        with pytest.raises(ValueError):
            lc.emit("INFO", "msg", span_id=bad_opt, now=1.0)
    for bad_now in (float("nan"), float("inf"), True, "1", None):
        with pytest.raises(ValueError):
            lc.emit("INFO", "msg", now=bad_now)
    assert lc.stats() == {"DEBUG": 0, "INFO": 0, "WARN": 0, "ERROR": 0}
    rec = lc.emit("INFO", "match started", "t1", "root", 100)
    assert rec == {"level": "INFO", "message": "match started", "trace_id": "t1",
                   "span_id": "root", "ts": 100.0}
    assert isinstance(rec["ts"], float) and list(rec) == ["level", "message", "trace_id", "span_id", "ts"]
    default = lc.emit("DEBUG", "  spaced  ")
    assert default == {"level": "DEBUG", "message": "  spaced  ", "trace_id": None,
                       "span_id": None, "ts": 0.0}
    rec["level"] = "ERROR"
    rec["ts"] = 999.0
    assert lc.query(trace_id="t1") == [{"level": "INFO", "message": "match started", "trace_id": "t1",
                                        "span_id": "root", "ts": 100.0}]


def test_log_query_filters_and_validation() -> None:
    lc = go.LogCorrelator()
    lc.emit("INFO", "match started", "t1", "root", 100.0)
    lc.emit("ERROR", "tick timeout", "t1", "s2", 110.0)
    lc.emit("WARN", "lag high", "t2", "r1", 120.0)
    lc.emit("ERROR", "db down", "t2", "r2", 130.0)
    assert len(lc.query()) == 4
    assert [r["message"] for r in lc.query(level="ERROR")] == ["tick timeout", "db down"]
    assert [r["ts"] for r in lc.query(trace_id="t1")] == [100.0, 110.0]
    assert [r["ts"] for r in lc.query(since=110.0, until=120.0)] == [110.0, 120.0]
    assert [r["ts"] for r in lc.query(since=110.0)] == [110.0, 120.0, 130.0]
    assert [r["ts"] for r in lc.query(until=100.0)] == [100.0]
    assert [r["ts"] for r in lc.query(level="ERROR", trace_id="t2", since=120.0, until=130.0)] == [130.0]
    assert lc.query(since=130.0, until=100.0) == []
    assert lc.query(level="DEBUG") == []
    # emit order (not ts order) is preserved
    lc.emit("INFO", "late arrival", now=50.0)
    assert [r["message"] for r in lc.query()][-1] == "late arrival"
    with pytest.raises(go.InvalidLevel):
        lc.query(level="TRACE")
    with pytest.raises(ValueError):
        lc.query(trace_id="")
    for bad in (float("nan"), float("inf"), True, "10"):
        with pytest.raises(ValueError):
            lc.query(since=bad)
        with pytest.raises(ValueError):
            lc.query(until=bad)
    rows = lc.query(level="ERROR")
    rows[0]["level"] = "OK"
    rows.clear()
    assert len(lc.query(level="ERROR")) == 2


def test_log_error_rate_window_boundaries() -> None:
    lc = go.LogCorrelator()
    lc.emit("INFO", "match started", "t1", "root", 100.0)
    lc.emit("ERROR", "tick timeout", "t1", "s2", 110.0)
    lc.emit("WARN", "lag high", "t2", "r1", 120.0)
    lc.emit("ERROR", "db down", "t2", "r2", 130.0)
    assert lc.error_rate(30.0, 130.0) == 0.6667
    assert lc.error_rate(10.0, 130.0) == 1.0
    assert lc.error_rate(10.0, 100.0) == 0.0
    assert lc.error_rate(30.0, 140.0) == 0.5
    assert lc.error_rate(100.0, 50.0) == 0.0
    # left-open: a record exactly at now - window is excluded
    exact = go.LogCorrelator()
    exact.emit("ERROR", "a", now=100.0)
    exact.emit("ERROR", "b", now=110.0)
    exact.emit("ERROR", "c", now=130.0)
    assert exact.error_rate(30.0, 130.0) == 1.0
    assert exact.error_rate(30.0, 131.0) == 1.0
    # right-closed: a record exactly at now is included
    assert exact.error_rate(10.0, 110.0) == 1.0
    # left-open matters when the boundary record is not an ERROR: INFO@100 is excluded
    mixed_edge = go.LogCorrelator()
    mixed_edge.emit("INFO", "boundary", now=100.0)
    mixed_edge.emit("ERROR", "a", now=110.0)
    mixed_edge.emit("ERROR", "b", now=130.0)
    assert mixed_edge.error_rate(30.0, 130.0) == 1.0
    assert mixed_edge.error_rate(32.0, 131.0) == 0.6667
    # rounding to 4 decimals over varied levels
    mixed = go.LogCorrelator()
    for i, lvl in enumerate(("ERROR", "DEBUG", "DEBUG", "DEBUG", "DEBUG", "DEBUG", "DEBUG")):
        mixed.emit(lvl, "m", now=float(i))
    assert mixed.error_rate(100.0, 6.0) == 0.1429
    for bad_window in (0, -0.1, float("nan"), float("inf"), True, "5", None):
        with pytest.raises(ValueError):
            lc.error_rate(bad_window, 130.0)
    for bad_now in (float("nan"), float("inf"), True, "130", None):
        with pytest.raises(ValueError):
            lc.error_rate(10.0, bad_now)


def test_log_error_rate_float_drift_boundary() -> None:
    drift = go.LogCorrelator()
    drift.emit("ERROR", "edge", now=0.1)
    drift.emit("INFO", "inside", now=0.3)
    # without round(..., 9) the cutoff 0.3-0.2 = 0.09999999999999998 would wrongly include 0.1
    assert drift.error_rate(0.2, 0.3) == 0.0
    both = go.LogCorrelator()
    both.emit("ERROR", "edge", now=0.1)
    both.emit("ERROR", "inside", now=0.3)
    assert both.error_rate(0.2, 0.3) == 1.0
    # equality at the right edge stays inclusive even with a non-exact subtraction
    assert both.error_rate(0.1, 0.3) == 1.0


def test_log_stats_order_and_counts() -> None:
    lc = go.LogCorrelator()
    empty = lc.stats()
    assert empty == {"DEBUG": 0, "INFO": 0, "WARN": 0, "ERROR": 0}
    assert list(empty) == ["DEBUG", "INFO", "WARN", "ERROR"]
    lc.emit("INFO", "a", now=1.0)
    lc.emit("ERROR", "b", now=2.0)
    lc.emit("ERROR", "c", now=3.0)
    lc.emit("WARN", "d", now=4.0)
    lc.emit("DEBUG", "e", now=5.0)
    assert lc.stats() == {"DEBUG": 1, "INFO": 1, "WARN": 1, "ERROR": 2}
    mutated = lc.stats()
    mutated["ERROR"] = 0
    assert lc.stats()["ERROR"] == 2


# -- alerts ------------------------------------------------------------------
def test_alert_rule_validation() -> None:
    for bad_rules in ("x", [], None, 5):
        with pytest.raises(ValueError):
            go.AlertEvaluator(bad_rules)
    for bad_rule in ({"threshold": 5, "comparator": "=="}, {"threshold": 5, "comparator": "<"},
                     {"threshold": 5}, {"comparator": ">"}, {"threshold": 5, "comparator": 1},
                     {"threshold": float("nan"), "comparator": ">"},
                     {"threshold": float("inf"), "comparator": ">"},
                     {"threshold": True, "comparator": ">"},
                     {"threshold": "5", "comparator": ">"},
                     {"threshold": 5, "comparator": ">", "for_sec": -1},
                     {"threshold": 5, "comparator": ">", "cooldown_sec": -0.1},
                     {"threshold": 5, "comparator": ">", "for_sec": float("nan")},
                     {"threshold": 5, "comparator": ">", "cooldown_sec": float("inf")},
                     {"threshold": 5, "comparator": ">", "for_sec": True},
                     "not-a-dict"):
        with pytest.raises(ValueError):
            go.AlertEvaluator({"a": bad_rule})
    for bad_name in ("", "   ", 5, None):
        with pytest.raises(ValueError):
            go.AlertEvaluator({bad_name: {"threshold": 5, "comparator": ">"}})
    ev = go.AlertEvaluator({"tick_p95": {"threshold": 50, "comparator": ">=", "for_sec": 30,
                                         "cooldown_sec": 60.0, "unused": "ignored"},
                            "queue": {"threshold": 100.0, "comparator": ">"}})
    assert ev.rules["tick_p95"] == {"threshold": 50.0, "comparator": ">=", "for_sec": 30.0, "cooldown_sec": 60.0}
    assert ev.rules["queue"] == {"threshold": 100.0, "comparator": ">", "for_sec": 0.0, "cooldown_sec": 0.0}
    assert isinstance(ev.rules["tick_p95"]["threshold"], float)
    assert ev.state("tick_p95") == "OK"


def test_alert_state_machine_pending_firing_cooldown() -> None:
    ev = go.AlertEvaluator({
        "tick_p95": {"threshold": 50.0, "comparator": ">=", "for_sec": 30.0, "cooldown_sec": 60.0},
        "queue": {"threshold": 100.0, "comparator": ">", "for_sec": 0.0, "cooldown_sec": 0.0},
    })
    with pytest.raises(go.UnknownAlert) as excinfo:
        ev.evaluate("nope", 1.0, 0.0)
    assert excinfo.value.args == ("nope",)
    with pytest.raises(go.UnknownAlert):
        ev.state("nope")
    with pytest.raises(go.UnknownAlert):
        ev.evaluate(["unhashable"], 1.0, 0.0)
    assert ev.evaluate("tick_p95", 50.0, 0.0) == "PENDING"
    assert ev.state("tick_p95") == "PENDING"
    assert ev.evaluate("tick_p95", 60.0, 29.99) == "PENDING"
    assert ev.evaluate("tick_p95", 60.0, 30.0) == "FIRING"
    assert ev.state("tick_p95") == "FIRING"
    assert ev.evaluate("tick_p95", 60.0, 31.0) == "SUPPRESSED"
    assert ev.state("tick_p95") == "FIRING"
    assert ev.evaluate("tick_p95", 60.0, 89.99) == "SUPPRESSED"
    assert ev.evaluate("tick_p95", 60.0, 90.0) == "FIRING"
    assert ev.evaluate("tick_p95", 10.0, 95.0) == "OK"
    assert ev.state("tick_p95") == "OK"
    assert ev.evaluate("tick_p95", 60.0, 100.0) == "PENDING"
    assert ev.evaluate("queue", 100.0, 100.0) == "OK"
    assert ev.evaluate("queue", 100.01, 101.0) == "FIRING"
    assert ev.evaluate("queue", 100.01, 102.0) == "FIRING"
    # failed calls leave state untouched
    with pytest.raises(ValueError):
        ev.evaluate("tick_p95", float("nan"), 130.0)
    with pytest.raises(ValueError):
        ev.evaluate("tick_p95", 60.0, float("inf"))
    with pytest.raises(ValueError):
        ev.evaluate("tick_p95", True, 130.0)
    assert ev.state("tick_p95") == "PENDING"
    assert ev.evaluate("tick_p95", 60.0, 130.0) == "FIRING"


def test_alert_float_drift_and_cooldown_zero() -> None:
    ev = go.AlertEvaluator({"a": {"threshold": 5, "comparator": ">=", "for_sec": 0.2, "cooldown_sec": 0.2}})
    assert ev.evaluate("a", 5, 0.1) == "PENDING"
    assert ev.evaluate("a", 5, 0.2999) == "PENDING"
    assert ev.evaluate("a", 5, 0.3) == "FIRING"
    assert ev.evaluate("a", 5, 0.4) == "SUPPRESSED"
    assert ev.evaluate("a", 5, 0.5) == "FIRING"
    assert ev.evaluate("a", 5, 0.6) == "SUPPRESSED"
    zero = go.AlertEvaluator({"z": {"threshold": 1, "comparator": ">", "for_sec": 0, "cooldown_sec": 0}})
    assert zero.evaluate("z", 2, 10.0) == "FIRING"
    assert zero.evaluate("z", 2, 11.0) == "FIRING"
    assert zero.evaluate("z", 2, 12.0) == "FIRING"
    assert zero.evaluate("z", 2, 9.0) == "SUPPRESSED"  # clock went backwards -> negative diff < cooldown
    # cooldown boundary with drift: fired at 0.1, cooldown 0.2 -> 0.3 - 0.1 rounds to 0.2 -> FIRING
    cd = go.AlertEvaluator({"c": {"threshold": 1, "comparator": ">", "for_sec": 0, "cooldown_sec": 0.2}})
    assert cd.evaluate("c", 2, 0.1) == "FIRING"
    assert cd.evaluate("c", 2, 0.3) == "FIRING"
    # re-firing refreshes last_fired: suppressed window restarts from the latest FIRING
    rf = go.AlertEvaluator({"r": {"threshold": 1, "comparator": ">", "for_sec": 0, "cooldown_sec": 10.0}})
    assert rf.evaluate("r", 2, 0.0) == "FIRING"
    assert rf.evaluate("r", 2, 5.0) == "SUPPRESSED"
    assert rf.evaluate("r", 2, 10.0) == "FIRING"
    assert rf.evaluate("r", 2, 15.0) == "SUPPRESSED"
    assert rf.evaluate("r", 2, 20.0) == "FIRING"


def test_alert_reset_retrigger_and_clock_backwards() -> None:
    ev = go.AlertEvaluator({"a": {"threshold": 5, "comparator": ">=", "for_sec": 30.0, "cooldown_sec": 60.0}})
    assert ev.evaluate("a", 10, 0.0) == "PENDING"
    assert ev.evaluate("a", 1, 10.0) == "OK"
    assert ev.state("a") == "OK"
    assert ev.evaluate("a", 10, 20.0) == "PENDING"  # timer restarts after reset
    assert ev.evaluate("a", 10, 49.99) == "PENDING"
    assert ev.evaluate("a", 10, 50.0) == "FIRING"
    assert ev.evaluate("a", 10, 60.0) == "SUPPRESSED"
    assert ev.evaluate("a", 1, 70.0) == "OK"
    # after a reset the cooldown no longer blocks (cooldown only applies while state == FIRING)
    assert ev.evaluate("a", 10, 80.0) == "PENDING"
    assert ev.evaluate("a", 10, 110.0) == "FIRING"
    assert ev.evaluate("a", 10, 111.0) == "SUPPRESSED"
    # clock backwards while PENDING keeps waiting on the negative difference
    ev2 = go.AlertEvaluator({"b": {"threshold": 1, "comparator": ">", "for_sec": 10.0, "cooldown_sec": 5.0}})
    assert ev2.evaluate("b", 2, 100.0) == "PENDING"
    assert ev2.evaluate("b", 2, 90.0) == "PENDING"
    assert ev2.evaluate("b", 2, 110.0) == "FIRING"
    assert ev2.evaluate("b", 2, 112.0) == "SUPPRESSED"
    assert ev2.evaluate("b", 2, 115.0) == "FIRING"


# -- SLO ---------------------------------------------------------------------
def test_slo_error_budget_formulas_and_examples() -> None:
    assert go.slo_error_budget(1000, 5, 9900) == {
        "allowed_failed": 10, "remaining": 5, "exhausted": False, "burn_rate": 0.5, "achieved_bp": 9950}
    assert go.slo_error_budget(1000, 10, 9900) == {
        "allowed_failed": 10, "remaining": 0, "exhausted": True, "burn_rate": 1.0, "achieved_bp": 9900}
    assert go.slo_error_budget(1000, 11, 9900) == {
        "allowed_failed": 10, "remaining": -1, "exhausted": True, "burn_rate": 1.1, "achieved_bp": 9890}
    assert go.slo_error_budget(0, 0, 9990) == {
        "allowed_failed": 0, "remaining": 0, "exhausted": True, "burn_rate": None, "achieved_bp": 10000}
    assert go.slo_error_budget(10000, 10, 9990) == {
        "allowed_failed": 10, "remaining": 0, "exhausted": True, "burn_rate": 1.0, "achieved_bp": 9990}
    assert go.slo_error_budget(10000, 9, 9990) == {
        "allowed_failed": 10, "remaining": 1, "exhausted": False, "burn_rate": 0.9, "achieved_bp": 9991}
    assert go.slo_error_budget(7, 2, 9950) == {
        "allowed_failed": 0, "remaining": -2, "exhausted": True, "burn_rate": None, "achieved_bp": 7142}
    assert go.slo_error_budget(3, 1, 9999) == {
        "allowed_failed": 0, "remaining": -1, "exhausted": True, "burn_rate": None, "achieved_bp": 6666}
    assert go.slo_error_budget(100, 0, 10000) == {
        "allowed_failed": 0, "remaining": 0, "exhausted": True, "burn_rate": None, "achieved_bp": 10000}
    assert go.slo_error_budget(100, 100, 1) == {
        "allowed_failed": 99, "remaining": -1, "exhausted": True, "burn_rate": 1.0101, "achieved_bp": 0}
    out = go.slo_error_budget(1000, 5, 9900)
    assert list(out) == ["allowed_failed", "remaining", "exhausted", "burn_rate", "achieved_bp"]
    assert out["exhausted"] is False
    assert go.slo_error_budget(50, 0, 9500) == {
        "allowed_failed": 2, "remaining": 2, "exhausted": False, "burn_rate": 0.0, "achieved_bp": 10000}
    assert go.slo_error_budget(50, 2, 9500)["exhausted"] is True


def test_slo_error_budget_validation_order() -> None:
    with pytest.raises(go.InvalidCounts) as excinfo:
        go.slo_error_budget(10, 11, 9900)
    assert excinfo.value.args == ("failed_requests exceeds total_requests",)
    assert str(excinfo.value) == "failed_requests exceeds total_requests"
    # failed > total is reported before an invalid target_bp
    with pytest.raises(go.InvalidCounts):
        go.slo_error_budget(10, 11, 0)
    # negative total is reported before failed > total
    with pytest.raises(ValueError):
        go.slo_error_budget(-1, 5, 9900)
    with pytest.raises(ValueError):
        go.slo_error_budget(10, -1, 9900)
    for args in ((True, 0, 9900), (10.0, 0, 9900), ("10", 0, 9900),
                 (10, True, 9900), (10, 1.0, 9900), (10, "1", 9900),
                 (10, 0, True), (10, 0, 9900.0), (10, 0, "9900"), (10, 0, 0), (10, 0, 10001), (10, 0, -5)):
        with pytest.raises(ValueError):
            go.slo_error_budget(*args)
    assert go.slo_error_budget(0, 0, 1)["achieved_bp"] == 10000
    assert go.slo_error_budget(10, 0, 10000)["burn_rate"] is None

#!/usr/bin/env python3
"""Runtime self-check for Harbor task #17322: Python >= 3.12, required files, dev tools, no database needed."""
from __future__ import annotations

import importlib.util
import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "task.yaml", "instruction.md", "milestones.json", "README.md", "pyproject.toml", "LICENSE",
    "starter/app/__init__.py", "starter/app/game_observability.py",
    "solution/solve.sh", "solution/app/__init__.py", "solution/app/game_observability.py",
    "tests/test_outputs.py", "scripts/run.sh", "scripts/validate_structure.py",
    "scripts/mutation_check.py", "scripts/run_milestones.py",
    "environment/README.md", "environment/requirements-dev.txt", "environment/check_env.py",
    "docs/SOURCES.md", "docs/PROVENANCE.md", "docs/audit_record.json", "docs/dag.md",
    ".github/workflows/ci.yml", ".gitignore",
)
DEV_TOOLS = ("pytest", "yaml", "ruff", "mypy")


def main() -> int:
    errors: list[str] = []
    if sys.version_info < (3, 12):  # noqa: UP036 - explicit runtime guard for older interpreters
        errors.append(f"python >= 3.12 required, got {sys.version}")
    for rel in REQUIRED:
        if not (ROOT / rel).exists():
            errors.append(f"missing {rel}")
    missing_tools = [tool for tool in DEV_TOOLS if importlib.util.find_spec(tool) is None]
    if missing_tools:
        errors.append(f"missing dev tools: {', '.join(missing_tools)}")
    info = {
        "ok": not errors,
        "task_id": "17322",
        "python": sys.version.split()[0],
        "platform": platform.system(),
        "runtime_dependencies": "python 3.12 standard library only (in-memory, no database, no network)",
        "errors": errors,
    }
    print(json.dumps(info, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())

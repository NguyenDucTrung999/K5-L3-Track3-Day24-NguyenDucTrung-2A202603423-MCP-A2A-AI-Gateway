"""Append one line per `day24 run` to results/runs.csv: the numbers the report cites."""

from __future__ import annotations

import csv
import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

RUNS_PATH = Path("results") / "runs.csv"
FIELDS = ["at", "note", "solver", "workflow_sha", "cases", "requests", "server_calls",
          "cache_hits", "retries", "failures", "fallback_cases"]


def workflow_sha(root: Path) -> str:
    """Short hash of workflow.py: ties every recorded run to the code that produced it."""
    path = root / "src" / "student_agent" / "workflow.py"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.is_file() else ""


def record_run(root: Path, *, note: str, solver: str, cases: int, stats: dict[str, Any],
               fallbacks: int) -> Path:
    path = root / RUNS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.is_file()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new:
            writer.writeheader()
        writer.writerow({
            "at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "note": note, "solver": solver, "workflow_sha": workflow_sha(root), "cases": cases,
            "requests": stats.get("requests", 0), "server_calls": stats.get("server_calls", 0),
            "cache_hits": stats.get("cache_hits", 0), "retries": stats.get("retries", 0),
            "failures": sum(stats.get("failures", {}).values()), "fallback_cases": fallbacks,
        })
    return path


def load_runs(root: Path) -> list[dict[str, str]]:
    path = root / RUNS_PATH
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))

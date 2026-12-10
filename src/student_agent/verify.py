"""`day24 verify --mssv ...`: the pre-submission checklist, one PASS/FAIL line per item."""

from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from .cases import load_case_set
from .config import TEAM_KEY_PATTERN
from .contracts import Contracts
from .results import load_runs, workflow_sha
from .submission import AUDIT_PATH, audit_for, reject_practice_refs, validate_artifacts

SUBMISSION_ZIP = Path("submission") / "submission.zip"
REPORT_DIR = Path("report") / "individual"
MIN_RUNS = 3
MIN_NUMBERS = 8
# Student code must get data through MCP, never from the server's own files.
FORBIDDEN_IN_CODE = ("world.json", "audit.jsonl", "mock-data")
# Starter infrastructure (not student code): these legitimately name the server's files.
GIVEN_MODULES = {"__init__.py", "cases.py", "cli.py", "config.py", "contracts.py", "fallback.py",
                 "llm_gateway.py", "mcp_gateway.py", "resilience.py", "results.py",
                 "simulation.py", "submission.py", "trace.py", "verify.py"}


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


class _Skipped(Exception):
    """A check that depends on an earlier one that failed."""


def _team(key: str) -> str:
    return "team_" + hashlib.sha256(key.encode()).hexdigest()[:12]


def verify_submission(root: Path, mssv: str) -> list[Check]:
    root = root.resolve()
    checks: list[Check] = []
    state: dict[str, object] = {}

    def check(name: str, fn: Callable[[], str]) -> None:
        try:
            checks.append(Check(name, True, fn()))
        except _Skipped as exc:
            checks.append(Check(name, False, f"skipped: fix check {exc} first"))
        except (OSError, ValueError, KeyError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
            checks.append(Check(name, False, str(exc)))

    def need(key: str, check_no: int) -> object:
        if key not in state:
            raise _Skipped(check_no)
        return state[key]

    # Read .env without touching os.environ (verify must not change the caller's process).
    env_file = dotenv_values(root / ".env") if (root / ".env").is_file() else {}
    key = (os.environ.get("MCP_API_KEY") or env_file.get("MCP_API_KEY") or "").strip()

    def key_check() -> str:
        if not TEAM_KEY_PATTERN.fullmatch(key):
            raise ValueError("MCP_API_KEY is missing or malformed in .env")
        if not key.startswith(f"sk-team-{mssv}"):
            raise ValueError(f"MCP_API_KEY must start with sk-team-{mssv}")
        return "MCP_API_KEY matches --mssv"

    check("1. .env key", key_check)


    def inputs_check() -> str:
        case_set = load_case_set(root)
        state["case_set"] = case_set
        return f"{len(case_set.case_ids)} cases ({case_set.version})"

    check("2. input data", inputs_check)

    def artifacts_check() -> str:
        contracts = Contracts(root / "contracts" / "schemas")
        outputs, trace = validate_artifacts(root, need("case_set", 2), contracts)  # type: ignore[arg-type]
        state["outputs"], state["trace"] = outputs, trace
        return f"{len(outputs)} outputs, {len(trace)} trace events pass the schemas"

    check("3. outputs and trace", artifacts_check)

    def evidence_check() -> str:
        outputs, trace = need("outputs", 3), state["trace"]
        reject_practice_refs(outputs, trace)  # type: ignore[arg-type]
        lines = audit_for(root, outputs, trace)  # type: ignore[arg-type]
        teams = {json.loads(line).get("team") for line in lines}
        if teams - {_team(key)}:
            raise ValueError("cited refs were issued to another MCP_API_KEY: run `day24 run` again")
        return f"{len(lines)} cited refs found in {AUDIT_PATH}, all issued to your key"

    check("4. evidence provenance", evidence_check)

    def code_check() -> str:
        hits = [
            f"{path.relative_to(root)}: {word}"
            for path in (root / "src" / "student_agent").rglob("*.py")
            for word in FORBIDDEN_IN_CODE
            if path.name not in GIVEN_MODULES and word in path.read_text(encoding="utf-8")
        ]
        if hits:
            raise ValueError("student code reads server files directly: " + "; ".join(hits))
        return "no direct reads of mock-data/"

    check("5. data only through MCP", code_check)

    def runs_check() -> str:
        runs = load_runs(root)
        noted = {r["note"] for r in runs if r["note"].strip()}
        if len(noted) < MIN_RUNS:
            raise ValueError(
                f"results/runs.csv needs {MIN_RUNS} runs with different --note "
                f"(have {len(noted)}): see RUBRIC.md, experiment"
            )
        if runs[-1]["workflow_sha"] != workflow_sha(root):
            raise ValueError("workflow.py changed after the last `day24 run`: run it again")
        detail = f"{len(runs)} runs, {len(noted)} conditions, last run matches workflow.py"
        fallbacks = int(runs[-1].get("fallback_cases") or 0)
        if fallbacks:
            # Not a failure (faults are random), but the last run is the one that is graded.
            detail += (
                f"; WARNING: the last run had {fallbacks} fallback case(s) and is the one "
                "graded: restart `day24 mock-server` without --fault-rate, then "
                '`day24 run --note "final"` and `day24 package`'
            )
        return detail

    check("6. experiment runs", runs_check)

    def zip_check() -> str:
        path = root / SUBMISSION_ZIP
        if not path.is_file():
            raise ValueError(f"{SUBMISSION_ZIP} missing: run `day24 package`")
        outputs = need("outputs", 3)
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            for required in ("manifest.json", "trace.jsonl", "audit.jsonl"):
                if required not in names:
                    raise ValueError(f"{required} missing from {SUBMISSION_ZIP}")
            for case_id, output in outputs.items():  # type: ignore[union-attr]
                packed = json.loads(archive.read(f"outputs/{case_id}.json"))
                if packed != output:
                    raise ValueError(f"{SUBMISSION_ZIP} is older than outputs/: package again")
        return f"{SUBMISSION_ZIP} matches outputs/"

    check("7. submission ZIP", zip_check)

    def report_check() -> str:
        reports = sorted((root / REPORT_DIR).glob(f"{mssv}_*.md"))
        if len(reports) != 1:
            raise ValueError(
                f"need exactly one {REPORT_DIR}/{mssv}_<HoTen>.md, found {len(reports)}"
            )
        text = reports[0].read_text(encoding="utf-8")
        problems = []
        if "<điền" in text:
            problems.append("still has <điền ...> placeholders")
        if len(re.findall(r"\d+(?:[.,]\d+)?", text)) < MIN_NUMBERS:
            problems.append(f"fewer than {MIN_NUMBERS} numbers")
        for phrase in ("mô phỏng", "Ghi nhận hỗ trợ"):
            if phrase not in text:
                problems.append(f'no "{phrase}"')
        if problems:
            raise ValueError(f"{reports[0].relative_to(root)}: " + "; ".join(problems))
        return str(reports[0].relative_to(root))

    check("8. report", report_check)

    def architecture_check() -> str:
        text = (root / "ARCHITECTURE.md").read_text(encoding="utf-8")
        left = text.count("TODO")
        if left:
            raise ValueError(f"ARCHITECTURE.md still has {left} TODO")
        return "ARCHITECTURE.md filled in"

    check("9. ARCHITECTURE.md", architecture_check)
    return checks


def print_checks(checks: list[Check]) -> bool:
    for item in checks:
        print(f"[{'PASS' if item.ok else 'FAIL'}] {item.name}: {item.detail}")
    failed = sum(not item.ok for item in checks)
    print("All checks passed: push and submit the fork URL on the LMS." if not failed
          else f"{failed} check(s) failed: fix them before submitting.")
    return not failed

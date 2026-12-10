from __future__ import annotations

import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import OUTPUT_SCHEMA_VERSION, VARIANT_ID
from .cases import CaseSet
from .contracts import Contracts

SECRET_PATTERN = re.compile(r"sk-team-[A-Za-z0-9_-]{8,}")
SIMULATED_REF_PATTERN = re.compile(r"ev_SIM_")
AUDIT_PATH = Path("mock-data") / "audit.jsonl"
MAX_FILE_BYTES = 1024 * 1024
MAX_SUBMISSION_BYTES = 12 * 1024 * 1024


def _json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: invalid UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def build_manifest(case_set: CaseSet) -> dict[str, Any]:
    return {
        "schema_version": "day24-submission-manifest-v2",
        "competition_id": "day24-multiagent-mcp-a2a",
        "variant_id": VARIANT_ID,
        "case_set_version": case_set.version,
        "output_schema_version": OUTPUT_SCHEMA_VERSION,
        "trace_schema_version": "day24-trace-event-v1",
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "client": {"name": "day24-student-starter", "version": "0.1.0"},
    }


def validate_artifacts(
    root: Path, case_set: CaseSet, contracts: Contracts
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    outputs_root = root / "outputs"
    actual = {path.stem: path for path in outputs_root.glob("*.json") if path.is_file()}
    expected = set(case_set.case_ids)
    if set(actual) != expected:
        missing = sorted(expected - set(actual))
        extra = sorted(set(actual) - expected)

        def brief(ids: list[str]) -> str:
            return f"{len(ids)} {ids[:5]}{' ...' if len(ids) > 5 else ''}"

        raise ValueError(
            f"outputs do not match case-set: missing {brief(missing)}, extra {brief(extra)}"
            + ("; run `day24 run` first" if not actual else "")
        )

    outputs: dict[str, dict[str, Any]] = {}
    for case_id in case_set.case_ids:
        output = _json_object(actual[case_id])
        contracts.validate_output(output, f"outputs/{case_id}.json")
        if output.get("case_id") != case_id:
            raise ValueError(f"outputs/{case_id}.json has a mismatched case_id")
        outputs[case_id] = output

    trace_path = root / "traces" / "trace.jsonl"
    try:
        trace_lines = trace_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError("traces/trace.jsonl is missing or not UTF-8") from exc
    normalized_lines: list[str] = []
    seen_events: set[str] = set()
    for number, line in enumerate(trace_lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"traces/trace.jsonl:{number}: invalid JSON") from exc
        contracts.validate_trace(event, f"traces/trace.jsonl:{number}")
        if event["case_id"] not in expected:
            raise ValueError(f"traces/trace.jsonl:{number}: case is outside this case-set")
        if event["event_id"] in seen_events:
            raise ValueError(f"traces/trace.jsonl:{number}: duplicate event_id")
        seen_events.add(event["event_id"])
        normalized_lines.append(json.dumps(event, ensure_ascii=False, separators=(",", ":")))

    serialized = [json.dumps(value, ensure_ascii=False) for value in outputs.values()]
    if SECRET_PATTERN.search("\n".join([*serialized, *normalized_lines])):
        raise ValueError("a Team API Key appears in output or trace")
    return outputs, normalized_lines


def reject_practice_refs(outputs: dict[str, dict[str, Any]], trace_lines: list[str]) -> None:
    """Refs from the offline simulator (`day24 simulate`) never came from a server."""
    serialized = [json.dumps(value, ensure_ascii=False) for value in outputs.values()]
    if SIMULATED_REF_PATTERN.search("\n".join([*serialized, *trace_lines])):
        raise ValueError(
            "simulated evidence refs (ev_SIM_) in output or trace: "
            "re-run `day24 run` against the evidence server before packaging"
        )


def _evidence_refs(value: Any) -> set[str]:
    """Every string under an ``evidence_ref`` / ``evidence_refs`` key, at any depth."""
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("evidence_ref", "evidence_refs"):
                items = item if isinstance(item, list) else [item]
                found.update(x for x in items if isinstance(x, str))
            else:
                found |= _evidence_refs(item)
    elif isinstance(value, list):
        for item in value:
            found |= _evidence_refs(item)
    return found


def audit_for(root: Path, outputs: dict[str, dict[str, Any]], trace_lines: list[str]) -> list[str]:
    """Audit lines of the evidence server for every ref the submission cites.

    The grader checks provenance against these records, so a cited ref that the server
    never issued is reported now instead of scoring zero later.
    """
    cited: set[str] = set()
    for value in [*outputs.values(), *(json.loads(line) for line in trace_lines)]:
        cited.update(_evidence_refs(value))
    path = root / AUDIT_PATH
    if not path.is_file():
        raise ValueError(
            f"{AUDIT_PATH.as_posix()} not found: run `day24 mock-server` and `day24 run` first"
        )
    records: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            ref = json.loads(line).get("evidence_ref")
            if ref in cited:
                records[ref] = line.strip()
    unknown = sorted(cited - set(records))
    if unknown:
        raise ValueError(
            f"{len(unknown)} cited evidence refs are not in {AUDIT_PATH.as_posix()} "
            f"(invented, or from another server run): {unknown[:3]}"
        )
    return list(records.values())


def package_submission(root: Path, destination: Path) -> Path:
    from .cases import load_case_set

    root = root.resolve()
    case_set = load_case_set(root)
    contracts = Contracts(root / "contracts" / "schemas")
    outputs, trace_lines = validate_artifacts(root, case_set, contracts)
    reject_practice_refs(outputs, trace_lines)
    audit_lines = audit_for(root, outputs, trace_lines)
    manifest = build_manifest(case_set)
    contracts.validate_manifest(manifest)

    payloads = {
        "manifest.json": json.dumps(manifest, separators=(",", ":")).encode(),
        "trace.jsonl": ("\n".join(trace_lines) + ("\n" if trace_lines else "")).encode(),
        "audit.jsonl": ("\n".join(audit_lines) + ("\n" if audit_lines else "")).encode(),
        **{
            f"outputs/{case_id}.json": json.dumps(
                outputs[case_id], ensure_ascii=False, separators=(",", ":")
            ).encode()
            for case_id in case_set.case_ids
        },
    }
    oversized = [name for name, payload in payloads.items() if len(payload) > MAX_FILE_BYTES]
    if oversized:
        raise ValueError(f"submission files exceed 1 MB: {oversized}")
    if sum(map(len, payloads.values())) > MAX_SUBMISSION_BYTES:
        raise ValueError("submission exceeds the 12 MB uncompressed limit")

    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in payloads.items():
            archive.writestr(name, payload)
    return destination

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from evidence_mock.olist_world import build_world

from .cases import load_case_set
from .config import Settings
from .contracts import Contracts
from .fallback import emit_fallback_trace, insufficient_evidence_output
from .mcp_gateway import connect_gateway
from .resilience import GatewayError, ResilientGateway
from .results import record_run
from .simulation import format_report, run_all
from .submission import package_submission, validate_artifacts
from .trace import TraceWriter
from .verify import print_checks, verify_submission
from .workflow import solve_case


def _root(value: str) -> Path:
    return Path(value).resolve()


async def _show_tools(root: Path) -> None:
    settings = Settings.load(root)
    contracts = Contracts(root / "contracts" / "schemas")
    async with connect_gateway(settings.mcp_endpoint, settings.team_api_key, contracts) as gateway:
        for tool in await gateway.list_tools():
            print(tool)


Solver = Callable[[dict[str, Any], Any, TraceWriter], Awaitable[dict[str, Any]]]


def _load_solver(root: Path, spec: str | None) -> Solver:
    """``module:function`` to run instead of workflow.solve_case (default)."""
    if not spec:
        return solve_case
    import importlib

    if str(root) not in sys.path:
        sys.path.insert(0, str(root))  # allow modules that live in the repo root

    module_name, _, attr = spec.partition(":")
    if not attr:
        raise ValueError("--solver must look like package.module:function")
    return getattr(importlib.import_module(module_name), attr)


async def _run(root: Path, solver_spec: str | None = None, note: str = "") -> None:
    solver = _load_solver(root, solver_spec)
    settings = Settings.load(root)
    case_set = load_case_set(root)
    contracts = Contracts(root / "contracts" / "schemas")
    output_root = root / "outputs"
    trace_path = root / "traces" / "trace.jsonl"
    output_root.mkdir(parents=True, exist_ok=True)
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace = TraceWriter(trace_path, contracts)

    fallbacks: list[str] = []
    async with connect_gateway(settings.mcp_endpoint, settings.team_api_key, contracts) as raw:
        gateway = ResilientGateway(raw)
        discovered_tools = await gateway.list_tools()
        if not discovered_tools:
            raise RuntimeError("MCP Gateway returned no tools")
        # Clear the previous run only once the server answered, so a server that is down
        # or a wrong key does not wipe the last good outputs.
        for stale in output_root.glob("*.json"):
            stale.unlink()
        trace_path.unlink(missing_ok=True)
        for case_id in case_set.case_ids:
            case = case_set.cases[case_id]
            trace.emit(case_id=case_id, event_type="case_received", actor="coordinator")
            try:
                output = await solver(case, gateway, trace)
            except GatewayError as exc:
                # One unreachable source must not stop the other 99 cases, and must not
                # become a guessed answer: report insufficient evidence instead.
                print(f"FALLBACK {case_id}: {exc}", file=sys.stderr)
                fallbacks.append(case_id)
                output = insufficient_evidence_output(case_id, reason=f"TOOL_{exc.kind}")
                emit_fallback_trace(trace, case_id, f"TOOL_{exc.kind}")
            finally:
                gateway.forget_case(case_id)
            contracts.validate_output(output, f"outputs/{case_id}.json")
            if output.get("case_id") != case_id:
                raise ValueError(f"solver returned a mismatched case_id for {case_id}")
            target = output_root / f"{case_id}.json"
            temporary = target.with_suffix(".json.tmp")
            temporary.write_text(
                json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            temporary.replace(target)
            trace.emit(case_id=case_id, event_type="case_finalized", actor="coordinator")
    stats = gateway.stats.as_dict()
    print(f"MCP stats: {json.dumps(stats)}")
    print(f"Fallback cases: {len(fallbacks)} {fallbacks}")
    path = record_run(root, note=note, solver=solver_spec or "workflow.solve_case",
                      cases=len(case_set.case_ids), stats=stats, fallbacks=len(fallbacks))
    print(f"Recorded in {path.relative_to(root)}" + (f" (note: {note})" if note else ""))


def _mock_server(root: Path, args: argparse.Namespace) -> None:
    import os

    from dotenv import load_dotenv

    from evidence_mock.server import EvidenceService, serve
    from evidence_mock.world import World

    from .config import TEAM_KEY_PATTERN, api_key_from_env

    load_dotenv(root / ".env")
    keys = [k.strip() for k in os.getenv("MOCK_TEAM_API_KEYS", "").split(",") if k.strip()]
    own_key = api_key_from_env()
    if TEAM_KEY_PATTERN.fullmatch(own_key):
        keys.append(own_key)
    if not keys:
        raise ValueError(
            "no API key for the evidence server: set MCP_API_KEY in .env "
            "(sk-team-<your student id>_<random>, 16+ characters after sk-team-)"
        )
    world_path = (root / args.world).resolve()
    if not world_path.is_file():
        raise ValueError(f"{world_path} not found: unzip the mock data release first")
    world = World.load(world_path)
    service = EvidenceService(world, (root / args.audit).resolve(),
                              fault_rate=args.fault_rate, latency_ms=args.latency_ms)
    print(f"Mock evidence gateway: http://{args.host}:{args.port}/mcp")
    print(f"  world={world_path} cases={len(world.case_ids)} keys={len(keys)} "
          f"fault_rate={args.fault_rate} latency_ms={args.latency_ms}")
    print(f"  audit={service.audit_path} run_id={service.run_id}")
    serve(service, keys, args.host, args.port)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Day24 L3A student workflow")
    result.add_argument("--root", default=".", help="repository root (default: current directory)")
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("validate-inputs", help="validate case-set.json and all 100 inputs")
    commands.add_parser("mcp-tools", help="authenticate and list discovered MCP tools")
    run = commands.add_parser("run", help="run the implemented workflow for all cases")
    run.add_argument("--solver", default=None,
                     help="module:function to use instead of workflow.solve_case")
    run.add_argument("--note", default="",
                     help='run condition written to results/runs.csv, e.g. "fault=0.05"')
    commands.add_parser("validate", help="validate outputs and observable trace")
    commands.add_parser(
        "simulate", help="offline fault-injection demo: naive vs resilient (no network)"
    )
    world = commands.add_parser(
        "build-world",
        help="Kaggle Olist CSVs + mock-data/supplement.json -> mock-data/world.json",
    )
    world.add_argument("--olist", default="data/olist", help="folder with the Olist CSV files")
    mock = commands.add_parser(
        "mock-server", help="run the local mock MCP Evidence Gateway (data: mock-data/world.json)"
    )
    mock.add_argument("--world", default="mock-data/world.json")
    mock.add_argument("--audit", default="mock-data/audit.jsonl")
    mock.add_argument("--host", default="127.0.0.1")
    mock.add_argument("--port", type=int, default=8001)
    mock.add_argument("--fault-rate", type=float, default=0.0,
                      help="probability of an injected 503 per call (test retries)")
    mock.add_argument("--latency-ms", type=int, default=0, help="added latency per call")
    package = commands.add_parser("package", help="validate and build the submission ZIP")
    package.add_argument("--output", default="submission/submission.zip")
    verify = commands.add_parser("verify", help="check everything the LMS submission needs")
    verify.add_argument("--mssv", required=True, help="your student id, as in MCP_API_KEY")
    return result


def _leaves(exc: BaseException) -> list[BaseException]:
    """Unwrap task-group exception groups so the real error is printed, not a traceback."""
    if isinstance(exc, BaseExceptionGroup):
        return [leaf for inner in exc.exceptions for leaf in _leaves(inner)]
    return [exc]


def main() -> None:
    args = parser().parse_args()
    root = _root(args.root)
    try:
        if args.command == "validate-inputs":
            case_set = load_case_set(root)
            print(
                f"OK: {case_set.variant_id} / {case_set.version} / "
                f"{len(case_set.case_ids)} cases"
            )
        elif args.command == "mcp-tools":
            asyncio.run(_show_tools(root))
        elif args.command == "run":
            asyncio.run(_run(root, args.solver, args.note))
        elif args.command == "validate":
            case_set = load_case_set(root)
            contracts = Contracts(root / "contracts" / "schemas")
            _, trace = validate_artifacts(root, case_set, contracts)
            print(f"OK: {len(case_set.case_ids)} outputs / {len(trace)} trace events")
        elif args.command == "build-world":
            built = build_world(root / args.olist, root / "mock-data" / "supplement.json",
                                root / "mock-data" / "world.json")
            print(f"OK: mock-data/world.json ({len(built['orders'])} Olist orders, "
                  f"{len(built['case_scopes'])} cases, matches the course data)")
        elif args.command == "mock-server":
            _mock_server(root, args)
        elif args.command == "simulate":
            print(format_report(asyncio.run(run_all())))
        elif args.command == "package":
            destination = package_submission(root, root / args.output)
            print(f"OK: {destination}")
        elif args.command == "verify":
            raise SystemExit(0 if print_checks(verify_submission(root, args.mssv)) else 1)
    except (OSError, RuntimeError, ValueError, BaseExceptionGroup) as exc:
        for leaf in _leaves(exc):
            print(f"ERROR: {type(leaf).__name__}: {leaf}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()

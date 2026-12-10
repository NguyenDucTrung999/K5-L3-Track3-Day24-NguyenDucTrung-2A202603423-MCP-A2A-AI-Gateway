"""Offline fault-injection harness: no network, no API key, no real inputs needed.

It compares the *naive* path (raw gateway, as the starter kit ships) with the *resilient* path
(ResilientGateway + fallback + LLMGateway) on scripted failure scenarios. Tool names and data
here are invented for the simulation and are NOT the real MCP tools: run ``day24 mcp-tools``.
Simulated evidence refs start with ``ev_SIM_`` and are rejected by ``day24 package``.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .fallback import insufficient_evidence_output
from .llm_gateway import LLMError, LLMGateway, json_object_validator
from .resilience import GatewayError, ResilientGateway, RetryPolicy

SIM_REF_PREFIX = "ev_SIM_"
SIM_CASE_ID = "SIM_CASE_001"

# Behaviours a scripted tool call can have, consumed in order (then "ok" forever).
OK, TIMEOUT, HANG, UNAVAILABLE, NOT_FOUND, BAD_RESPONSE = (
    "ok", "timeout", "hang", "unavailable", "not_found", "bad_response",
)

SIM_DATA: dict[str, tuple[str, dict[str, Any]]] = {
    "get_order": ("order", {"order_id": "ord_sim_1", "status": "canceled", "items": 1}),
    "get_payments": ("payment", {"order_id": "ord_sim_1", "payments": [
        {"payment_reference": "pay_sim_1", "value_brl": 120.5, "status": "captured"}]}),
    "get_shipment": ("shipment", {"order_id": "ord_sim_1", "shipment_id": "shp_sim_1",
                                  "delivered_at": None}),
    "get_refund_policy": ("policy", {"canceled_paid": "full_refund"}),
}


class SimulatedEvidenceGateway:
    """Fake MCP gateway with the same interface and error types as ``EvidenceGateway``."""

    def __init__(self, faults: dict[str, list[str]] | None = None, *, hang_seconds: float = 1.0):
        self._faults = {tool: deque(seq) for tool, seq in (faults or {}).items()}
        self.hang_seconds = hang_seconds
        self.audit: list[tuple[str, str, str | None]] = []  # (case_id, tool, evidence_ref)
        self.received = 0  # every call that reached the server, answered or not

    async def list_tools(self) -> list[str]:
        return sorted(SIM_DATA)

    async def call(self, tool_name: str, *, case_id: str, **arguments: str) -> dict[str, Any]:
        queue = self._faults.get(tool_name)
        behaviour = queue.popleft() if queue else OK
        self.received += 1
        await asyncio.sleep(0)
        if behaviour == HANG:  # the server receives the call but answers too late
            await asyncio.sleep(self.hang_seconds)
        if behaviour == TIMEOUT:
            self.audit.append((case_id, tool_name, None))
            raise TimeoutError(f"MCP tool {tool_name} timed out")
        if behaviour == UNAVAILABLE:
            self.audit.append((case_id, tool_name, None))
            raise RuntimeError(f"MCP tool {tool_name} failed: 503 service unavailable")
        if behaviour == NOT_FOUND:
            self.audit.append((case_id, tool_name, None))
            raise RuntimeError(f"MCP tool {tool_name} failed: order not found")
        if tool_name not in SIM_DATA:
            raise RuntimeError(f"MCP tool {tool_name} failed: unknown tool")
        ref = SIM_REF_PREFIX + secrets.token_urlsafe(18)
        self.audit.append((case_id, tool_name, ref))
        if behaviour == BAD_RESPONSE:
            raise ValueError(f"MCP tool {tool_name}: response violates evidence contract")
        domain, data = SIM_DATA[tool_name]
        digest = hashlib.sha256(repr(data).encode()).hexdigest()
        return {
            "schema_version": "day24-mcp-evidence-v1",
            "evidence_ref": ref,
            "result_hash": f"sha256:{digest}",
            "domain": domain,
            "data": data,
        }

    @property
    def server_calls(self) -> int:
        return self.received


class FakeLLMProvider:
    """Scripted provider: each item is a text answer or an exception to raise."""

    def __init__(self, name: str, script: list[str | Exception], *, delay: float = 0.0):
        self.name = name
        self._script = deque(script)
        self.delay = delay
        self.calls = 0

    async def complete(self, *, system: str, prompt: str) -> str:
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        item = self._script.popleft() if self._script else LLMError("script exhausted")
        if isinstance(item, Exception):
            raise item
        return item


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    calls: tuple[tuple[str, ...], ...]  # call groups; tools in one group run concurrently
    faults: dict[str, list[str]] = field(default_factory=dict)
    llm_script: dict[str, list[str | Exception]] | None = None


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("happy_path", "Không có lỗi",
             (("get_order",), ("get_payments", "get_shipment"), ("get_refund_policy",))),
    Scenario("transient_timeout", "get_payments timeout 1 lần rồi OK",
             (("get_order",), ("get_payments",)), {"get_payments": [TIMEOUT]}),
    Scenario("server_503_twice", "get_order trả 503 hai lần rồi OK",
             (("get_order",), ("get_payments",)), {"get_order": [UNAVAILABLE, UNAVAILABLE]}),
    Scenario("hung_call", "get_shipment treo quá call_timeout rồi OK",
             (("get_order",), ("get_shipment",)), {"get_shipment": [HANG]}),
    Scenario("full_outage", "get_payments 503 liên tục (vượt số lần retry)",
             (("get_order",), ("get_payments",)), {"get_payments": [UNAVAILABLE] * 10}),
    Scenario("not_found", "get_order báo not found: không được retry",
             (("get_order",), ("get_order",)), {"get_order": [NOT_FOUND]}),
    Scenario("bad_response", "get_payments trả response sai contract",
             (("get_order",), ("get_payments",)), {"get_payments": [BAD_RESPONSE]}),
    Scenario("duplicate_calls", "3 agent cùng gọi get_order (song song + tuần tự)",
             (("get_order", "get_order", "get_order"), ("get_order",), ("get_payments",))),
    Scenario("llm_primary_down", "LLM chính lỗi, LLM phụ trả lời đúng",
             (("get_order",),),
             llm_script={"primary": [LLMError("overloaded")],
                         "secondary": ['{"primary_issue": "canceled_order_paid"}']}),
    Scenario("llm_bad_json", "LLM chính trả JSON hỏng, LLM phụ OK",
             (("get_order",),),
             llm_script={"primary": ["xin lỗi, tôi không chắc"],
                         "secondary": ['{"primary_issue": "canceled_order_paid"}']}),
    Scenario("llm_all_down", "Mọi LLM đều lỗi: dùng rule fallback",
             (("get_order",),),
             llm_script={"primary": [LLMError("500")], "secondary": [TimeoutError()]}),
)

FAST_POLICY = RetryPolicy(max_attempts=3, base_delay=0.001, max_delay=0.005, call_timeout=0.2)


@dataclass
class RunReport:
    mode: str
    outcome: str  # OK | CRASH | FALLBACK
    detail: str
    server_calls: int
    retries: int = 0
    cache_hits: int = 0
    llm_provider: str | None = None
    seconds: float = 0.0


def _rule_classify() -> dict[str, str]:
    return {"primary_issue": "insufficient_evidence"}


async def _llm_step(scenario: Scenario, resilient: bool) -> str | None:
    if scenario.llm_script is None:
        return None
    primary = FakeLLMProvider("primary", list(scenario.llm_script.get("primary", [])))
    secondary = FakeLLMProvider("secondary", list(scenario.llm_script.get("secondary", [])))
    validator = json_object_validator("primary_issue")
    if not resilient:
        return validator(await primary.complete(system="classify", prompt="case"))["primary_issue"]
    gateway = LLMGateway([primary, secondary], timeout=0.2)
    result = await gateway.complete(
        system="classify", prompt="case", validate=validator, fallback=_rule_classify
    )
    return result.provider


async def run_naive(scenario: Scenario) -> RunReport:
    gateway = SimulatedEvidenceGateway(scenario.faults, hang_seconds=0.5)
    started = time.perf_counter()
    try:
        for group in scenario.calls:
            await asyncio.gather(*(gateway.call(t, case_id=SIM_CASE_ID) for t in group))
        provider = await _llm_step(scenario, resilient=False)
    except Exception as exc:  # what the starter does today: the whole run stops
        return RunReport("naive", "CRASH", f"{type(exc).__name__}: {exc}"[:70],
                         gateway.server_calls, seconds=time.perf_counter() - started)
    return RunReport("naive", "OK", "", gateway.server_calls, llm_provider=provider and "primary",
                     seconds=time.perf_counter() - started)


async def run_resilient(scenario: Scenario) -> RunReport:
    inner = SimulatedEvidenceGateway(scenario.faults, hang_seconds=0.5)

    async def no_sleep(_: float) -> None:
        await asyncio.sleep(0)

    gateway = ResilientGateway(inner, FAST_POLICY, sleep=no_sleep)
    started = time.perf_counter()
    refs: list[str] = []
    outcome, detail = "OK", ""
    try:
        for group in scenario.calls:
            results = await asyncio.gather(
                *(gateway.call(t, case_id=SIM_CASE_ID) for t in group)
            )
            refs.extend(r["evidence_ref"] for r in results)
    except GatewayError as exc:
        output = insufficient_evidence_output(SIM_CASE_ID, reason=f"TOOL_{exc.kind}",
                                              evidence_refs=refs)
        outcome = "FALLBACK"
        detail = f"{exc.kind} -> {output['assessment']['primary_issue']}"
    provider = await _llm_step(scenario, resilient=True)
    if provider == "rule_fallback":
        outcome, detail = "FALLBACK", "LLM down -> rule"
    stats = gateway.stats
    return RunReport("resilient", outcome, detail, inner.server_calls, stats.retries,
                     stats.cache_hits + stats.inflight_joins, provider,
                     time.perf_counter() - started)


async def run_all() -> list[tuple[Scenario, RunReport, RunReport]]:
    return [(s, await run_naive(s), await run_resilient(s)) for s in SCENARIOS]


def format_report(rows: list[tuple[Scenario, RunReport, RunReport]]) -> str:
    header = (f"{'scenario':<18} {'naive':<7} {'calls':>5} | {'resilient':<9} {'calls':>5} "
              f"{'retry':>5} {'dedup':>5} {'llm':<13} detail")
    lines = [header, "-" * len(header)]
    for scenario, naive, res in rows:
        lines.append(
            f"{scenario.name:<18} {naive.outcome:<7} {naive.server_calls:>5} | "
            f"{res.outcome:<9} {res.server_calls:>5} {res.retries:>5} {res.cache_hits:>5} "
            f"{(res.llm_provider or '-'):<13} "
            f"{res.detail or (naive.detail and 'naive: ' + naive.detail)}"
        )
    return "\n".join(lines)

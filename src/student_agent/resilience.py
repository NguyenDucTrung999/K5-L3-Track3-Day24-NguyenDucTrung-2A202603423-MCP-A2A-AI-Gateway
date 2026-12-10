"""Idempotent, bounded-retry wrapper around the MCP Evidence Gateway.

The MCP server does not accept an idempotency key, and every call it receives is audited and
gets a fresh ``evidence_ref``. Idempotency is therefore enforced on the client: one logical
request ``(case_id, tool, arguments)`` reaches the server at most once per successful result,
and concurrent duplicates share one in-flight call.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

import httpx2
from mcp.shared.exceptions import MCPError


class ErrorKind(StrEnum):
    TRANSIENT = "transient"  # timeout, network, 5xx, rate limit: safe to retry
    NOT_FOUND = "not_found"  # entity missing at the source: never retry
    INVALID_REQUEST = "invalid_request"  # wrong tool/arguments: a bug, never retry
    INVALID_RESPONSE = "invalid_response"  # response broke the evidence contract


PERMANENT_KINDS = frozenset({ErrorKind.NOT_FOUND, ErrorKind.INVALID_REQUEST})

# Update these after reading the real server's error messages (`day24 run` prints failures).
TRANSIENT_MARKERS = (
    "timeout", "timed out", "temporarily", "unavailable", "rate limit", "too many requests",
    "429", "502", "503", "504", "try again", "connection", "overloaded",
)
NOT_FOUND_MARKERS = ("not found", "not_found", "no such", "does not exist", "unknown order")


class GatewayError(RuntimeError):
    def __init__(
        self, kind: ErrorKind, tool_name: str, message: str, *, attempts: int, key: str
    ) -> None:
        super().__init__(f"{tool_name} [{kind}] after {attempts} attempt(s): {message}")
        self.kind = kind
        self.tool_name = tool_name
        self.attempts = attempts
        self.idempotency_key = key


class EvidenceSource(Protocol):
    async def list_tools(self) -> list[str]: ...

    async def call(self, tool_name: str, *, case_id: str, **arguments: str) -> dict[str, Any]: ...


def idempotency_key(case_id: str, tool_name: str, arguments: dict[str, Any]) -> str:
    """Stable key for one logical request. ``case_id`` is part of it, so keys never cross cases."""
    canonical = json.dumps(
        {"case_id": case_id, "tool": tool_name, "args": arguments},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return "idem_" + hashlib.sha256(canonical.encode()).hexdigest()[:32]


def classify(exc: BaseException) -> ErrorKind | None:
    """Map an exception to an ErrorKind; ``None`` means a programming error to re-raise."""
    if isinstance(exc, TimeoutError | ConnectionError | httpx2.TransportError):
        return ErrorKind.TRANSIENT
    if isinstance(exc, httpx2.HTTPStatusError):
        status = exc.response.status_code
        if status == 404:
            return ErrorKind.NOT_FOUND
        return ErrorKind.TRANSIENT if status == 429 or status >= 500 else ErrorKind.INVALID_REQUEST
    if isinstance(exc, MCPError | RuntimeError):
        text = str(exc).lower()
        if any(marker in text for marker in NOT_FOUND_MARKERS):
            return ErrorKind.NOT_FOUND
        if any(marker in text for marker in TRANSIENT_MARKERS):
            return ErrorKind.TRANSIENT
        return ErrorKind.INVALID_REQUEST
    if isinstance(exc, ValueError):  # ContractError, JSON decode: evidence contract broken
        return ErrorKind.INVALID_RESPONSE
    return None


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay: float = 0.5
    max_delay: float = 8.0
    jitter: float = 0.25
    call_timeout: float = 60.0

    def delay(self, attempt: int, rng: random.Random) -> float:
        """Exponential backoff with jitter for the wait after failed ``attempt`` (1-based)."""
        raw = min(self.max_delay, self.base_delay * 2 ** (attempt - 1))
        return raw * (1 + rng.uniform(-self.jitter, self.jitter))


@dataclass
class GatewayStats:
    requests: int = 0  # logical calls made by agents
    server_calls: int = 0  # calls that actually reached the MCP server
    cache_hits: int = 0
    inflight_joins: int = 0
    retries: int = 0
    failures: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "requests": self.requests, "server_calls": self.server_calls,
            "cache_hits": self.cache_hits, "inflight_joins": self.inflight_joins,
            "retries": self.retries, "failures": dict(self.failures),
        }


@dataclass(frozen=True)
class ToolOutcome:
    """Non-raising result, for agents that degrade instead of failing the case."""

    ok: bool
    evidence: dict[str, Any] | None
    error_kind: ErrorKind | None
    message: str | None
    idempotency_key: str


class ResilientGateway:
    def __init__(
        self,
        inner: EvidenceSource,
        policy: RetryPolicy | None = None,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._inner = inner
        self.policy = policy or RetryPolicy()
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._results: dict[str, dict[str, Any] | GatewayError] = {}
        self._inflight: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._key_case: dict[str, str] = {}
        self._tools: list[str] | None = None
        self.stats = GatewayStats()

    async def list_tools(self) -> list[str]:
        if self._tools is None:
            self._tools = await self._inner.list_tools()
        return list(self._tools)

    async def call(self, tool_name: str, *, case_id: str, **arguments: str) -> dict[str, Any]:
        self.stats.requests += 1
        key = idempotency_key(case_id, tool_name, arguments)
        cached = self._results.get(key)
        if cached is not None:
            self.stats.cache_hits += 1
            if isinstance(cached, GatewayError):
                raise cached
            return copy.deepcopy(cached)
        pending = self._inflight.get(key)
        if pending is not None:
            self.stats.inflight_joins += 1
            return copy.deepcopy(await asyncio.shield(pending))

        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        future.add_done_callback(lambda done: done.cancelled() or done.exception())
        self._inflight[key] = future
        self._key_case[key] = case_id
        try:
            evidence = await self._call_with_retry(tool_name, case_id, arguments, key)
        except GatewayError as exc:
            if exc.kind in PERMANENT_KINDS:
                self._results[key] = exc  # negative cache: do not ask the server again
            self.stats.failures[exc.kind] = self.stats.failures.get(exc.kind, 0) + 1
            future.set_exception(exc)
            raise
        except BaseException as exc:
            future.set_exception(exc)
            raise
        else:
            self._results[key] = evidence
            future.set_result(evidence)
            return copy.deepcopy(evidence)
        finally:
            self._inflight.pop(key, None)

    async def try_call(self, tool_name: str, *, case_id: str, **arguments: str) -> ToolOutcome:
        key = idempotency_key(case_id, tool_name, arguments)
        try:
            evidence = await self.call(tool_name, case_id=case_id, **arguments)
        except GatewayError as exc:
            return ToolOutcome(False, None, exc.kind, str(exc), key)
        return ToolOutcome(True, evidence, None, None, key)

    def forget_case(self, case_id: str) -> None:
        """Drop cached results of a finished case; evidence is never reused across cases."""
        for key in [k for k, owner in self._key_case.items() if owner == case_id]:
            self._results.pop(key, None)
            self._key_case.pop(key, None)

    async def _call_with_retry(
        self, tool_name: str, case_id: str, arguments: dict[str, str], key: str
    ) -> dict[str, Any]:
        attempts = self.policy.max_attempts
        for attempt in range(1, attempts + 1):
            try:
                self.stats.server_calls += 1
                return await asyncio.wait_for(
                    self._inner.call(tool_name, case_id=case_id, **arguments),
                    timeout=self.policy.call_timeout,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                kind = classify(exc)
                if kind is None:
                    raise
                if kind is not ErrorKind.TRANSIENT or attempt == attempts:
                    message = str(exc) or type(exc).__name__
                    raise GatewayError(
                        kind, tool_name, message, attempts=attempt, key=key
                    ) from exc
                self.stats.retries += 1
                await self._sleep(self.policy.delay(attempt, self._rng))
        raise AssertionError("unreachable")

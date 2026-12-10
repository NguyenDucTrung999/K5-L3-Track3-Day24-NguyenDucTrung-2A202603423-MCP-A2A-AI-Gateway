"""Mock MCP Evidence Gateway: same evidence envelope, Bearer auth, per-case scope and audit.

Run: ``day24 mock-server`` (reads ``mock-data/world.json``, listens on 127.0.0.1:8001/mcp).
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import random
import secrets
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import MOCK_REF_PREFIX
from .world import ScopeError, World

ASGIApp = Callable[[dict[str, Any], Callable[..., Awaitable[Any]], Callable[..., Awaitable[Any]]],
                   Awaitable[None]]

_team: contextvars.ContextVar[str | None] = contextvars.ContextVar("mock_team", default=None)

POLICY_TOPICS = ("refund", "late_delivery", "refund_sla", "payments", "data_sources")


def team_id(api_key: str) -> str:
    return "team_" + hashlib.sha256(api_key.encode()).hexdigest()[:12]


def _hash(data: Any) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(raw.encode()).hexdigest()


class TransientFault(RuntimeError):
    pass


class EvidenceService:
    """Tool logic, independent of transport so it can be unit-tested directly."""

    def __init__(
        self,
        world: World,
        audit_path: Path | None,
        *,
        fault_rate: float = 0.0,
        latency_ms: int = 0,
        seed: int | None = None,
    ) -> None:
        self.world = world
        self.audit_path = audit_path
        self.fault_rate = fault_rate
        self.latency_ms = latency_ms
        self._rng = random.Random(seed)
        self.run_id = "run_" + secrets.token_hex(6)
        if audit_path:
            audit_path.parent.mkdir(parents=True, exist_ok=True)

    async def respond(
        self, tool: str, domain: str, case_id: str, args: dict[str, str],
        lookup: Callable[[], tuple[Any, bool]],
    ) -> dict[str, Any]:
        team = _team.get() or "team_local"
        record: dict[str, Any] = {
            "at": datetime.now(UTC).isoformat().replace("+00:00", "Z"), "run_id": self.run_id,
            "team": team, "case_id": case_id, "tool": tool, "args": args, "domain": domain,
        }
        try:
            if self.latency_ms:
                await asyncio.sleep(self.latency_ms / 1000)
            if self.fault_rate and self._rng.random() < self.fault_rate:
                raise TransientFault("503 service unavailable, try again")
            data, found = lookup()
        except (ScopeError, TransientFault, KeyError) as exc:
            message = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
            record.update(outcome="error", error=message)
            self._audit(record)
            raise ToolError(message) from exc  # anticipated: the client sees the message
        evidence: dict[str, Any] = {
            "schema_version": "day24-mcp-evidence-v1",
            "evidence_ref": MOCK_REF_PREFIX + secrets.token_urlsafe(24),
            "result_hash": _hash(data),
            "domain": domain,
            "data": data,
        }
        if not found:
            evidence["warnings"] = ["entity not found in source system"]
        record.update(outcome="ok" if found else "not_found",
                      evidence_ref=evidence["evidence_ref"], result_hash=evidence["result_hash"])
        self._audit(record)
        return evidence

    def _audit(self, record: dict[str, Any]) -> None:
        if self.audit_path:
            with self.audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    # --- lookups -------------------------------------------------------------------------
    def order(self, case_id: str, order_id: str) -> tuple[Any, bool]:
        self.world.require(case_id, "order", order_id)
        order = self.world.data["orders"].get(order_id)
        return (order or {"order_id": order_id, "found": False}), order is not None

    def per_order(self, table: str, key: str, case_id: str, order_id: str) -> tuple[Any, bool]:
        self.world.require(case_id, "order", order_id)
        exists = order_id in self.world.data["orders"]
        rows = self.world.data[table].get(order_id, [])
        return {"order_id": order_id, "found": exists, key: rows}, exists

    def shipment(self, case_id: str, order_id: str) -> tuple[Any, bool]:
        self.world.require(case_id, "order", order_id)
        shipment = self.world.data["shipments"].get(order_id)
        return (shipment or {"order_id": order_id, "found": False}), shipment is not None

    def entity(self, kind: str, table: str, case_id: str, entity_id: str) -> tuple[Any, bool]:
        self.world.require(case_id, kind, entity_id)
        row = self.world.data[table].get(entity_id)
        return (row or {f"{kind}_id": entity_id, "found": False}), row is not None

    def policy(self, case_id: str, topic: str) -> tuple[Any, bool]:
        self.world.scope(case_id)  # validates the case
        if topic not in self.world.data["policies"]:
            topics = sorted(self.world.data["policies"])
            raise KeyError(f"unknown policy topic {topic!r}; topics: {topics}")
        return {"topic": topic, **self.world.data["policies"][topic]}, True


def build_server(service: EvidenceService) -> MCPServer:
    server = MCPServer(
        "day24-mock-evidence-gateway",
        instructions="Mock evidence gateway. Every tool needs the case_id of the case under "
        "investigation; entities outside that case are refused.",
    )

    @server.tool(description="Order header: status, timestamps, customer_id.")
    async def get_order(case_id: str, order_id: str) -> dict[str, Any]:
        return await service.respond("get_order", "order", case_id, {"order_id": order_id},
                                     lambda: service.order(case_id, order_id))

    @server.tool(description="Order items: item_id, product_id, seller_id, price, freight_value, "
                 "shipping_limit_date.")
    async def get_order_items(case_id: str, order_id: str) -> dict[str, Any]:
        return await service.respond(
            "get_order_items", "item", case_id, {"order_id": order_id},
            lambda: service.per_order("items", "items", case_id, order_id))

    @server.tool(description="Payment captures of an order (payment_reference, type, value, "
                 "status).")
    async def get_payments(case_id: str, order_id: str) -> dict[str, Any]:
        return await service.respond(
            "get_payments", "payment", case_id, {"order_id": order_id},
            lambda: service.per_order("payments", "payments", case_id, order_id))

    @server.tool(description="Shipment and carrier tracking of an order.")
    async def get_shipment(case_id: str, order_id: str) -> dict[str, Any]:
        return await service.respond("get_shipment", "shipment", case_id, {"order_id": order_id},
                                     lambda: service.shipment(case_id, order_id))

    @server.tool(description="Refunds issued for an order and their processing status.")
    async def get_refunds(case_id: str, order_id: str) -> dict[str, Any]:
        return await service.respond(
            "get_refunds", "refund", case_id, {"order_id": order_id},
            lambda: service.per_order("refunds", "refunds", case_id, order_id))

    @server.tool(description="Seller profile.")
    async def get_seller(case_id: str, seller_id: str) -> dict[str, Any]:
        return await service.respond(
            "get_seller", "seller", case_id, {"seller_id": seller_id},
            lambda: service.entity("seller", "sellers", case_id, seller_id))

    @server.tool(description="Customer profile.")
    async def get_customer(case_id: str, customer_id: str) -> dict[str, Any]:
        return await service.respond(
            "get_customer", "customer", case_id, {"customer_id": customer_id},
            lambda: service.entity("customer", "customers", case_id, customer_id))

    @server.tool(description="Product details.")
    async def get_product(case_id: str, product_id: str) -> dict[str, Any]:
        return await service.respond(
            "get_product", "product", case_id, {"product_id": product_id},
            lambda: service.entity("product", "products", case_id, product_id))

    @server.tool(description="Business policy by topic: " + ", ".join(POLICY_TOPICS) + ".")
    async def get_policy(case_id: str, topic: str) -> dict[str, Any]:
        return await service.respond("get_policy", "policy", case_id, {"topic": topic},
                                     lambda: service.policy(case_id, topic))

    return server


def bearer_auth(app: ASGIApp, api_keys: Iterable[str]) -> ASGIApp:
    """Reject requests without a known ``Authorization: Bearer sk-team-...`` header."""
    keys = {key: team_id(key) for key in api_keys}

    async def wrapped(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        header = dict(scope.get("headers") or []).get(b"authorization", b"").decode()
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        team = keys.get(token)
        if team is None:
            body = b'{"error":"invalid or missing team API key"}'
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"www-authenticate", b"Bearer")]})
            await send({"type": "http.response.body", "body": body})
            return
        reset = _team.set(team)
        try:
            await app(scope, receive, send)
        finally:
            _team.reset(reset)

    return wrapped


def build_app(service: EvidenceService, api_keys: Iterable[str]) -> ASGIApp:
    server = build_server(service)
    # Stateless JSON mode: every request is self-contained, so the team identity set by the
    # auth wrapper is the one seen by the tool handler of that request.
    inner = server.streamable_http_app(stateless_http=True, json_response=True)
    return bearer_auth(inner, api_keys)


def serve(service: EvidenceService, api_keys: list[str], host: str, port: int) -> None:
    import uvicorn

    uvicorn.run(build_app(service, api_keys), host=host, port=port, log_level="warning")

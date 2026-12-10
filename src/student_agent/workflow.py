"""Multi-agent L3A complaint investigation workflow.

Coordinator dispatches domain-scoped specialist agents (order-agent, payment-agent,
shipment-agent, refund-agent, policy-agent) over ResilientGateway, then runs a
deterministic verifier before finalizing each case output.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from . import OUTPUT_SCHEMA_VERSION
from .fallback import FALLBACK_CONFIDENCE
from .resilience import ResilientGateway, ToolOutcome
from .trace import TraceWriter


class CaseTraceHelper:
    """Helper to emit structured observable trace events and track case-owned refs."""

    def __init__(self, case_id: str, trace: TraceWriter) -> None:
        self.case_id = case_id
        self.trace = trace
        self.owned_refs: list[str] = []
        self.consumed_refs: set[str] = set()

    def assign(self, target: str, decision_code: str) -> None:
        self.trace.emit(
            case_id=self.case_id,
            event_type="task_assigned",
            actor="coordinator",
            target=target,
            decision_code=decision_code,
        )

    def consume(self, actor: str, tool_name: str, evidence: dict[str, Any]) -> str:
        ref = str(evidence["evidence_ref"])
        if ref not in self.owned_refs:
            self.owned_refs.append(ref)
        self.consumed_refs.add(ref)
        self.trace.emit(
            case_id=self.case_id,
            event_type="tool_result_consumed",
            actor=actor,
            tool_name=tool_name,
            evidence_refs=[ref],
        )
        return ref

    def handoff(self, actor: str, decision_code: str) -> None:
        self.trace.emit(
            case_id=self.case_id,
            event_type="handoff",
            actor=actor,
            target="coordinator",
            decision_code=decision_code,
        )

    def policy_decided(self, decision_code: str, refs: list[str]) -> None:
        self.trace.emit(
            case_id=self.case_id,
            event_type="policy_decided",
            actor="policy-agent",
            decision_code=decision_code,
            evidence_refs=refs[:20],
        )

    def verification_completed(self, decision_code: str, refs: list[str]) -> None:
        self.trace.emit(
            case_id=self.case_id,
            event_type="verification_completed",
            actor="verifier",
            decision_code=decision_code,
            evidence_refs=refs[:20],
        )


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _date_str(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip()[:10]


def _classify_complaint_intent(message: str) -> str:
    """Rule-based triage of the customer's claim (never trusted as fact)."""
    m = message.lower()
    if any(
        k in m
        for k in (
            "twice",
            "duplicate",
            "double charge",
            "more than one charge",
            "two charges",
            "charged more",
            "does not match",
            "overcharged",
            "split",
            "several payments",
            "same charge",
        )
    ):
        return "payment"
    if any(
        k in m
        for k in (
            "haven't received my refund",
            "still waiting for my refund",
            "refund failed",
            "refund pending",
            "where is my refund",
        )
    ):
        return "refund"
    if any(k in m for k in ("out of stock", "unavailable")):
        return "unavailable"
    if any(k in m for k in ("canceled", "cancelled")):
        return "canceled"
    if any(
        k in m
        for k in (
            "late",
            "arrived",
            "delivered",
            "promised date",
            "delayed",
            "delay",
            "shipping",
            "package",
            "never received",
        )
    ):
        return "delivery"
    return "general"


async def _call_and_consume(
    gateway: ResilientGateway,
    tracker: CaseTraceHelper,
    actor: str,
    tool_name: str,
    **kwargs: str,
) -> tuple[ToolOutcome, str | None]:
    outcome = await gateway.try_call(tool_name, case_id=tracker.case_id, **kwargs)
    if outcome.ok and outcome.evidence is not None:
        ref = tracker.consume(actor, tool_name, outcome.evidence)
        return outcome, ref
    return outcome, None


def _find_duplicate_capture(payments: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the duplicate captured payment if two captures share authorization_id and amount."""
    seen: set[tuple[str, float]] = set()
    for p in payments:
        if p.get("status") != "captured":
            continue
        auth = str(p.get("authorization_id") or "")
        val = round(float(p.get("payment_value") or 0.0), 2)
        if not auth:
            continue
        key = (auth, val)
        if key in seen:
            return p
        seen.add(key)
    return None


def _verify_output(output: dict[str, Any], tracker: CaseTraceHelper) -> dict[str, Any]:
    """Enforce deterministic invariants before finalizing the case."""
    issues: list[str] = []

    # 1. Evidence ownership: only keep refs actually received and consumed in this case
    owned_set = set(tracker.owned_refs)
    cited = [r for r in output["evidence_refs"] if r in owned_set]
    if len(cited) != len(output["evidence_refs"]):
        issues.append("UNOWNED_REF_REMOVED")
    output["evidence_refs"] = list(dict.fromkeys(cited))[:30]

    # 2. Financial consistency
    fin = output["financial_resolution"]
    lines = fin["refund_lines"]
    line_sum = round(sum(float(line["amount_brl"]) for line in lines), 2)
    rec = round(float(fin["recommended_refund_brl"]), 2)
    if abs(line_sum - rec) > 0.01:
        fin["recommended_refund_brl"] = line_sum
        issues.append("REFUND_SUM_ADJUSTED")
    else:
        fin["recommended_refund_brl"] = rec

    status = output["assessment"]["case_status"]
    primary = output["assessment"]["primary_issue"]

    if status == "no_action" and fin["recommended_refund_brl"] > 0:
        fin["recommended_refund_brl"] = 0.0
        fin["refund_lines"] = []
        issues.append("NO_ACTION_ZEROED")

    if primary == "insufficient_evidence":
        output["assessment"]["case_status"] = "needs_investigation"
        output["assessment"]["confidence"] = min(float(output["assessment"]["confidence"]), 0.3)
        fin["recommended_refund_brl"] = 0.0
        fin["refund_lines"] = []

    if (
        output["assessment"]["case_status"] == "action_required"
        and not output["resolution_actions"]
    ):
        output["resolution_actions"] = ["ESCALATE_TO_MANUAL_REVIEW"]
        issues.append("ADDED_DEFAULT_ACTION")

    # 3. Deduplicate actions and entity IDs
    output["resolution_actions"] = list(dict.fromkeys(output["resolution_actions"]))[:8]
    for k, v in output["affected_entities"].items():
        output["affected_entities"][k] = list(dict.fromkeys(str(x) for x in v if x))[:20]

    # 4. Confidence bounds
    conf = float(output["assessment"]["confidence"])
    output["assessment"]["confidence"] = round(max(0.0, min(1.0, conf)), 2)

    decision_code = "PASS" if not issues else f"ADJUSTED_{issues[0]}"
    tracker.verification_completed(decision_code, output["evidence_refs"])
    return output


def _build_output(
    case_id: str,
    primary_issue: str,
    case_status: str,
    confidence: float,
    entities: dict[str, list[str]],
    cause_code: str,
    party_type: str,
    party_id: str | None,
    evidence_refs: list[str],
    data_conflicts: list[dict[str, Any]],
    refund_lines: list[dict[str, Any]],
    resolution_actions: list[str],
) -> dict[str, Any]:
    total_refund = round(sum(float(line["amount_brl"]) for line in refund_lines), 2)
    return {
        "schema_version": OUTPUT_SCHEMA_VERSION,
        "case_id": case_id,
        "assessment": {
            "primary_issue": primary_issue,
            "case_status": case_status,
            "confidence": confidence,
        },
        "affected_entities": entities,
        "root_cause_analysis": {
            "ranked_causes": [{"cause_code": cause_code, "rank": 1}],
            "responsible_parties": [{"party_type": party_type, "party_id": party_id}],
        },
        "evidence_refs": evidence_refs,
        "data_conflicts": data_conflicts,
        "financial_resolution": {
            "currency": "BRL",
            "recommended_refund_brl": total_refund,
            "refund_lines": refund_lines,
        },
        "resolution_actions": resolution_actions,
    }


def _resolve_refund_records(
    case_id: str,
    order_id: str,
    refunds: list[dict[str, Any]],
    entities: dict[str, list[str]],
    cited_refs: list[str],
    data_conflicts: list[dict[str, Any]],
) -> dict[str, Any] | None:
    latest = refunds[-1]
    r_status = str(latest.get("status") or "").lower()
    r_amount = round(float(latest.get("amount_brl") or latest.get("amount") or 0.0), 2)
    r_id = str(latest.get("refund_id") or order_id)
    if r_status == "failed":
        return _build_output(
            case_id,
            "refund_failed",
            "action_required",
            0.95,
            entities,
            "REFUND_GATEWAY_FAILURE",
            "payment_provider",
            None,
            cited_refs,
            data_conflicts,
            [{"reason_code": "REISSUE_FAILED_REFUND", "amount_brl": r_amount, "entity_id": r_id}],
            ["REISSUE_REFUND"],
        )
    if r_status in ("pending", "processing", "initiated"):
        return _build_output(
            case_id,
            "refund_pending",
            "no_action",
            0.94,
            entities,
            "REFUND_WITHIN_SLA",
            "platform",
            None,
            cited_refs,
            data_conflicts,
            [],
            ["INFORM_CUSTOMER_SLA"],
        )
    return None


def _build_insufficient(
    case_id: str,
    order_id: str | None,
    cause_code: str,
    refs: list[str],
    confidence: float = FALLBACK_CONFIDENCE,
) -> dict[str, Any]:
    return {
        "schema_version": OUTPUT_SCHEMA_VERSION,
        "case_id": case_id,
        "assessment": {
            "primary_issue": "insufficient_evidence",
            "case_status": "needs_investigation",
            "confidence": confidence,
        },
        "affected_entities": {
            "order_ids": [order_id] if order_id else [],
            "item_ids": [],
            "seller_ids": [],
            "payment_references": [],
            "shipment_ids": [],
        },
        "root_cause_analysis": {
            "ranked_causes": [{"cause_code": cause_code, "rank": 1}],
            "responsible_parties": [{"party_type": "unknown", "party_id": None}],
        },
        "evidence_refs": list(dict.fromkeys(refs))[:30],
        "data_conflicts": [],
        "financial_resolution": {
            "currency": "BRL",
            "recommended_refund_brl": 0.0,
            "refund_lines": [],
        },
        "resolution_actions": ["ESCALATE_TO_MANUAL_REVIEW"],
    }


async def solve_case(
    case: dict[str, Any], gateway: ResilientGateway, trace: TraceWriter
) -> dict[str, Any]:
    """Investigate an e-commerce complaint using domain-scoped specialist agents."""
    cid = str(case["case_id"])
    order_ids = case.get("referenced_order_ids") or []
    order_id = str(order_ids[0]) if order_ids else None
    customer_id = str(case.get("customer_id") or "")
    intent = _classify_complaint_intent(str(case.get("customer_message") or ""))
    tracker = CaseTraceHelper(cid, trace)

    if not order_id:
        draft = _build_insufficient(cid, None, "NO_ORDER_ID_REFERENCED", [])
        return _verify_output(draft, tracker)

    # 1. Order Agent: fetch order record
    tracker.assign("order-agent", "LOOKUP_ORDER")
    order_out, order_ref = await _call_and_consume(
        gateway, tracker, "order-agent", "get_order", order_id=order_id
    )
    if not order_out.ok or order_out.evidence is None:
        tracker.handoff("order-agent", f"ORDER_TOOL_{str(order_out.error_kind or 'ERROR').upper()}")
        draft = _build_insufficient(cid, order_id, "ORDER_SOURCE_UNAVAILABLE", tracker.owned_refs)
        return _verify_output(draft, tracker)

    order_data = order_out.evidence["data"]
    if not order_data.get("found", True):
        tracker.handoff("order-agent", "ORDER_NOT_FOUND")
        draft = _build_insufficient(cid, order_id, "ORDER_NOT_FOUND", tracker.owned_refs)
        return _verify_output(draft, tracker)

    tracker.handoff("order-agent", "ORDER_FOUND")

    order_status = str(order_data.get("order_status") or "").lower()
    entities: dict[str, list[str]] = {
        "order_ids": [order_id],
        "item_ids": [],
        "seller_ids": [],
        "payment_references": [],
        "shipment_ids": [],
    }
    cited_refs: list[str] = [order_ref] if order_ref else []
    data_conflicts: list[dict[str, Any]] = []

    # Helper to fetch items when needed
    async def fetch_items() -> list[dict[str, Any]]:
        tracker.assign("order-agent", "LOOKUP_ORDER_ITEMS")
        out, ref = await _call_and_consume(
            gateway, tracker, "order-agent", "get_order_items", order_id=order_id
        )
        if not out.ok or out.evidence is None:
            tracker.handoff("order-agent", "ITEMS_UNAVAILABLE")
            return []
        if ref:
            cited_refs.append(ref)
        items_data = out.evidence["data"]
        if not items_data.get("found", True):
            tracker.handoff("order-agent", "ITEMS_NOT_FOUND")
            return []
        items = list(items_data.get("items") or [])
        for it in items:
            if it.get("item_id"):
                entities["item_ids"].append(str(it["item_id"]))
            if it.get("seller_id"):
                entities["seller_ids"].append(str(it["seller_id"]))
        tracker.handoff("order-agent", "ITEMS_FOUND")
        return items

    # Helper to fetch payments
    async def fetch_payments() -> tuple[list[dict[str, Any]], bool]:
        tracker.assign("payment-agent", "CHECK_PAYMENTS")
        out, ref = await _call_and_consume(
            gateway, tracker, "payment-agent", "get_payments", order_id=order_id
        )
        if not out.ok or out.evidence is None:
            tracker.handoff("payment-agent", "PAYMENTS_UNAVAILABLE")
            return [], False
        if ref:
            cited_refs.append(ref)
        pdata = out.evidence["data"]
        if not pdata.get("found", True):
            tracker.handoff("payment-agent", "PAYMENTS_NOT_FOUND")
            return [], False
        payments = list(pdata.get("payments") or [])
        for p in payments:
            if p.get("payment_reference"):
                entities["payment_references"].append(str(p["payment_reference"]))
        tracker.handoff("payment-agent", "PAYMENTS_FOUND")
        return payments, True

    # Helper to fetch refunds
    async def fetch_refunds() -> tuple[list[dict[str, Any]], bool]:
        tracker.assign("refund-agent", "CHECK_REFUNDS")
        out, ref = await _call_and_consume(
            gateway, tracker, "refund-agent", "get_refunds", order_id=order_id
        )
        if not out.ok or out.evidence is None:
            tracker.handoff("refund-agent", "REFUNDS_UNAVAILABLE")
            return [], False
        if ref:
            cited_refs.append(ref)
        rdata = out.evidence["data"]
        if not rdata.get("found", True):
            tracker.handoff("refund-agent", "REFUNDS_NOT_FOUND")
            return [], False
        refunds = list(rdata.get("refunds") or [])
        tracker.handoff("refund-agent", "REFUNDS_FOUND")
        return refunds, True

    # Helper to fetch shipment
    async def fetch_shipment() -> tuple[dict[str, Any] | None, bool]:
        tracker.assign("shipment-agent", "CHECK_SHIPMENT")
        out, ref = await _call_and_consume(
            gateway, tracker, "shipment-agent", "get_shipment", order_id=order_id
        )
        if not out.ok or out.evidence is None:
            tracker.handoff("shipment-agent", "SHIPMENT_UNAVAILABLE")
            return None, False
        if ref:
            cited_refs.append(ref)
        sdata = out.evidence["data"]
        if not sdata.get("found", True):
            tracker.handoff("shipment-agent", "SHIPMENT_NOT_FOUND")
            return None, False
        if sdata.get("shipment_id"):
            entities["shipment_ids"].append(str(sdata["shipment_id"]))
        tracker.handoff("shipment-agent", "SHIPMENT_FOUND")
        return sdata, True

    # Helper to fetch policy
    async def fetch_policy(topic: str, decision_code: str) -> dict[str, Any] | None:
        tracker.assign("policy-agent", f"GET_POLICY_{topic.upper()}")
        out, ref = await _call_and_consume(
            gateway, tracker, "policy-agent", "get_policy", topic=topic
        )
        if not out.ok or out.evidence is None:
            tracker.handoff("policy-agent", "POLICY_UNAVAILABLE")
            return None
        if ref:
            cited_refs.append(ref)
            tracker.policy_decided(decision_code, [ref])
        tracker.handoff("policy-agent", "POLICY_LOADED")
        return dict(out.evidence["data"])

    # --- Branch A: Refund-related complaints or existing refunds ---
    if intent in ("refund", "refund_or_canceled"):
        refunds, ref_ok = await fetch_refunds()
        if ref_ok and refunds:
            await fetch_policy("refund_sla", "APPLY_REFUND_SLA")
            resolved = _resolve_refund_records(
                cid, order_id, refunds, entities, cited_refs, data_conflicts
            )
            if resolved is not None:
                return _verify_output(resolved, tracker)

    # --- Branch B: Canceled or Unavailable order ---
    if order_status in ("canceled", "unavailable"):
        if order_status == "unavailable":
            items = await fetch_items()
            if entities["seller_ids"]:
                tracker.assign("order-agent", "LOOKUP_SELLER")
                s_out, s_ref = await _call_and_consume(
                    gateway,
                    tracker,
                    "order-agent",
                    "get_seller",
                    seller_id=entities["seller_ids"][0],
                )
                if s_out.ok and s_ref:
                    cited_refs.append(s_ref)
                    tracker.handoff("order-agent", "SELLER_FOUND")
                else:
                    tracker.handoff("order-agent", "SELLER_UNAVAILABLE")
        else:
            items = []
        payments, pay_ok = await fetch_payments()
        if not pay_ok:
            draft = _build_insufficient(cid, order_id, "PAYMENTS_UNAVAILABLE", cited_refs)
            return _verify_output(draft, tracker)

        captured = [p for p in payments if p.get("status") == "captured"]
        total_captured = round(sum(float(p.get("payment_value") or 0.0) for p in captured), 2)

        # Check if there is a pending/failed refund even if intent wasn't explicitly refund
        if intent not in ("refund", "refund_or_canceled"):
            refunds, ref_ok = await fetch_refunds()
            if ref_ok and refunds:
                await fetch_policy("refund_sla", "APPLY_REFUND_SLA")
                resolved = _resolve_refund_records(
                    cid, order_id, refunds, entities, cited_refs, data_conflicts
                )
                if resolved is not None:
                    return _verify_output(resolved, tracker)

        await fetch_policy("refund", f"APPLY_REFUND_{order_status.upper()}")
        if total_captured > 0:
            primary_issue = (
                "canceled_order_paid" if order_status == "canceled" else "unavailable_order_paid"
            )
            cause = (
                "CANCELED_ORDER_STILL_CHARGED"
                if order_status == "canceled"
                else "UNAVAILABLE_ORDER_STILL_CHARGED"
            )
            reason = (
                "CANCELED_ORDER_CAPTURED"
                if order_status == "canceled"
                else "UNAVAILABLE_ORDER_CAPTURED"
            )
            seller_id = entities["seller_ids"][0] if entities["seller_ids"] else None
            party_type = "seller" if order_status == "unavailable" and seller_id else "platform"
            party_id = seller_id if party_type == "seller" else None
            draft = _build_output(
                cid,
                primary_issue,
                "action_required",
                0.95,
                entities,
                cause,
                party_type,
                party_id,
                cited_refs,
                data_conflicts,
                [{"reason_code": reason, "amount_brl": total_captured, "entity_id": order_id}],
                ["ISSUE_FULL_REFUND"],
            )
            return _verify_output(draft, tracker)

        # Canceled/unavailable with 0 captured -> unsupported_claim
        draft = _build_output(
            cid,
            "unsupported_claim",
            "no_action",
            0.9,
            entities,
            "NO_CAPTURED_PAYMENT",
            "customer",
            customer_id or None,
            cited_refs,
            data_conflicts,
            [],
            ["CLOSE_NO_ACTION"],
        )
        return _verify_output(draft, tracker)

    # --- Branch C: Payment complaints (duplicate, overcharge, split) ---
    if intent == "payment":
        items = await fetch_items()
        payments, pay_ok = await fetch_payments()
        if not pay_ok or not items:
            draft = _build_insufficient(cid, order_id, "PAYMENT_OR_ITEM_MISSING", cited_refs)
            return _verify_output(draft, tracker)

        await fetch_policy("payments", "APPLY_PAYMENTS_POLICY")
        captured = [p for p in payments if p.get("status") == "captured"]
        total_captured = round(sum(float(p.get("payment_value") or 0.0) for p in captured), 2)
        expected_total = round(
            sum(
                float(it.get("price") or 0.0) + float(it.get("freight_value") or 0.0)
                for it in items
            ),
            2,
        )

        dup = _find_duplicate_capture(payments)
        if dup is not None:
            dup_amt = round(float(dup.get("payment_value") or 0.0), 2)
            dup_ref = str(dup.get("payment_reference") or order_id)
            draft = _build_output(
                cid,
                "duplicate_charge",
                "action_required",
                0.96,
                entities,
                "DUPLICATE_CAPTURE",
                "payment_provider",
                None,
                cited_refs,
                data_conflicts,
                [
                    {
                        "reason_code": "DUPLICATE_CAPTURE_REFUND",
                        "amount_brl": dup_amt,
                        "entity_id": dup_ref,
                    }
                ],
                ["REFUND_DUPLICATE_CAPTURE"],
            )
            return _verify_output(draft, tracker)

        if total_captured > expected_total + 0.01:
            overcharge = round(total_captured - expected_total, 2)
            draft = _build_output(
                cid,
                "payment_mismatch",
                "action_required",
                0.95,
                entities,
                "PAYMENT_OVERCHARGE",
                "platform",
                None,
                cited_refs,
                data_conflicts,
                [
                    {
                        "reason_code": "PAYMENT_OVERCHARGE_REFUND",
                        "amount_brl": overcharge,
                        "entity_id": order_id,
                    }
                ],
                ["REFUND_OVERCHARGE"],
            )
            return _verify_output(draft, tracker)

        if len(captured) >= 2 and abs(total_captured - expected_total) <= 0.01:
            draft = _build_output(
                cid,
                "valid_split_payment",
                "no_action",
                0.95,
                entities,
                "VALID_SPLIT_PAYMENT",
                "customer",
                customer_id or None,
                cited_refs,
                data_conflicts,
                [],
                ["EXPLAIN_SPLIT_PAYMENT"],
            )
            return _verify_output(draft, tracker)

        # Single valid payment matching expected_total -> unsupported_claim
        draft = _build_output(
            cid,
            "unsupported_claim",
            "no_action",
            0.9,
            entities,
            "PAYMENT_MATCHES_ORDER_TOTAL",
            "customer",
            customer_id or None,
            cited_refs,
            data_conflicts,
            [],
            ["CLOSE_NO_ACTION"],
        )
        return _verify_output(draft, tracker)

    # --- Branch D: Delivery / general complaints ---
    items = await fetch_items()
    shipment, ship_ok = await fetch_shipment()
    if not ship_ok or shipment is None:
        draft = _build_insufficient(cid, order_id, "SHIPMENT_NOT_FOUND", cited_refs)
        return _verify_output(draft, tracker)

    await fetch_policy("late_delivery", "APPLY_LATE_DELIVERY_POLICY")

    order_deliv_day = _date_str(order_data.get("order_delivered_customer_date"))
    ship_deliv_day = _date_str(shipment.get("delivered_at"))

    if order_deliv_day and ship_deliv_day and order_deliv_day != ship_deliv_day:
        await fetch_policy("data_sources", "RESOLVE_DELIVERY_DATE_CONFLICT")
        data_conflicts.append(
            {
                "field": "delivered_at",
                "sources": ["order", "shipment"],
                "selected_source": "shipment",
                "resolution_code": "PREFER_CARRIER_TRACKING",
            }
        )

    actual_deliv_day = ship_deliv_day or order_deliv_day
    est_day = _date_str(shipment.get("estimated_delivery_date")) or _date_str(
        order_data.get("order_estimated_delivery_date")
    )

    if not actual_deliv_day or not est_day:
        draft = _build_insufficient(cid, order_id, "MISSING_DELIVERY_DATES", cited_refs)
        return _verify_output(draft, tracker)

    if actual_deliv_day <= est_day:
        draft = _build_output(
            cid,
            "unsupported_claim",
            "no_action",
            0.92 if not data_conflicts else 0.86,
            entities,
            "DELIVERED_ON_OR_BEFORE_ESTIMATE",
            "customer",
            customer_id or None,
            cited_refs,
            data_conflicts,
            [],
            ["CLOSE_NO_ACTION"],
        )
        return _verify_output(draft, tracker)

    # Late delivery: compute freight refund and seller vs logistics responsibility
    freight_total = round(sum(float(it.get("freight_value") or 0.0) for it in items), 2)
    handed_dt = _parse_dt(shipment.get("handed_to_carrier_at")) or _parse_dt(
        order_data.get("order_delivered_carrier_date")
    )
    limit_dts = [
        _parse_dt(it.get("shipping_limit_date"))
        for it in items
        if it.get("shipping_limit_date")
    ]
    latest_limit = max((dt for dt in limit_dts if dt is not None), default=None)

    seller_late = bool(handed_dt and latest_limit and handed_dt > latest_limit)
    if seller_late:
        primary_issue = "late_delivery_seller"
        cause_code = "SELLER_LATE_HANDOFF"
        party_type = "seller"
        party_id = entities["seller_ids"][0] if entities["seller_ids"] else None
        actions = ["REFUND_FREIGHT_FEE", "PENALIZE_SELLER"]
    else:
        primary_issue = "late_delivery_logistics"
        cause_code = "CARRIER_TRANSIT_DELAY"
        party_type = "logistics_provider"
        party_id = str(shipment.get("carrier_id") or "") or None
        actions = ["REFUND_FREIGHT_FEE", "ESCALATE_TO_CARRIER"]

    draft = _build_output(
        cid,
        primary_issue,
        "action_required",
        0.94 if not data_conflicts else 0.88,
        entities,
        cause_code,
        party_type,
        party_id,
        cited_refs,
        data_conflicts,
        [
            {
                "reason_code": "LATE_DELIVERY_FREIGHT_REFUND",
                "amount_brl": freight_total,
                "entity_id": order_id,
            }
        ],
        actions,
    )
    return _verify_output(draft, tracker)

"""Coordinator: assigns specialist agents, picks the finding, has it verified."""

from __future__ import annotations

import re
from typing import Any

from . import OUTPUT_SCHEMA_VERSION, rules, verifier
from .agents import CaseDesk
from .fallback import insufficient_evidence_output
from .resilience import ResilientGateway
from .trace import TraceWriter

# Only used to tell a delivery complaint from a payment complaint when nothing is wrong.
DELIVERY_CLAIM = re.compile(r"late|arriv|deliver|receiv|package|promised", re.IGNORECASE)


async def investigate(case: dict[str, Any], desk: CaseDesk) -> tuple[rules.Finding, dict[str, Any]]:
    """Gather evidence agent by agent until one rule explains the case."""
    order_ids = case.get("referenced_order_ids") or []
    facts: dict[str, Any] = {"order_id": None, "items": [], "payments": [], "shipment": {}}
    if not order_ids:
        return rules.insufficient([], "NO_ORDER_REFERENCE"), facts
    order_id = order_ids[0]

    desk.assign("order-agent", "LOOKUP_ORDER")
    order = await desk.fetch("order-agent", "get_order", order_id)
    if order.get("found") is False:
        desk.handoff("order-agent", "ORDER_NOT_FOUND")
        return rules.insufficient(["get_order"], "ORDER_NOT_FOUND"), facts
    facts["order_id"] = order_id
    facts["items"] = (await desk.fetch("order-agent", "get_order_items", order_id))["items"]
    desk.handoff("order-agent", "ORDER_FOUND")

    desk.assign("payment-agent", "CHECK_PAYMENTS")
    facts["payments"] = (await desk.fetch("payment-agent", "get_payments", order_id))["payments"]
    desk.handoff("payment-agent", "PAYMENTS_CHECKED")

    if order["order_status"] in ("canceled", "unavailable"):
        desk.assign("refund-agent", "CHECK_REFUNDS")
        refunds = (await desk.fetch("refund-agent", "get_refunds", order_id))["refunds"]
        desk.handoff("refund-agent", "REFUNDS_CHECKED")
        finding = (rules.refund_finding(refunds, case["received_at"])
                   or rules.unfulfilled_finding(order, facts["payments"]))
        return finding or rules.insufficient(["get_order", "get_payments"], "NOTHING_PAID"), facts

    finding = rules.capture_finding(order_id, facts["items"], facts["payments"])
    if finding:
        return finding, facts

    desk.assign("shipment-agent", "CHECK_DELIVERY")
    shipment = await desk.fetch("shipment-agent", "get_shipment", order_id)
    desk.handoff("shipment-agent", "DELIVERY_CHECKED")
    facts["shipment"] = shipment

    finding = rules.late_finding(order_id, facts["items"], shipment) or rules.no_fault_finding(
        facts["items"], facts["payments"], shipment,
        bool(DELIVERY_CLAIM.search(case.get("customer_message", ""))),
    )
    # Two sources disagree: record it and cite the policy that says which one wins.
    conflicts = rules.delivery_conflicts(order, shipment)
    if conflicts and "get_shipment" in finding.evidence:
        finding.conflicts = conflicts
        if await desk.optional_policy("data_sources"):
            finding.evidence.append("data_sources")
    return finding, facts


def build_output(
    case_id: str, finding: rules.Finding, facts: dict[str, Any], refs: dict[str, str]
) -> dict[str, Any]:
    order_id = facts["order_id"]
    shipment_id = facts["shipment"].get("shipment_id")
    lines = [{"reason_code": reason, "amount_brl": amount, "entity_id": entity}
             for reason, amount, entity in finding.refunds]
    return {
        "schema_version": OUTPUT_SCHEMA_VERSION,
        "case_id": case_id,
        "assessment": {
            "primary_issue": finding.issue,
            "case_status": finding.status,
            "confidence": finding.confidence,
        },
        "affected_entities": {
            "order_ids": [order_id] if order_id else [],
            "item_ids": [i["item_id"] for i in facts["items"]][:20],
            "seller_ids": sorted({i["seller_id"] for i in facts["items"]})[:20],
            "payment_references": [p["payment_reference"] for p in facts["payments"]][:20],
            "shipment_ids": [shipment_id] if shipment_id else [],
        },
        "root_cause_analysis": {
            "ranked_causes": [{"cause_code": finding.cause, "rank": 1}],
            "responsible_parties": [
                {"party_type": kind, "party_id": party} for kind, party in finding.parties
            ],
        },
        "evidence_refs": [refs[key] for key in finding.evidence if key in refs],
        "data_conflicts": finding.conflicts,
        "financial_resolution": {
            "currency": "BRL",
            "recommended_refund_brl": rules.money(sum(line["amount_brl"] for line in lines)),
            "refund_lines": lines,
        },
        "resolution_actions": finding.actions,
    }


async def solve_case(
    case: dict[str, Any], gateway: ResilientGateway, trace: TraceWriter
) -> dict[str, Any]:
    case_id = case["case_id"]
    desk = CaseDesk(case_id, gateway, trace)
    finding, facts = await investigate(case, desk)
    if finding.policy:
        await desk.policy(finding.policy)
        finding.evidence.append(finding.policy)
    output = build_output(case_id, finding, facts, desk.refs)

    desk.assign("verifier", "VERIFY_OUTPUT")
    found = verifier.problems(output, desk.refs.values())
    if found:
        # Downgrade instead of patching a draft that does not hold together.
        output = insufficient_evidence_output(
            case_id, reason=found[0], evidence_refs=desk.refs.values()
        )
    trace.emit(
        case_id=case_id, event_type="verification_completed", actor="verifier",
        decision_code=found[0] if found else "PASS",
        evidence_refs=output["evidence_refs"][:30] or None,
    )
    return output

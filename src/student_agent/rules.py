"""Business rules: pure functions over evidence data, no tool calls.

Amounts and responsibility follow the get_policy texts. Where a policy names no responsible
party (canceled, unavailable, duplicate, overcharge) the choice below is our own assumption.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

CENT = 0.01


@dataclass
class Finding:
    issue: str
    status: str
    confidence: float
    cause: str
    actions: list[str]
    evidence: list[str]  # keys into CaseDesk.refs: only what supports this conclusion
    policy: str | None = None
    parties: list[tuple[str, str | None]] = field(default_factory=list)
    refunds: list[tuple[str, float, str]] = field(default_factory=list)  # reason, BRL, entity
    conflicts: list[dict[str, Any]] = field(default_factory=list)


def money(value: float) -> float:
    return round(value + 0.0, 2)


def captured(payments: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [p for p in payments if p.get("status") == "captured"]


def total_paid(payments: Sequence[Mapping[str, Any]]) -> float:
    return money(sum(p["payment_value"] for p in captured(payments)))


def order_total(items: Sequence[Mapping[str, Any]]) -> float:
    return money(sum(i["price"] + i["freight_value"] for i in items))


def duplicates(payments: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Captures that repeat an earlier authorization_id and amount."""
    seen: set[tuple[str, float]] = set()
    repeated = []
    for payment in captured(payments):
        key = (payment.get("authorization_id"), money(payment["payment_value"]))
        if key in seen:
            repeated.append(payment)
        seen.add(key)
    return repeated


def insufficient(evidence: list[str], cause: str) -> Finding:
    return Finding(
        "insufficient_evidence", "needs_investigation", 0.4, cause,
        ["ESCALATE_TO_MANUAL_REVIEW"], evidence, parties=[("unknown", None)],
    )


def refund_finding(refunds: Sequence[Mapping[str, Any]], received_at: str) -> Finding | None:
    failed = [r for r in refunds if r["status"] == "failed"]
    if failed:
        return Finding(
            "refund_failed", "action_required", 0.95, "REFUND_FAILED_AT_PROVIDER",
            ["REISSUE_REFUND", "NOTIFY_CUSTOMER"], ["get_refunds"], "refund_sla",
            parties=[("payment_provider", None)],
            refunds=[("FAILED_REFUND_REISSUE", money(r["amount"]), r["refund_id"])
                     for r in failed],
        )
    pending = [r for r in refunds if r["status"] == "pending"]
    if not pending:
        return None
    # "2018-04-14 23:47:45" and "2018-04-14T23:47:45Z" compare as the same format.
    now = received_at.replace("T", " ").rstrip("Z")
    overdue = any(r["expected_by"] < now for r in pending)
    return Finding(
        "refund_pending", "needs_investigation" if overdue else "no_action",
        0.6 if overdue else 0.95,
        "REFUND_PAST_SLA" if overdue else "REFUND_WITHIN_SLA",
        ["ESCALATE_TO_MANUAL_REVIEW"] if overdue else ["INFORM_CUSTOMER_OF_REFUND_DATE"],
        ["get_refunds"], "refund_sla",
    )


def unfulfilled_finding(
    order: Mapping[str, Any], payments: Sequence[Mapping[str, Any]]
) -> Finding | None:
    """Canceled or unavailable order that still holds the customer's money."""
    status = order["order_status"]
    paid = total_paid(payments)
    if status not in ("canceled", "unavailable") or paid <= 0:
        return None
    evidence = ["get_order", "get_payments"]
    if status == "unavailable":
        evidence.append("get_order_items")
    code = status.upper()
    return Finding(
        f"{status}_order_paid", "action_required", 0.95, f"{code}_ORDER_NOT_REFUNDED",
        ["ISSUE_FULL_REFUND", "NOTIFY_CUSTOMER"], evidence, "refund",
        parties=[("platform", None)],
        refunds=[(f"{code}_ORDER_REFUND", paid, order["order_id"])],
    )


def capture_finding(
    order_id: str, items: Sequence[Mapping[str, Any]], payments: Sequence[Mapping[str, Any]]
) -> Finding | None:
    """Money taken twice, or more than the order costs."""
    repeated = duplicates(payments)
    if repeated:
        return Finding(
            "duplicate_charge", "action_required", 0.95, "DUPLICATE_PAYMENT_CAPTURE",
            ["REFUND_DUPLICATE_CAPTURE", "NOTIFY_CUSTOMER"], ["get_payments"], "payments",
            parties=[("payment_provider", None)],
            refunds=[("DUPLICATE_CAPTURE_REFUND", money(p["payment_value"]),
                      p["payment_reference"]) for p in repeated],
        )
    excess = money(total_paid(payments) - order_total(items))
    if items and excess > CENT:
        return Finding(
            "payment_mismatch", "action_required", 0.9, "CAPTURE_ABOVE_ORDER_TOTAL",
            ["REFUND_OVERCHARGE", "NOTIFY_CUSTOMER"], ["get_payments", "get_order_items"],
            "payments", parties=[("payment_provider", None)],
            refunds=[("OVERCHARGE_REFUND", excess, order_id)],
        )
    return None


def delivery_conflicts(
    order: Mapping[str, Any], shipment: Mapping[str, Any]
) -> list[dict[str, Any]]:
    recorded = order.get("order_delivered_customer_date")
    tracked = shipment.get("delivered_at")
    if not recorded or not tracked or recorded == tracked:
        return []
    return [{
        "field": "delivered_at", "sources": ["order", "shipment"],
        "selected_source": "shipment", "resolution_code": "CARRIER_TRACKING_AUTHORITATIVE",
    }]


def is_late(shipment: Mapping[str, Any]) -> bool:
    delivered = shipment.get("delivered_at")
    estimated = shipment.get("estimated_delivery_date")
    # Calendar days only (policy late_delivery).
    return bool(delivered and estimated and delivered[:10] > estimated[:10])


def late_finding(
    order_id: str, items: Sequence[Mapping[str, Any]], shipment: Mapping[str, Any]
) -> Finding | None:
    if not is_late(shipment) or not items:
        return None
    handed = shipment.get("handed_to_carrier_at")
    latest_limit = max(i["shipping_limit_date"] for i in items)
    freight = money(sum(i["freight_value"] for i in items))
    # Date and time both count for the handover.
    if handed and handed > latest_limit:
        issue, cause = "late_delivery_seller", "SELLER_LATE_HANDOVER"
        parties = [("seller", seller) for seller in sorted({i["seller_id"] for i in items})]
    else:
        issue, cause = "late_delivery_logistics", "CARRIER_TRANSIT_DELAY"
        parties = [("logistics_provider", shipment.get("carrier_id"))]
    return Finding(
        issue, "action_required", 0.95, cause, ["REFUND_FREIGHT", "NOTIFY_CUSTOMER"],
        ["get_order", "get_order_items", "get_shipment"], "late_delivery",
        parties=parties[:5], refunds=[("LATE_DELIVERY_FREIGHT_REFUND", freight, order_id)],
    )


def no_fault_finding(
    items: Sequence[Mapping[str, Any]], payments: Sequence[Mapping[str, Any]],
    shipment: Mapping[str, Any], claim_about_delivery: bool,
) -> Finding:
    """Nothing is wrong in the evidence: a valid split payment or an unsupported claim."""
    split = len(captured(payments)) > 1 and abs(total_paid(payments) - order_total(items)) <= CENT
    if split and not claim_about_delivery:
        return Finding(
            "valid_split_payment", "no_action", 0.95, "VALID_SPLIT_PAYMENT",
            ["EXPLAIN_SPLIT_PAYMENT"], ["get_payments", "get_order_items"], "payments",
        )
    if not shipment.get("delivered_at"):
        return insufficient(["get_order", "get_shipment"], "DELIVERY_NOT_CONFIRMED")
    return Finding(
        "unsupported_claim", "no_action", 0.85, "CLAIM_CONTRADICTED_BY_EVIDENCE",
        ["REJECT_CLAIM_WITH_EXPLANATION"], ["get_order", "get_shipment"], "late_delivery",
    )

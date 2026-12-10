"""Cross-checks on a draft output. Calls no tools."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any


def problems(output: dict[str, Any], received_refs: Collection[str]) -> list[str]:
    found = []
    assessment = output["assessment"]
    resolution = output["financial_resolution"]
    refund = resolution["recommended_refund_brl"]
    if abs(sum(line["amount_brl"] for line in resolution["refund_lines"]) - refund) > 0.001:
        found.append("REFUND_TOTAL_MISMATCH")
    if assessment["case_status"] != "action_required" and refund > 0:
        found.append("REFUND_WITHOUT_ACTION")
    if assessment["case_status"] == "action_required" and not output["resolution_actions"]:
        found.append("ACTION_MISSING")
    if not output["evidence_refs"] or not set(output["evidence_refs"]) <= set(received_refs):
        found.append("UNKNOWN_OR_MISSING_EVIDENCE")
    insufficient = assessment["primary_issue"] == "insufficient_evidence"
    if insufficient and (refund > 0 or assessment["confidence"] > 0.5):
        found.append("OVERCONFIDENT_WITHOUT_EVIDENCE")
    if not 0 <= assessment["confidence"] <= 1:
        found.append("CONFIDENCE_OUT_OF_RANGE")
    return found

"""Specialist agents. Each owns a few MCP tools and reports back to the coordinator."""

from __future__ import annotations

from typing import Any

from .resilience import ResilientGateway
from .trace import TraceWriter

# Which tools each agent may call; the verifier and coordinator call none.
AGENT_TOOLS = {
    "order-agent": ("get_order", "get_order_items"),
    "payment-agent": ("get_payments",),
    "shipment-agent": ("get_shipment",),
    "refund-agent": ("get_refunds",),
    "policy-agent": ("get_policy",),
}


class CaseDesk:
    """Per-case state: the evidence received so far and the trace of who did what."""

    def __init__(self, case_id: str, gateway: ResilientGateway, trace: TraceWriter) -> None:
        self.case_id = case_id
        self.gateway = gateway
        self.trace = trace
        self.refs: dict[str, str] = {}  # tool name or policy topic -> evidence_ref

    def assign(self, agent: str, code: str) -> None:
        self.trace.emit(case_id=self.case_id, event_type="task_assigned", actor="coordinator",
                        target=agent, decision_code=code)

    def handoff(self, agent: str, code: str) -> None:
        self.trace.emit(case_id=self.case_id, event_type="handoff", actor=agent,
                        target="coordinator", decision_code=code)

    def _record(self, agent: str, tool: str, key: str, evidence: dict[str, Any]) -> Any:
        self.refs[key] = evidence["evidence_ref"]
        self.trace.emit(case_id=self.case_id, event_type="tool_result_consumed", actor=agent,
                        tool_name=tool, evidence_refs=[evidence["evidence_ref"]])
        return evidence["data"]

    def _check_owner(self, agent: str, tool: str) -> None:
        if tool not in AGENT_TOOLS[agent]:
            raise PermissionError(f"{agent} may not call {tool}")

    async def fetch(self, agent: str, tool: str, order_id: str) -> Any:
        """Essential evidence: a GatewayError ends the case with the CLI fallback."""
        self._check_owner(agent, tool)
        evidence = await self.gateway.call(tool, case_id=self.case_id, order_id=order_id)
        return self._record(agent, tool, tool, evidence)

    async def policy(self, topic: str) -> str:
        """Fetch the policy that backs a decision and return its evidence_ref."""
        self.assign("policy-agent", "APPLY_POLICY")
        evidence = await self.gateway.call("get_policy", case_id=self.case_id, topic=topic)
        self._record("policy-agent", "get_policy", topic, evidence)
        self.trace.emit(case_id=self.case_id, event_type="policy_decided", actor="policy-agent",
                        decision_code=topic.upper(), evidence_refs=[evidence["evidence_ref"]])
        self.handoff("policy-agent", "POLICY_READY")
        return evidence["evidence_ref"]

    async def optional_policy(self, topic: str) -> str | None:
        """Supporting policy: if it cannot be read, the case continues without citing it."""
        self.assign("policy-agent", "CHECK_SOURCE_PRIORITY")
        outcome = await self.gateway.try_call("get_policy", case_id=self.case_id, topic=topic)
        if not outcome.ok:
            self.handoff("policy-agent", "POLICY_UNAVAILABLE")
            return None
        self._record("policy-agent", "get_policy", topic, outcome.evidence)
        self.handoff("policy-agent", "SOURCE_PRIORITY_READY")
        return outcome.evidence["evidence_ref"]

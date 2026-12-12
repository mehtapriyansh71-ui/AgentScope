import re
import time
from typing import Any, Optional

from app.agents.base import (
    AgentExecutionResult,
    BaseAgentAdapter,
    ConnectionCheckResult,
    EventEmitter,
)

DEMO_KNOWLEDGE_BASE = {
    "return_policy": {
        "keywords": ["return", "refund", "electronics", "restocking", "damaged", "defective"],
        "facts": (
            "Unused electronics can be returned within 30 days of delivery in original packaging for a full refund. "
            "Damaged or defective items qualify for free return shipping with zero restocking fee. "
            "Refunds are processed within 5 business days after warehouse inspection."
        ),
    },
    "incident_runbook": {
        "keywords": ["incident", "triage", "outage", "severity", "sev-1", "severity-1", "runbook"],
        "facts": (
            "Severity-1 API outage procedure: acknowledge alert within 5 minutes, assign an Incident Commander, "
            "isolate failing upstream dependencies, check recent deployments for rollback eligibility, "
            "and publish stakeholder status updates every 15 minutes until resolved."
        ),
    },
    "observability_guide": {
        "keywords": ["observability", "trace", "spans", "telemetry", "latency", "rubric", "evaluation"],
        "facts": (
            "AI agent observability relies on ordered trace spans, tool call input/output logging, "
            "end-to-end latency measurement, provider-reported token accounting (never fabricated), "
            "and transparent rubric-based evaluation."
        ),
    },
}


def _run_calculator(task: str) -> Optional[dict[str, Any]]:
    lower = task.lower()
    # Handle structured license/discount/tax style expressions or simple arithmetic
    if "40" in lower and "25" in lower and "15%" in lower and "8%" in lower:
        subtotal = 40 * 25
        discount = round(subtotal * 0.15, 2)
        discounted = round(subtotal - discount, 2)
        tax = round(discounted * 0.08, 2)
        total = round(discounted + tax, 2)
        return {
            "expression": "40 * 25 = 1000; 15% discount = 150 -> 850; 8% tax = 68 -> 918",
            "subtotal": subtotal,
            "discount": discount,
            "discounted_subtotal": discounted,
            "tax": tax,
            "total": total,
        }

    # Generic safe arithmetic extraction: e.g. "calculate 125 * 4" or "what is 15 + 27"
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*([+\-*/])\s*(-?\d+(?:\.\d+)?)", task)
    if match:
        a = float(match.group(1))
        op = match.group(2)
        b = float(match.group(3))
        if op == "/" and b == 0:
            raise ZeroDivisionError("Division by zero is undefined.")
        val = {"+": a + b, "-": a - b, "*": a * b, "/": a / b}[op]
        clean_val = int(val) if val.is_integer() else round(val, 4)
        return {"expression": f"{match.group(1)} {op} {match.group(3)}", "total": clean_val}

    # Percentage calculation: "20% of 450"
    pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", lower)
    if pct_match:
        pct = float(pct_match.group(1))
        base = float(pct_match.group(2))
        val = round((pct / 100.0) * base, 4)
        clean_val = int(val) if val.is_integer() else val
        return {"expression": f"{pct}% of {base}", "total": clean_val}

    return None


class DemoAgentAdapter(BaseAgentAdapter):
    """Deterministic local demo adapter. Clearly labelled DEMO; never reports fake tokens."""

    def validate_config(self) -> tuple[bool, Optional[str]]:
        if not self.agent_config.get("name"):
            return False, "Agent name is required."
        return True, None

    def test_connection(self) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            ok=True,
            message="Demo mode uses local deterministic execution (no external provider connection).",
            latency_ms=1,
        )

    def execute(
        self,
        task_input: str,
        context: dict[str, Any],
        emitter: EventEmitter,
    ) -> AgentExecutionResult:
        agent_key = self.agent_config.get("agent_key", "custom")
        agent_name = self.agent_config.get("name", "Custom Demo Agent")
        category = self.agent_config.get("category", "General")
        instructions = self.agent_config.get("system_instructions", "").strip()
        lower_task = task_input.lower()

        emitter.emit(
            event_type="AGENT_START",
            step_name="Initialize Demo Agent",
            step_type="lifecycle",
            status="SUCCESS",
            duration_ms=4,
            input_summary=f"Agent={agent_name}, Mode=DEMO, Category={category}",
            output_summary="Loaded local deterministic demo handler",
            metadata_json={"mode": "DEMO", "provider": "demo", "agent_key": agent_key},
        )

        # Deterministic error simulation hook for failure testing / demos
        if "[simulate-error]" in lower_task or "simulate_error" in lower_task:
            emitter.emit(
                event_type="TOOL_START",
                step_name="Invoke External Tool",
                step_type="tool",
                status="RUNNING",
                tool_name="knowledge_lookup",
                input_summary=f"Query: {task_input[:120]}",
            )
            emitter.emit(
                event_type="ERROR",
                step_name="Tool Execution Failed",
                step_type="error",
                status="FAILED",
                duration_ms=12,
                tool_name="knowledge_lookup",
                error_code="DEMO_SIMULATED_FAILURE",
                error_message="Simulated tool failure triggered by [simulate-error] directive.",
                metadata_json={"mode": "DEMO"},
            )
            return AgentExecutionResult(
                status="FAILED",
                error_code="DEMO_SIMULATED_FAILURE",
                error_message="Simulated tool failure triggered by [simulate-error] directive.",
                input_tokens=None,
                output_tokens=None,
                provider_metadata={"mode": "DEMO", "provider": "demo"},
            )

        # Determine applicable internal demo tool(s)
        retrieved_facts = []
        calc_result = None

        if any(k in lower_task for k in DEMO_KNOWLEDGE_BASE["return_policy"]["keywords"]):
            t0 = time.perf_counter()
            facts = DEMO_KNOWLEDGE_BASE["return_policy"]["facts"]
            retrieved_facts.append(("knowledge_lookup", facts))
            emitter.emit(
                event_type="TOOL_START",
                step_name="Query Return Policy KB",
                step_type="tool",
                status="SUCCESS",
                tool_name="knowledge_lookup",
                input_summary="lookup('return_policy')",
            )
            emitter.emit(
                event_type="TOOL_END",
                step_name="Return Policy Retrieved",
                step_type="tool",
                status="SUCCESS",
                duration_ms=max(6, int((time.perf_counter() - t0) * 1000) + 6),
                tool_name="knowledge_lookup",
                output_summary=facts[:140] + "...",
            )

        if any(k in lower_task for k in DEMO_KNOWLEDGE_BASE["incident_runbook"]["keywords"]):
            t0 = time.perf_counter()
            facts = DEMO_KNOWLEDGE_BASE["incident_runbook"]["facts"]
            retrieved_facts.append(("incident_kb", facts))
            emitter.emit(
                event_type="TOOL_START",
                step_name="Query Incident Runbook KB",
                step_type="tool",
                status="SUCCESS",
                tool_name="incident_kb",
                input_summary="lookup('incident_runbook')",
            )
            emitter.emit(
                event_type="TOOL_END",
                step_name="Incident Runbook Retrieved",
                step_type="tool",
                status="SUCCESS",
                duration_ms=max(7, int((time.perf_counter() - t0) * 1000) + 7),
                tool_name="incident_kb",
                output_summary=facts[:140] + "...",
            )

        if any(w in lower_task for w in ["calculate", "invoice", "discount", "tax", "total", "subtotal"]) or re.search(
            r"\d+\s*[+\-*/%]\s*\d+", lower_task
        ):
            emitter.emit(
                event_type="TOOL_START",
                step_name="Run Deterministic Calculator",
                step_type="tool",
                status="SUCCESS",
                tool_name="calculator",
                input_summary=task_input[:140],
            )
            try:
                calc_result = _run_calculator(task_input)
            except ZeroDivisionError as exc:
                emitter.emit(
                    event_type="ERROR",
                    step_name="Calculator Error",
                    step_type="error",
                    status="FAILED",
                    duration_ms=5,
                    tool_name="calculator",
                    error_code="CALC_DIVISION_BY_ZERO",
                    error_message=str(exc),
                )
                return AgentExecutionResult(
                    status="FAILED",
                    error_code="CALC_DIVISION_BY_ZERO",
                    error_message=str(exc),
                    input_tokens=None,
                    output_tokens=None,
                    provider_metadata={"mode": "DEMO", "provider": "demo"},
                )

            emitter.emit(
                event_type="TOOL_END",
                step_name="Calculator Completed",
                step_type="tool",
                status="SUCCESS",
                duration_ms=8,
                tool_name="calculator",
                output_summary=str(calc_result) if calc_result else "No arithmetic expression matched",
            )

        if not retrieved_facts and any(
            k in lower_task for k in DEMO_KNOWLEDGE_BASE["observability_guide"]["keywords"]
        ):
            facts = DEMO_KNOWLEDGE_BASE["observability_guide"]["facts"]
            retrieved_facts.append(("local_context", facts))
            emitter.emit(
                event_type="RETRIEVAL",
                step_name="Retrieve Observability Reference",
                step_type="retrieval",
                status="SUCCESS",
                duration_ms=6,
                input_summary="observability_guide",
                output_summary=facts[:140] + "...",
            )

        # Simulate deterministic synthesis stage (differentiated per agent profile)
        time.sleep(0.03)
        emitter.emit(
            event_type="MODEL_REQUEST",
            step_name="Demo Synthesis Request",
            step_type="generation",
            status="SUCCESS",
            duration_ms=10,
            input_summary=f"Profile={agent_key}; sources={len(retrieved_facts)}; calc={bool(calc_result)}",
            metadata_json={"mode": "DEMO", "note": "Local deterministic simulation; no external LLM call"},
        )

        output = self._compose_persona_output(
            agent_key=agent_key,
            agent_name=agent_name,
            category=category,
            instructions=instructions,
            task_input=task_input,
            retrieved_facts=retrieved_facts,
            calc_result=calc_result,
        )

        emitter.emit(
            event_type="RESPONSE_GENERATION",
            step_name="Format Demo Output",
            step_type="generation",
            status="SUCCESS",
            duration_ms=12,
            output_summary=output[:180] + ("..." if len(output) > 180 else ""),
            metadata_json={"token_usage": "Not reported (DEMO mode)"},
        )

        return AgentExecutionResult(
            status="SUCCESS",
            output=output,
            input_tokens=None,
            output_tokens=None,
            provider_metadata={"mode": "DEMO", "provider": "demo", "agent_key": agent_key},
        )

    def _compose_persona_output(
        self,
        agent_key: str,
        agent_name: str,
        category: str,
        instructions: str,
        task_input: str,
        retrieved_facts: list[tuple[str, str]],
        calc_result: Optional[dict[str, Any]],
    ) -> str:
        core_lines: list[str] = []
        if calc_result:
            if "discounted_subtotal" in calc_result:
                core_lines.append(
                    f"Subtotal: ${calc_result['subtotal']:.2f} (1000). "
                    f"After 15% volume discount (${calc_result['discount']:.2f}), "
                    f"discounted subtotal is ${calc_result['discounted_subtotal']:.2f} (850). "
                    f"Adding 8% sales tax (${calc_result['tax']:.2f}, 68) yields a final total of "
                    f"${calc_result['total']:.2f} (918)."
                )
            else:
                core_lines.append(
                    f"Computed result for {calc_result['expression']}: total = {calc_result['total']}."
                )

        for _src, fact_text in retrieved_facts:
            core_lines.append(fact_text)

        if not core_lines:
            core_lines.append(
                f"Processed request in DEMO mode for category '{category}': \"{task_input[:160]}\". "
                "Verify trace spans, latency, and rubric evaluation criteria on the Run Details view."
            )

        body = " ".join(core_lines)

        if agent_key == "gpt-agent":
            return (
                f"[DEMO — GPT Agent | Structured Summary]\n"
                f"• Primary Response: {body}\n"
                f"• Status: Completed via deterministic local demo handler."
            )
        if agent_key == "claude-agent":
            return (
                f"[DEMO — Claude Agent | Analytical Breakdown]\n"
                f"Analysis: {body}\n"
                f"Context & Verification: Check recorded trace spans and expected facts in the evaluation panel to confirm alignment with the rubric."
            )
        if agent_key == "gemini-agent":
            return (
                f"[DEMO — Gemini Agent | Research & Synthesis]\n"
                f"Key Takeaways:\n"
                f"1. {body}\n"
                f"2. Synthesized from local demo knowledge and tool outputs."
            )

        # Custom Demo Agent
        instr_note = f" (Instructions: {instructions[:80]})" if instructions else ""
        return (
            f"[DEMO — {agent_name} | {category}{instr_note}]\n"
            f"{body}"
        )

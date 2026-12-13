import re
import time
from typing import Any, Optional

from app.agents.base import (
    AgentExecutionResult,
    BaseAgentAdapter,
    ConnectionCheckResult,
    EventEmitter,
)
from app.utils.calculator import CalculatorError, parse_and_execute_calculation

DEMO_KNOWLEDGE_BASE = {
    "return_policy": {
        "tool_name": "knowledge_lookup",
        "step_label": "Return Policy KB",
        "facts": (
            "Unused electronics can be returned within 30 days of delivery in original packaging for a full refund. "
            "Damaged or defective items qualify for free return shipping with zero restocking fee. "
            "Refunds are processed within 5 business days after warehouse inspection."
        ),
    },
    "api_outage_runbook": {
        "tool_name": "incident_kb",
        "step_label": "API Outage Runbook KB",
        "facts": (
            "Severity-1 API outage procedure: acknowledge alert within 5 minutes, assign an Incident Commander, "
            "isolate failing upstream dependencies, check recent deployments for rollback eligibility, "
            "and publish stakeholder status updates every 15 minutes until resolved."
        ),
    },
    "database_outage_runbook": {
        "tool_name": "incident_kb",
        "step_label": "Database Outage Runbook KB",
        "facts": (
            "Database outage first-response procedure: verify primary and replica health, inspect connection pool "
            "exhaustion and active lock/deadlock queries, check replication lag and WAL disk capacity before "
            "performing any failover, and page the on-call DBA."
        ),
    },
    "observability_guide": {
        "tool_name": "local_context",
        "step_label": "Observability Reference",
        "facts": (
            "AI agent observability relies on ordered trace spans, tool call input/output logging, "
            "end-to-end latency measurement, provider-reported token accounting (never fabricated), "
            "and transparent rubric-based evaluation."
        ),
    },
}


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\b[a-z0-9][a-z0-9\-]*\b", text.lower()))


def _route_knowledge_topic(task: str) -> Optional[str]:
    """
    Deterministic, topic-specific router using word/phrase boundaries.
    Returns a DEMO_KNOWLEDGE_BASE key or None when no local topic applies.
    """
    lower = task.lower()
    words = _tokens(task)

    # 1. Return / refund policy
    if (words & {"return", "returns", "refund", "refunds", "restocking"}) and (
        words & {"policy", "electronics", "damaged", "defective", "window", "packaging", "fee", "unused"}
        or "return policy" in lower
    ):
        return "return_policy"

    # 2. Database outage vs API outage (check database first so DB outages never route to API runbook)
    db_terms = {"database", "databases", "db", "postgres", "postgresql", "sqlite", "mysql", "sql", "replication", "deadlock"}
    incident_terms = {"outage", "incident", "triage", "runbook", "down", "unavailable", "failover"}
    api_terms = {"api", "endpoint", "endpoints", "http", "gateway", "severity-1", "sev-1", "sev1"}

    if (words & db_terms) and (words & incident_terms):
        return "database_outage_runbook"

    if (words & api_terms) and (words & incident_terms):
        return "api_outage_runbook"

    # 3. Observability guidance
    if "observability" in words or (
        len(words & {"trace", "spans", "telemetry", "latency", "rubric", "evaluation"}) >= 3
    ):
        return "observability_guide"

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
            latency_ms=0,
        )

    def execute(
        self,
        task_input: str,
        context: dict[str, Any],
        emitter: EventEmitter,
    ) -> AgentExecutionResult:
        t_agent_start = time.perf_counter()
        agent_key = self.agent_config.get("agent_key", "custom")
        agent_name = self.agent_config.get("name", "Custom Demo Agent")
        category = self.agent_config.get("category", "General")
        instructions = self.agent_config.get("system_instructions", "").strip()
        lower_task = task_input.lower()

        init_ms = max(0, int((time.perf_counter() - t_agent_start) * 1000))
        emitter.emit(
            event_type="AGENT_START",
            step_name="Initialize Local Demo Adapter",
            step_type="lifecycle",
            status="SUCCESS",
            duration_ms=init_ms,
            input_summary=f"Agent={agent_name}, Mode=DEMO, Category={category}",
            output_summary="Local deterministic demo handler ready (no proprietary LLM invoked)",
            metadata_json={"mode": "DEMO", "provider": "demo", "agent_key": agent_key},
        )

        # Deterministic error simulation hook for failure demos/tests
        if "[simulate-error]" in lower_task or "simulate_error" in lower_task:
            err_span_id = emitter.new_span_id()
            t_err = time.perf_counter()
            emitter.emit(
                event_type="TOOL_START",
                step_name="Invoke Knowledge Lookup",
                step_type="tool",
                status="RUNNING",
                span_id=err_span_id,
                tool_name="knowledge_lookup",
                input_summary=f"Query: {task_input[:120]}",
            )
            err_ms = max(0, int((time.perf_counter() - t_err) * 1000))
            emitter.emit(
                event_type="ERROR",
                step_name="Tool Execution Failed",
                step_type="error",
                status="FAILED",
                span_id=err_span_id,
                duration_ms=err_ms,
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

        retrieved_facts: list[tuple[str, str]] = []
        calc_result: Optional[dict[str, Any]] = None

        # 1. Safe AST & percentage/compound calculator (only execute if calculation requested)
        has_calc_signal = bool(
            re.search(r"\b(calculate|compute|evaluate|eval|subtotal|discount|tax)\b", lower_task)
            or re.search(r"-?\d+(?:\.\d+)?\s*%\s*of\s*-?\d+", lower_task)
            or re.search(r"\d+(?:\.\d+)?(?:\s*\))*\s*[+\-*/%]\s*(?:\(\s*)*[+\-]?\d+", lower_task)
            or re.search(r"\d+\s+(?:[a-z]+\s+){0,2}at\s+\$?\d+", lower_task)
        )
        if has_calc_signal:
            calc_span_id = emitter.new_span_id()
            t_calc = time.perf_counter()
            emitter.emit(
                event_type="TOOL_START",
                step_name="Execute Safe Calculator",
                step_type="tool",
                status="RUNNING",
                span_id=calc_span_id,
                tool_name="calculator",
                input_summary=task_input[:140],
            )
            try:
                calc_result = parse_and_execute_calculation(task_input)
            except CalculatorError as exc:
                calc_ms = max(0, int((time.perf_counter() - t_calc) * 1000))
                emitter.emit(
                    event_type="TOOL_END",
                    step_name="Calculator Failed",
                    step_type="tool",
                    status="FAILED",
                    span_id=calc_span_id,
                    duration_ms=calc_ms,
                    tool_name="calculator",
                    error_code=exc.code,
                    error_message=exc.message,
                )
                return AgentExecutionResult(
                    status="FAILED",
                    error_code=exc.code,
                    error_message=exc.message,
                    input_tokens=None,
                    output_tokens=None,
                    provider_metadata={"mode": "DEMO", "provider": "demo"},
                )

            calc_ms = max(0, int((time.perf_counter() - t_calc) * 1000))
            if calc_result is not None:
                emitter.emit(
                    event_type="TOOL_END",
                    step_name="Calculator Completed",
                    step_type="tool",
                    status="SUCCESS",
                    span_id=calc_span_id,
                    duration_ms=calc_ms,
                    tool_name="calculator",
                    output_summary=f"{calc_result['expression']} => {calc_result['total']}",
                )
            else:
                emitter.emit(
                    event_type="TOOL_END",
                    step_name="Calculator Skipped (No Expression)",
                    step_type="tool",
                    status="SKIPPED",
                    span_id=calc_span_id,
                    duration_ms=calc_ms,
                    tool_name="calculator",
                    output_summary="No valid arithmetic expression matched in prompt",
                )

        # 2. Topic-specific knowledge routing (only execute if topic matches)
        topic_key = _route_knowledge_topic(task_input)
        if topic_key is not None:
            entry = DEMO_KNOWLEDGE_BASE[topic_key]
            tool_name = entry["tool_name"]
            facts = entry["facts"]
            kb_span_id = emitter.new_span_id()
            t_kb = time.perf_counter()

            if tool_name == "local_context":
                retrieved_facts.append((tool_name, facts))
                kb_ms = max(0, int((time.perf_counter() - t_kb) * 1000))
                emitter.emit(
                    event_type="RETRIEVAL",
                    step_name=f"Retrieve {entry['step_label']}",
                    step_type="retrieval",
                    status="SUCCESS",
                    span_id=kb_span_id,
                    duration_ms=kb_ms,
                    input_summary=f"topic='{topic_key}'",
                    output_summary=facts[:140] + "...",
                )
            else:
                emitter.emit(
                    event_type="TOOL_START",
                    step_name=f"Query {entry['step_label']}",
                    step_type="tool",
                    status="RUNNING",
                    span_id=kb_span_id,
                    tool_name=tool_name,
                    input_summary=f"lookup(topic='{topic_key}')",
                )
                retrieved_facts.append((tool_name, facts))
                kb_ms = max(0, int((time.perf_counter() - t_kb) * 1000))
                emitter.emit(
                    event_type="TOOL_END",
                    step_name=f"{entry['step_label']} Retrieved",
                    step_type="tool",
                    status="SUCCESS",
                    span_id=kb_span_id,
                    duration_ms=kb_ms,
                    tool_name=tool_name,
                    output_summary=facts[:140] + "...",
                )

        # 3. Local deterministic response formatting (measured, no fake sleep or hardcoded ms)
        t_gen = time.perf_counter()
        output = self._compose_persona_output(
            agent_key=agent_key,
            agent_name=agent_name,
            category=category,
            instructions=instructions,
            task_input=task_input,
            retrieved_facts=retrieved_facts,
            calc_result=calc_result,
        )
        gen_ms = max(0, int((time.perf_counter() - t_gen) * 1000))

        emitter.emit(
            event_type="RESPONSE_GENERATION",
            step_name="Format Local Demo Response",
            step_type="generation",
            status="SUCCESS",
            duration_ms=gen_ms,
            input_summary=f"Profile={agent_key}; kb_hits={len(retrieved_facts)}; calc={bool(calc_result)}",
            output_summary=output[:180] + ("..." if len(output) > 180 else ""),
            metadata_json={
                "mode": "DEMO",
                "timing_kind": "local_demo_execution",
                "token_usage": "Not reported (DEMO mode)",
            },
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
        unsupported_topic = False

        if calc_result:
            if calc_result.get("kind") == "compound_invoice":
                core_lines.append(
                    f"Subtotal: ${calc_result['subtotal']:.2f} ({calc_result['subtotal']}). "
                    f"After {calc_result['discount_pct']}% discount (${calc_result['discount']:.2f}), "
                    f"discounted subtotal is ${calc_result['discounted_subtotal']:.2f} ({calc_result['discounted_subtotal']}). "
                    f"Adding {calc_result['tax_pct']}% sales tax (${calc_result['tax']:.2f}, {calc_result['tax']}) yields a final total of "
                    f"${calc_result['total']:.2f} ({calc_result['total']})."
                )
            else:
                steps = calc_result.get("steps") or []
                wants_breakdown = bool(
                    re.search(r"\b(intermediate|breakdown|steps?|show)\b", task_input, re.IGNORECASE)
                )
                line = f"Computed result for {calc_result['expression']}: {calc_result['total']}."
                if steps and (wants_breakdown or len(steps) > 1):
                    line += f" Intermediate calculations: {'; '.join(steps)}."
                core_lines.append(line)

        for _src, fact_text in retrieved_facts:
            core_lines.append(fact_text)

        if not core_lines:
            unsupported_topic = True
            core_lines.append(
                "The local DEMO knowledge base does not contain verified reference information or a matching "
                f"deterministic tool for this request (category: '{category}'). No external proprietary model was invoked."
            )

        body = " ".join(core_lines)

        if agent_key == "gpt-agent":
            status_note = (
                "Unsupported topic in local DEMO mode."
                if unsupported_topic
                else "Completed via deterministic local Demo Adapter."
            )
            return (
                f"[DEMO — GPT Agent | Local Simulation]\n"
                f"• Response: {body}\n"
                f"• Status: {status_note}"
            )
        if agent_key == "claude-agent":
            return (
                f"[DEMO — Claude Agent | Local Simulation]\n"
                f"Analysis: {body}\n"
                f"Note: Executed locally by the deterministic Demo Adapter without an external Anthropic API call."
            )
        if agent_key == "gemini-agent":
            return (
                f"[DEMO — Gemini Agent | Local Simulation]\n"
                f"Key Takeaways:\n"
                f"1. {body}\n"
                f"2. Local deterministic demo output (no external Google Gemini model invoked)."
            )

        instr_note = f" | Instructions: {instructions[:80]}" if instructions else ""
        return (
            f"[DEMO — {agent_name} | Local Demo Adapter | {category}{instr_note}]\n"
            f"{body}"
        )

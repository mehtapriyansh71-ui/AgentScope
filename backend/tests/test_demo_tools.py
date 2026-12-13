import pytest

from app.agents.base import EventEmitter
from app.agents.demo import DemoAgentAdapter, _route_knowledge_topic
from app.utils.calculator import CalculatorError, parse_and_execute_calculation, safe_eval_arithmetic


def test_calculator_precedence_parens_decimals_unary():
    assert safe_eval_arithmetic("248 * 17") == 4216
    assert safe_eval_arithmetic("(248 * 17) + (936 / 3)") == 4528
    assert safe_eval_arithmetic("2 + 3 * 4") == 14
    assert safe_eval_arithmetic("(-5.5 + 2.5) * 2") == -6
    assert safe_eval_arithmetic("10 / 4") == 2.5


def test_calculator_rejects_unsafe_ast_and_invalid_syntax():
    with pytest.raises(CalculatorError) as exc_div:
        safe_eval_arithmetic("10 / 0")
    assert exc_div.value.code == "CALC_DIVISION_BY_ZERO"

    for bad in [
        "__import__('os').system('echo hi')",
        "eval('1+1')",
        "abs(-5)",
        "x + 2",
        "True + 1",
        "2 ** 10",
        "10 % 3",
        "5 + * 3",
        "(2 + 3",
    ]:
        with pytest.raises(CalculatorError):
            safe_eval_arithmetic(bad)


def test_percentage_and_general_compound_routing():
    r1 = parse_and_execute_calculation("20% of 450")
    assert r1 is not None and r1["total"] == 90

    r2 = parse_and_execute_calculation("Calculate 20% of 450")
    assert r2 is not None and r2["total"] == 90

    r3 = parse_and_execute_calculation("What is 15% of 200?")
    assert r3 is not None and r3["total"] == 30

    # Verify generalized compound pricing works with arbitrary numbers (no hardcoded constants!)
    r4 = parse_and_execute_calculation(
        "Calculate the final invoice total for 10 licenses at $50 each with a 10% discount and 5% sales tax."
    )
    assert r4 is not None
    assert r4["subtotal"] == 500
    assert r4["discounted_subtotal"] == 450
    assert r4["tax"] == 22.5
    assert r4["total"] == 472.5


def test_knowledge_routing_is_topic_specific():
    assert _route_knowledge_topic("Explain the return policy for damaged electronics") == "return_policy"
    assert _route_knowledge_topic("Severity-1 API outage runbook steps") == "api_outage_runbook"
    assert _route_knowledge_topic("Database outage incident triage steps") == "database_outage_runbook"
    assert (
        _route_knowledge_topic("Summarize AI agent observability trace spans, latency, and evaluation")
        == "observability_guide"
    )
    # Unrelated prompt must not trigger unrelated KB content
    assert _route_knowledge_topic("Explain how photosynthesis works in plants") is None
    assert _route_knowledge_topic("Office Wi-Fi outage troubleshooting") is None


def test_demo_adapter_tool_events_and_unsupported_topic():
    adapter = DemoAgentAdapter(
        {
            "agent_key": "gpt-agent",
            "name": "GPT Agent",
            "category": "General",
            "mode": "DEMO",
            "provider": "demo",
        }
    )
    events = []
    emitter = EventEmitter(events.append)

    res = adapter.execute("Database outage first-response runbook", {}, emitter)
    assert res.status == "SUCCESS"
    assert "primary and replica" in res.output.lower()
    assert "api outage" not in res.output.lower()

    tool_starts = [e for e in events if e.event_type == "TOOL_START"]
    tool_ends = [e for e in events if e.event_type == "TOOL_END"]
    assert len(tool_starts) == 1 and tool_starts[0].status == "RUNNING"
    assert tool_starts[0].duration_ms is None
    assert len(tool_ends) == 1 and tool_ends[0].status == "SUCCESS"
    assert tool_starts[0].span_id == tool_ends[0].span_id
    assert tool_ends[0].tool_name == "incident_kb"

    # Unsupported topic records NO tools and honestly reports insufficient local KB
    events2 = []
    res2 = adapter.execute("Explain quantum chromodynamics", {}, EventEmitter(events2.append))
    assert res2.status == "SUCCESS"
    assert "does not contain verified reference information" in res2.output
    assert not any(e.event_type in ("TOOL_START", "TOOL_END", "RETRIEVAL") for e in events2)


def test_natural_language_calculator_prompts_and_genuine_breakdown():
    adapter = DemoAgentAdapter(
        {
            "agent_key": "gpt-agent",
            "name": "GPT Agent",
            "category": "General",
            "mode": "DEMO",
            "provider": "demo",
        }
    )

    prompts_4528 = [
        "Calculate (248 * 17) + (936 / 3)",
        "Calculate the following expression: (248 * 17) + (936 / 3)",
        "Calculate the following expression using the calculator tool: (248 * 17) + (936 / 3). Show the intermediate calculations.",
    ]
    for prompt in prompts_4528:
        parsed = parse_and_execute_calculation(prompt)
        assert parsed is not None
        assert parsed["total"] == 4528
        assert parsed["steps"] == [
            "248 * 17 = 4216",
            "936 / 3 = 312",
            "4216 + 312 = 4528",
        ]

        events = []
        res = adapter.execute(prompt, {}, EventEmitter(events.append))
        assert res.status == "SUCCESS"
        assert "4528" in res.output
        assert any(e.tool_name == "calculator" and e.event_type == "TOOL_END" and e.status == "SUCCESS" for e in events)

    # Specifically verify intermediate breakdown appears in response when requested
    events_bd = []
    res_bd = adapter.execute(prompts_4528[2], {}, EventEmitter(events_bd.append))
    assert "248 * 17 = 4216" in res_bd.output
    assert "936 / 3 = 312" in res_bd.output
    assert "4216 + 312 = 4528" in res_bd.output

    # Fourth prompt: decimal + parentheses
    p4 = "Please calculate the following: 12.5 * (8 + 2)"
    parsed4 = parse_and_execute_calculation(p4)
    assert parsed4 is not None
    assert parsed4["total"] == 125
    assert parsed4["steps"] == ["8 + 2 = 10", "12.5 * 10 = 125"]
    res4 = adapter.execute(p4, {}, EventEmitter([].append))
    assert res4.status == "SUCCESS"
    assert "125" in res4.output


def test_malformed_arithmetic_with_trailing_instructions_raises_cleanly():
    adapter = DemoAgentAdapter(
        {
            "agent_key": "claude-agent",
            "name": "Claude Agent",
            "category": "Data Analysis",
            "mode": "DEMO",
            "provider": "demo",
        }
    )

    bad_prompts = [
        ("Calculate the following expression: 5 + * 3. Show the intermediate calculations.", "CALC_SYNTAX_ERROR"),
        ("Please calculate: (248 * 17 + 3. Show steps.", "CALC_SYNTAX_ERROR"),
        ("Calculate the following expression: 100 / 0. Show the steps.", "CALC_DIVISION_BY_ZERO"),
        ("Calculate the following expression: __import__('os').system('echo hi'). Show result.", "CALC_DISALLOWED_SYNTAX"),
    ]
    for prompt, expected_code in bad_prompts:
        with pytest.raises(CalculatorError) as exc_info:
            parse_and_execute_calculation(prompt)
        assert exc_info.value.code == expected_code

        events = []
        res = adapter.execute(prompt, {}, EventEmitter(events.append))
        assert res.status == "FAILED"
        assert res.error_code == expected_code
        assert any(e.event_type == "TOOL_END" and e.status == "FAILED" for e in events)


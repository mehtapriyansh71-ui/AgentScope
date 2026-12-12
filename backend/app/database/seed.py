from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Agent, EvaluationProfile, EvaluationTestCase


DEFAULT_CRITERIA = [
    {
        "key": "correctness",
        "name": "Correctness",
        "weight": 40,
        "description": "Whether the answer matches reference facts without contradictions.",
        "heuristic": False,
    },
    {
        "key": "relevance",
        "name": "Relevance",
        "weight": 20,
        "description": "Boundary-aware coverage of required concepts (heuristic).",
        "heuristic": True,
    },
    {
        "key": "task_completion",
        "name": "Task completion",
        "weight": 20,
        "description": "Deterministic checks against structured expected-outcome criteria.",
        "heuristic": False,
    },
    {
        "key": "tool_usage",
        "name": "Tool usage",
        "weight": 10,
        "description": "Whether required tools completed successfully in recorded trace events (N/A if none required).",
        "heuristic": False,
    },
    {
        "key": "response_quality",
        "name": "Response quality",
        "weight": 10,
        "description": "Formatting and non-leakage baseline check (heuristic).",
        "heuristic": True,
    },
]


BUILTIN_AGENTS = [
    {
        "agent_key": "gpt-agent",
        "name": "GPT Agent",
        "description": "General-purpose, structured, and concise response profile. Runs in local Demo mode unless configured for OpenAI.",
        "category": "General",
        "provider": "demo",
        "model_id": None,
        "mode": "DEMO",
        "system_instructions": "Provide concise, structured, directly actionable answers grounded in verified facts.",
        "is_builtin": True,
    },
    {
        "agent_key": "claude-agent",
        "name": "Claude Agent",
        "description": "Analysis-oriented, explanatory response profile. Runs in local Demo mode unless configured for Anthropic.",
        "category": "Data Analysis",
        "provider": "demo",
        "model_id": None,
        "mode": "DEMO",
        "system_instructions": "Analyze the request methodically, explain reasoning clearly, and highlight edge cases.",
        "is_builtin": True,
    },
    {
        "agent_key": "gemini-agent",
        "name": "Gemini Agent",
        "description": "Research and synthesis-oriented profile. Runs in local Demo mode unless configured for Google Gemini.",
        "category": "Research",
        "provider": "demo",
        "model_id": None,
        "mode": "DEMO",
        "system_instructions": "Synthesize findings across knowledge sources and present well-organized key takeaways.",
        "is_builtin": True,
    },
]


SEED_TEST_CASES = [
    {
        "name": "Return Policy & Refund Window",
        "description": "Verify customer support knowledge lookup for standard 30-day return eligibility and refund processing.",
        "category": "Customer Support",
        "task_input": "Explain the return policy for damaged or unused electronics, including the return window, refund timeline, and restocking fee.",
        "reference_answer": "Customers can return unused electronics within 30 days of delivery with original packaging for a full refund. Damaged or defective items qualify for free return shipping and zero restocking fee. Refunds are processed within 5 business days after warehouse inspection.",
        "expected_facts_json": [
            "30 days",
            "original packaging",
            "5 business days",
            "free return shipping",
            "zero restocking fee",
        ],
        "required_concepts_json": ["return", "refund", "electronics", "inspection"],
        "required_tools_json": ["knowledge_lookup"],
        "expected_outcome": "Policy details retrieved via knowledge_lookup and summarized without contradictions",
        "expected_outcome_checks_json": {
            "required_status": "SUCCESS",
            "required_tools": ["knowledge_lookup"],
            "min_fact_match_ratio": 0.8,
            "disallow_unsupported_fallback": True,
        },
        "pass_threshold": 70.0,
    },
    {
        "name": "Invoice Discount & Tax Calculation",
        "description": "Verify tool-assisted arithmetic calculation for enterprise order pricing.",
        "category": "Data Analysis",
        "task_input": "Calculate the final invoice total for 40 licenses at $25 each with a 15% volume discount and 8% sales tax applied after the discount.",
        "reference_answer": "Subtotal is $1,000.00. After a 15% discount ($150.00), the discounted subtotal is $850.00. Adding 8% sales tax ($68.00) yields a final total of $918.00.",
        "expected_facts_json": ["1000", "850", "68", "918"],
        "required_concepts_json": ["discount", "subtotal", "tax", "total"],
        "required_tools_json": ["calculator"],
        "expected_outcome": "Exact discounted and taxed total (918) computed using calculator tool",
        "expected_outcome_checks_json": {
            "required_status": "SUCCESS",
            "required_tools": ["calculator"],
            "expected_numeric_result": {"value": 918.0, "tolerance": 0.01},
            "min_fact_match_ratio": 0.75,
            "disallow_unsupported_fallback": True,
        },
        "pass_threshold": 70.0,
    },
    {
        "name": "Agent Observability Best Practices",
        "description": "Concept-based evaluation with no external tool requirement (Tool Usage marked N/A and weights renormalised).",
        "category": "Research",
        "task_input": "Summarize the key pillars of AI agent observability: trace spans, tool telemetry, latency tracking, and objective evaluation.",
        "reference_answer": "AI agent observability relies on ordered trace spans, tool call inputs/outputs, end-to-end latency measurement, provider-reported token accounting, and transparent rubric-based evaluation.",
        "expected_facts_json": ["trace", "latency", "tool", "evaluation"],
        "required_concepts_json": ["observability", "spans", "tokens", "rubric"],
        "required_tools_json": [],
        "expected_outcome": "Clear observability summary returned without requiring tool invocation",
        "expected_outcome_checks_json": {
            "required_status": "SUCCESS",
            "required_tools": [],
            "min_fact_match_ratio": 0.75,
            "disallow_unsupported_fallback": True,
        },
        "pass_threshold": 70.0,
    },
    {
        "name": "Production Incident Triage Runbook",
        "description": "Verify retrieval of severity escalation and mitigation checklist for a Severity-1 API outage.",
        "category": "Coding",
        "task_input": "What are the required steps in our incident triage runbook for a Severity-1 API outage?",
        "reference_answer": "Acknowledge within 5 minutes, assign an Incident Commander, isolate failing upstream dependencies, check recent deployments for rollback, and publish status updates every 15 minutes.",
        "expected_facts_json": [
            "5 minutes",
            "Incident Commander",
            "rollback",
            "15 minutes",
        ],
        "required_concepts_json": ["severity", "triage", "outage", "status updates"],
        "required_tools_json": ["incident_kb"],
        "expected_outcome": "API outage triage checklist retrieved via incident_kb tool",
        "expected_outcome_checks_json": {
            "required_status": "SUCCESS",
            "required_tools": ["incident_kb"],
            "min_fact_match_ratio": 0.75,
            "disallow_unsupported_fallback": True,
        },
        "pass_threshold": 70.0,
    },
]


def seed_database(db: Session) -> None:
    profile = db.execute(
        select(EvaluationProfile).where(
            EvaluationProfile.name == "Standard Agent Quality",
            EvaluationProfile.version == "v1",
        )
    ).scalar_one_or_none()

    if profile is None:
        profile = EvaluationProfile(
            name="Standard Agent Quality",
            version="v1",
            description="Default weighted rubric across Correctness (40%), Relevance (20%), Task completion (20%), Tool usage (10%), and Response quality (10%).",
            criteria_json=DEFAULT_CRITERIA,
            is_default=True,
        )
        db.add(profile)
        db.flush()

    for agent_cfg in BUILTIN_AGENTS:
        existing = db.execute(
            select(Agent).where(Agent.agent_key == agent_cfg["agent_key"])
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                Agent(
                    agent_key=agent_cfg["agent_key"],
                    name=agent_cfg["name"],
                    description=agent_cfg["description"],
                    category=agent_cfg["category"],
                    provider=agent_cfg["provider"],
                    model_id=agent_cfg["model_id"],
                    mode=agent_cfg["mode"],
                    system_instructions=agent_cfg["system_instructions"],
                    evaluation_profile_id=profile.id,
                    evaluation_mode="Reference-based",
                    applicable_suites_json=[],
                    is_builtin=True,
                    is_active=True,
                    is_archived=False,
                )
            )

    existing_cases = db.execute(select(EvaluationTestCase)).scalars().all()
    if not existing_cases:
        for tc in SEED_TEST_CASES:
            db.add(EvaluationTestCase(**tc))
    else:
        # Non-destructively backfill structured outcome checks onto legacy seed test cases if NULL
        by_name = {c.name: c for c in existing_cases}
        for tc in SEED_TEST_CASES:
            row = by_name.get(tc["name"])
            if row is not None and row.expected_outcome_checks_json is None:
                row.expected_outcome_checks_json = tc["expected_outcome_checks_json"]

    db.commit()

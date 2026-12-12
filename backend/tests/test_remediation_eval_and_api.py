import pytest
from sqlalchemy import select

from app.database.seed import DEFAULT_CRITERIA
from app.models.entities import Agent, Evaluation, EvaluationProfile, EvaluationTestCase
from app.services.evaluation_service import _assess_fact, compute_weighted_score, evaluate_run
from app.services.execution_service import _execute_run_in_session, create_run_record
from app.utils.url_safety import validate_custom_endpoint_url


def test_fact_negation_and_contradiction_detection():
    assert _assess_fact("Customers get a 30 days return window.", "30 days") == "matched"
    assert _assess_fact("Zero restocking fee applies on damaged electronics.", "zero restocking fee") == "matched"
    assert _assess_fact("This product is NOT eligible for a 30 days return.", "30 days") == "contradicted"
    assert _assess_fact("Returns are only accepted within 14 days.", "30 days") == "contradicted"
    assert _assess_fact("We appreciate your business.", "30 days") == "missing"


def test_rubric_validation_rejects_malformed_criteria_and_scores():
    with pytest.raises(ValueError):
        compute_weighted_score({"correctness": 80}, [{"key": "unknown", "name": "Bad", "weight": 100}])
    with pytest.raises(ValueError):
        compute_weighted_score(
            {"correctness": 80},
            [
                {"key": "correctness", "name": "C1", "weight": 50},
                {"key": "correctness", "name": "C2", "weight": 50},
            ],
        )
    with pytest.raises(ValueError):
        compute_weighted_score({"correctness": 80}, [{"key": "correctness", "name": "C", "weight": -10}])
    with pytest.raises(ValueError):
        compute_weighted_score({"correctness": 120}, DEFAULT_CRITERIA)


def test_unsupported_fallback_does_not_receive_full_task_completion(test_db_session):
    db = test_db_session()
    try:
        agent = db.execute(select(Agent).where(Agent.agent_key == "gpt-agent")).scalar_one()
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.name == "Return Policy & Refund Window")
        ).scalar_one()

        # Run an unrelated prompt attached to Return Policy test case
        run = create_run_record(
            db,
            agent=agent,
            task_input="Tell me about quantum chromodynamics",
            test_case=tc,
        )
        _execute_run_in_session(db, run.run_id)
        db.expire_all()
        ev = db.execute(
            select(Evaluation).where(Evaluation.run_id == run.id, Evaluation.is_latest.is_(True))
        ).scalar_one()
        assert ev.task_completion_score == 0.0
        assert ev.passed is False
    finally:
        db.close()


def test_evaluation_mode_needs_review_suppresses_auto_scoring(client):
    res = client.post(
        "/api/agents",
        json={
            "name": "Manual Review Only Bot",
            "description": "Forces Needs review mode",
            "category": "Customer Support",
            "mode": "DEMO",
            "provider": "demo",
            "evaluation_mode": "Needs review",
        },
    )
    assert res.status_code == 201
    agent_id = res.json()["data"]["id"]
    cases = client.get("/api/test-cases").json()["data"]
    tc = cases[0]

    run_res = client.post(
        "/api/runs",
        json={"agent_id": agent_id, "task_input": tc["task_input"], "test_case_id": tc["id"]},
    )
    run_id = run_res.json()["data"]["run_id"]
    detail = client.get(f"/api/runs/{run_id}").json()["data"]
    assert detail["status"] == "SUCCESS"
    assert detail["latest_evaluation"]["status"] == "NEEDS_REVIEW"
    assert detail["latest_evaluation"]["overall_score"] is None


def test_run_snapshots_protect_against_post_creation_edits(test_db_session):
    db = test_db_session()
    try:
        agent = db.execute(select(Agent).where(Agent.agent_key == "gpt-agent")).scalar_one()
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.name == "Return Policy & Refund Window")
        ).scalar_one()

        # Create run (snapshots agent & test case BEFORE edits)
        run = create_run_record(db, agent=agent, task_input=tc.task_input, test_case=tc)

        # Mutate test case facts AFTER run creation
        orig_facts = list(tc.expected_facts_json)
        tc.expected_facts_json = ["completely_different_fact_xyz"]
        db.commit()

        _execute_run_in_session(db, run.run_id)
        db.expire_all()
        ev = db.execute(
            select(Evaluation).where(Evaluation.run_id == run.id, Evaluation.is_latest.is_(True))
        ).scalar_one()
        assert ev.overall_score is not None and ev.overall_score >= 90.0
        assert set(ev.matched_facts_json) == set(orig_facts)
    finally:
        db.close()


def test_re_evaluation_preserves_history_with_is_latest(test_db_session):
    db = test_db_session()
    try:
        agent = db.execute(select(Agent).where(Agent.agent_key == "gpt-agent")).scalar_one()
        run = create_run_record(db, agent=agent, task_input="Explain return policy for electronics")
        _execute_run_in_session(db, run.run_id)
        db.refresh(run)

        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.name == "Return Policy & Refund Window")
        ).scalar_one()
        evaluate_run(db, run, override_test_case=tc)

        evals = db.execute(
            select(Evaluation).where(Evaluation.run_id == run.id).order_by(Evaluation.id)
        ).scalars().all()
        assert len(evals) == 2
        assert evals[0].is_latest is False
        assert evals[1].is_latest is True
        assert evals[1].status == "EVALUATED"
    finally:
        db.close()


def test_api_validation_whitespace_inactive_conflicts_and_filters(client):
    agents = client.get("/api/agents").json()["data"]
    a1, a2 = agents[0]["id"], agents[1]["id"]

    # Whitespace-only task rejected everywhere
    for url, body in [
        ("/api/runs", {"agent_id": a1, "task_input": "   \n  "}),
        ("/api/comparisons", {"agent_ids": [a1, a2], "task_input": "   "}),
    ]:
        assert client.post(url, json=body).status_code == 422

    # Duplicate agent IDs & >5 agents rejected
    assert client.post("/api/comparisons", json={"agent_ids": [a1, a1], "task_input": "hi"}).status_code == 422
    assert (
        client.post("/api/comparisons", json={"agent_ids": [1, 2, 3, 4, 5, 6], "task_input": "hi"}).status_code
        == 422
    )

    # Conflict between test_case_id and ad_hoc_reference rejected
    cases = client.get("/api/test-cases").json()["data"]
    tc_id = cases[0]["id"]
    assert (
        client.post(
            "/api/runs",
            json={
                "agent_id": a1,
                "task_input": "hi",
                "test_case_id": tc_id,
                "ad_hoc_reference": {"expected_facts": ["x"]},
            },
        ).status_code
        == 422
    )

    # Inactive test case cannot be executed in suite or comparison
    inactive_tc = client.post(
        "/api/test-cases",
        json={
            "name": "Inactive Check",
            "task_input": "Test prompt",
            "is_active": False,
        },
    ).json()["data"]
    assert (
        client.post(
            "/api/evaluation-suites/run",
            json={"test_case_id": inactive_tc["id"], "agent_ids": [a1]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/comparisons",
            json={"agent_ids": [a1, a2], "task_input": "Test", "test_case_id": inactive_tc["id"]},
        ).status_code
        == 422
    )

    # Unsupported filter values on GET /api/runs return 422
    assert client.get("/api/runs?status=BOGUS").status_code == 422
    assert client.get("/api/runs?mode=BOGUS").status_code == 422
    assert client.get("/api/runs?sort=BOGUS").status_code == 422


def test_ssrf_and_credential_allowlist_validation(client):
    for bad_url in [
        "http://127.0.0.1:8080/v1",
        "http://localhost:11434/v1",
        "http://169.254.169.254/latest/meta-data",
        "https://user:pass@api.example.com/v1",
        "https://api.example.com/v1?key=secret",
        "ftp://api.example.com/v1",
    ]:
        with pytest.raises(ValueError):
            validate_custom_endpoint_url(bad_url)

    assert validate_custom_endpoint_url("https://api.example.com/v1/") == "https://api.example.com/v1"

    bad_cred = client.post(
        "/api/agents",
        json={
            "name": "Bad Env Ref",
            "description": "Should reject arbitrary env var",
            "category": "General",
            "mode": "LIVE",
            "provider": "openai",
            "model_id": "gpt-4o-mini",
            "credential_ref": "PATH",
            "system_instructions": "Be helpful.",
        },
    )
    assert bad_cred.status_code == 422


def test_comparison_enforces_common_profile_even_if_agents_differ(test_db_session, client):
    db = test_db_session()
    try:
        alt_prof = EvaluationProfile(
            name="Strict Alt Profile",
            version="v1",
            description="Alt profile",
            criteria_json=DEFAULT_CRITERIA,
            is_default=False,
        )
        db.add(alt_prof)
        db.commit()
        db.refresh(alt_prof)

        custom_agent = client.post(
            "/api/agents",
            json={
                "name": "Alt Profile Demo",
                "description": "Uses non-default profile",
                "category": "General",
                "mode": "DEMO",
                "provider": "demo",
                "evaluation_profile_id": alt_prof.id,
            },
        ).json()["data"]

        gpt = next(a for a in client.get("/api/agents").json()["data"] if a["agent_key"] == "gpt-agent")
        tc = next(c for c in client.get("/api/test-cases").json()["data"] if "Observability" in c["name"])

        comp = client.post(
            "/api/comparisons",
            json={
                "agent_ids": [gpt["id"], custom_agent["id"]],
                "task_input": tc["task_input"],
                "test_case_id": tc["id"],
            },
        ).json()["data"]
        fetched = client.get(f"/api/comparisons/{comp['comparison_id']}").json()["data"]
        assert fetched["evaluation_profile_name"] == "Standard Agent Quality v1"
        profiles_used = {r["latest_evaluation"]["profile_version_snapshot"] for r in fetched["runs"]}
        assert profiles_used == {"Standard Agent Quality v1"}
    finally:
        db.close()

def test_health_and_seeded_builtins(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["data"]["status"] == "healthy"

    agents_res = client.get("/api/agents")
    assert agents_res.status_code == 200
    agents = agents_res.json()["data"]
    names = [a["name"] for a in agents]
    assert "GPT Agent" in names
    assert "Claude Agent" in names
    assert "Gemini Agent" in names
    assert all(a["mode"] == "DEMO" for a in agents)


def test_dashboard_starts_empty_with_null_rates_and_tokens(client):
    res = client.get("/api/dashboard/summary")
    assert res.status_code == 200
    summary = res.json()["data"]
    assert summary["total_runs"] == 0
    assert summary["success_rate"] is None
    assert summary["reported_total_tokens"] is None
    assert summary["active_agents_count"] == 3


def test_agent_validation_blocks_empty_name_and_live_without_credentials(client):
    bad_empty = client.post(
        "/api/agents",
        json={
            "name": "   ",
            "description": "Test",
            "category": "General",
            "mode": "DEMO",
            "provider": "demo",
        },
    )
    assert bad_empty.status_code == 422

    bad_live = client.post(
        "/api/agents",
        json={
            "name": "Live OpenAI Test",
            "description": "Missing credentials",
            "category": "General",
            "mode": "LIVE",
            "provider": "openai",
            "model_id": "gpt-4o-mini",
            "system_instructions": "Be helpful",
        },
    )
    assert bad_live.status_code == 422


def test_create_custom_demo_agent_execute_and_evaluate(client):
    create_res = client.post(
        "/api/agents",
        json={
            "name": "Custom Support Bot",
            "description": "Custom demo agent for support checks",
            "category": "Customer Support",
            "mode": "DEMO",
            "provider": "demo",
            "system_instructions": "Answer concisely",
        },
    )
    assert create_res.status_code == 201
    custom_agent = create_res.json()["data"]
    assert custom_agent["evaluation_profile_name"] == "Standard Agent Quality v1"

    cases = client.get("/api/test-cases").json()["data"]
    return_case = next(c for c in cases if "Return Policy" in c["name"])

    run_res = client.post(
        "/api/runs",
        json={
            "agent_id": custom_agent["id"],
            "task_input": return_case["task_input"],
            "test_case_id": return_case["id"],
        },
    )
    assert run_res.status_code == 201
    run_id = run_res.json()["data"]["run_id"]

    # TestClient runs BackgroundTasks synchronously before returning response
    detail = client.get(f"/api/runs/{run_id}").json()["data"]
    assert detail["status"] == "SUCCESS"
    assert detail["mode_snapshot"] == "DEMO"
    assert detail["input_tokens"] is None
    assert detail["output_tokens"] is None
    assert detail["latest_evaluation"]["status"] == "EVALUATED"
    assert detail["latest_evaluation"]["overall_score"] >= 90.0

    steps = client.get(f"/api/runs/{run_id}/steps").json()["data"]
    assert len(steps) >= 4
    seqs = [s["sequence_number"] for s in steps]
    assert seqs == sorted(seqs)
    assert any(s["tool_name"] == "knowledge_lookup" for s in steps)


def test_run_without_reference_marked_needs_review(client):
    agents = client.get("/api/agents").json()["data"]
    gpt_id = next(a["id"] for a in agents if a["agent_key"] == "gpt-agent")

    run_res = client.post(
        "/api/runs",
        json={
            "agent_id": gpt_id,
            "task_input": "Explain why structured logging helps debugging.",
        },
    )
    assert run_res.status_code == 201
    run_id = run_res.json()["data"]["run_id"]

    detail = client.get(f"/api/runs/{run_id}").json()["data"]
    assert detail["status"] == "SUCCESS"
    ev = detail["latest_evaluation"]
    assert ev["status"] == "NEEDS_REVIEW"
    assert ev["overall_score"] is None
    assert ev["passed"] is None


def test_failed_run_preserves_error_step(client):
    agents = client.get("/api/agents").json()["data"]
    claude_id = next(a["id"] for a in agents if a["agent_key"] == "claude-agent")

    run_res = client.post(
        "/api/runs",
        json={
            "agent_id": claude_id,
            "task_input": "[simulate-error] Check customer warranty record",
        },
    )
    assert run_res.status_code == 201
    run_id = run_res.json()["data"]["run_id"]

    detail = client.get(f"/api/runs/{run_id}").json()["data"]
    assert detail["status"] == "FAILED"
    assert detail["error_code"] == "DEMO_SIMULATED_FAILURE"
    assert detail["latest_evaluation"]["status"] == "NOT_APPLICABLE"

    steps = client.get(f"/api/runs/{run_id}/steps").json()["data"]
    assert any(s["event_type"] == "ERROR" and s["status"] == "FAILED" for s in steps)


def test_comparison_creates_independent_runs_and_preserves_history_on_archive(client):
    agents = client.get("/api/agents").json()["data"]
    gpt = next(a for a in agents if a["agent_key"] == "gpt-agent")
    gemini = next(a for a in agents if a["agent_key"] == "gemini-agent")

    cases = client.get("/api/test-cases").json()["data"]
    obs_case = next(c for c in cases if "Observability" in c["name"])

    comp_res = client.post(
        "/api/comparisons",
        json={
            "agent_ids": [gpt["id"], gemini["id"]],
            "task_input": obs_case["task_input"],
            "test_case_id": obs_case["id"],
        },
    )
    assert comp_res.status_code == 201
    comp_id = comp_res.json()["data"]["comparison_id"]

    fetched = client.get(f"/api/comparisons/{comp_id}").json()["data"]
    assert len(fetched["runs"]) == 2
    for r in fetched["runs"]:
        assert r["status"] == "SUCCESS"
        assert r["latest_evaluation"]["status"] == "EVALUATED"
        assert r["latest_evaluation"]["tool_usage_score"] is None
        assert r["latest_evaluation"]["effective_weight_sum"] == 90.0

    # Create and archive a custom agent; verify its runs remain in Run Monitor
    c_res = client.post(
        "/api/agents",
        json={
            "name": "Temp Custom",
            "description": "Will be archived",
            "category": "Custom",
            "mode": "DEMO",
            "provider": "demo",
        },
    )
    c_id = c_res.json()["data"]["id"]
    run_id = client.post(
        "/api/runs",
        json={"agent_id": c_id, "task_input": "Hello world"},
    ).json()["data"]["run_id"]

    arch_res = client.patch(f"/api/agents/{c_id}/status", json={"is_archived": True})
    assert arch_res.status_code == 200
    assert arch_res.json()["data"]["is_archived"] is True

    # Historical run still exists
    assert client.get(f"/api/runs/{run_id}").status_code == 200
    # Disabled/archived agent cannot start new runs
    blocked = client.post("/api/runs", json={"agent_id": c_id, "task_input": "Retry"})
    assert blocked.status_code == 422

    # Dashboard metrics reflect real DB runs
    dash = client.get("/api/dashboard/summary").json()["data"]
    assert dash["total_runs"] == 3
    assert dash["successful_runs"] == 3
    assert dash["reported_total_tokens"] is None


def test_live_agent_missing_env_secret_does_not_fallback_to_demo(client):
    res = client.post(
        "/api/agents",
        json={
            "name": "Live OpenAI Probe",
            "description": "Points to unset env var",
            "category": "General",
            "mode": "LIVE",
            "provider": "openai",
            "model_id": "gpt-4o-mini",
            "credential_ref": "OPENAI_API_KEY",
            "system_instructions": "Be concise.",
        },
    )
    assert res.status_code == 201
    agent = res.json()["data"]
    assert "encrypted_api_key" not in agent
    assert "api_key" not in agent

    conn = client.post(f"/api/agents/{agent['id']}/test-connection").json()["data"]
    assert conn["ok"] is False
    assert "OPENAI_API_KEY" in conn["message"]

    run_res = client.post("/api/runs", json={"agent_id": agent["id"], "task_input": "Hello"})
    run_id = run_res.json()["data"]["run_id"]
    detail = client.get(f"/api/runs/{run_id}").json()["data"]
    assert detail["status"] == "FAILED"
    assert detail["mode_snapshot"] == "LIVE"
    assert detail["error_code"] == "MISSING_CREDENTIALS"


def test_manual_evaluation_and_test_case_suite_run(client):
    agents = client.get("/api/agents").json()["data"]
    gpt_id = next(a["id"] for a in agents if a["agent_key"] == "gpt-agent")

    run_res = client.post("/api/runs", json={"agent_id": gpt_id, "task_input": "Draft an onboarding tip."})
    run_id = run_res.json()["data"]["run_id"]
    assert client.get(f"/api/runs/{run_id}").json()["data"]["latest_evaluation"]["status"] == "NEEDS_REVIEW"

    manual = client.post(
        f"/api/runs/{run_id}/evaluate/manual",
        json={
            "correctness_score": 85,
            "relevance_score": 90,
            "task_completion_score": 100,
            "tool_usage_score": None,
            "response_quality_score": 80,
            "pass_threshold": 70,
            "explanation": "Clear onboarding guidance.",
        },
    )
    assert manual.status_code == 200
    ev = manual.json()["data"]
    assert ev["evaluator_type"] == "HUMAN"
    assert ev["status"] == "EVALUATED"
    assert ev["passed"] is True

    # Create test case & run suite
    tc_res = client.post(
        "/api/test-cases",
        json={
            "name": "Custom Math Check",
            "description": "Check percentage calculation",
            "category": "Data Analysis",
            "task_input": "Calculate 20% of 450",
            "reference_answer": "90",
            "expected_facts": ["90"],
            "required_concepts": ["20%", "450"],
            "required_tools": ["calculator"],
            "expected_outcome": "Calculated 90",
            "pass_threshold": 70,
        },
    )
    assert tc_res.status_code == 201
    tc_id = tc_res.json()["data"]["id"]

    suite_res = client.post(
        "/api/evaluation-suites/run",
        json={"test_case_id": tc_id, "agent_ids": [gpt_id]},
    )
    assert suite_res.status_code == 201
    suite_run_id = suite_res.json()["data"]["runs"][0]["run_id"]
    suite_detail = client.get(f"/api/runs/{suite_run_id}").json()["data"]
    assert suite_detail["latest_evaluation"]["status"] == "EVALUATED"
    assert suite_detail["latest_evaluation"]["tool_usage_score"] == 100.0


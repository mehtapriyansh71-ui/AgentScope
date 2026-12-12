from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.registry import resolve_agent_secret
from app.models.entities import Agent, AgentRun, Evaluation, EvaluationTestCase, TraceStep
from app.schemas.agents import AgentOut
from app.schemas.runs import EvaluationSummaryOut, RunOut, TraceStepOut


def ok(data: Any) -> dict[str, Any]:
    return {"data": data}


def serialize_agent(db: Session, agent: Agent) -> AgentOut:
    runs = db.execute(select(AgentRun).where(AgentRun.agent_id == agent.id)).scalars().all()
    terminal = [r for r in runs if r.status in ("SUCCESS", "FAILED", "CANCELLED")]
    successful = [r for r in terminal if r.status == "SUCCESS"]
    durations = [r.duration_ms for r in terminal if r.duration_ms is not None]

    evals = (
        db.execute(
            select(Evaluation)
            .join(AgentRun, Evaluation.run_id == AgentRun.id)
            .where(
                AgentRun.agent_id == agent.id,
                Evaluation.is_latest.is_(True),
                Evaluation.status == "EVALUATED",
                Evaluation.overall_score.is_not(None),
            )
        )
        .scalars()
        .all()
    )

    if agent.mode == "DEMO":
        cred_ok = True
    else:
        secret, _ = resolve_agent_secret(agent)
        cred_ok = bool(secret)

    return AgentOut(
        id=agent.id,
        agent_key=agent.agent_key,
        name=agent.name,
        description=agent.description,
        category=agent.category,
        provider=agent.provider,
        model_id=agent.model_id,
        mode=agent.mode,
        system_instructions=agent.system_instructions,
        base_url=agent.base_url,
        credential_ref=agent.credential_ref,
        has_stored_key=bool(agent.encrypted_api_key),
        credential_configured=cred_ok,
        request_timeout_sec=agent.request_timeout_sec,
        evaluation_profile_id=agent.evaluation_profile_id,
        evaluation_profile_name=(
            f"{agent.evaluation_profile.name} {agent.evaluation_profile.version}"
            if agent.evaluation_profile
            else "Standard Agent Quality v1"
        ),
        evaluation_mode=agent.evaluation_mode,
        applicable_suites=list(agent.applicable_suites_json or []),
        is_builtin=agent.is_builtin,
        is_active=agent.is_active,
        is_archived=agent.is_archived,
        run_count=len(runs),
        success_rate=round((len(successful) / len(terminal)) * 100.0, 2) if terminal else None,
        avg_latency_ms=round(sum(durations) / len(durations), 2) if durations else None,
        avg_eval_score=round(sum(e.overall_score for e in evals) / len(evals), 2) if evals else None,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


def serialize_evaluation(ev: Evaluation) -> EvaluationSummaryOut:
    return EvaluationSummaryOut(
        id=ev.id,
        status=ev.status,
        evaluator_type=ev.evaluator_type,
        profile_version_snapshot=ev.profile_version_snapshot,
        correctness_score=ev.correctness_score,
        relevance_score=ev.relevance_score,
        task_completion_score=ev.task_completion_score,
        tool_usage_score=ev.tool_usage_score,
        response_quality_score=ev.response_quality_score,
        overall_score=ev.overall_score,
        passed=ev.passed,
        applicable_criteria_json=list(ev.applicable_criteria_json or []),
        effective_weight_sum=ev.effective_weight_sum,
        matched_facts_json=list(ev.matched_facts_json or []),
        missing_facts_json=list(ev.missing_facts_json or []),
        contradicted_facts_json=list(ev.contradicted_facts_json or []),
        is_latest=bool(getattr(ev, "is_latest", True)),
        explanation=ev.explanation,
        test_case_id=ev.test_case_id,
        created_at=ev.created_at,
    )


def serialize_run(db: Session, run: AgentRun) -> RunOut:
    agent_name = None
    if run.agent_config_snapshot_json and run.agent_config_snapshot_json.get("name"):
        agent_name = run.agent_config_snapshot_json["name"]
    elif run.agent:
        agent_name = run.agent.name
    else:
        agent_name = f"Agent #{run.agent_id}"

    tc_name = None
    if run.test_case_snapshot_json and run.test_case_snapshot_json.get("name"):
        tc_name = run.test_case_snapshot_json["name"]
    elif run.test_case:
        tc_name = run.test_case.name
    elif run.evaluation_test_case_id:
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == run.evaluation_test_case_id)
        ).scalar_one_or_none()
        tc_name = tc.name if tc else None

    latest_eval = None
    if run.evaluations:
        latest_eval_row = next((e for e in run.evaluations if getattr(e, "is_latest", False)), run.evaluations[0])
        latest_eval = serialize_evaluation(latest_eval_row)

    return RunOut(
        id=run.id,
        run_id=run.run_id,
        comparison_id=run.comparison_id,
        agent_id=run.agent_id,
        agent_name=agent_name,
        task_input=run.task_input,
        final_output=run.final_output,
        status=run.status,
        mode_snapshot=run.mode_snapshot,
        provider_snapshot=run.provider_snapshot,
        model_snapshot=run.model_snapshot,
        evaluation_test_case_id=run.evaluation_test_case_id,
        evaluation_test_case_name=tc_name,
        started_at=run.started_at,
        completed_at=run.completed_at,
        duration_ms=run.duration_ms,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        error_code=run.error_code,
        error_message=run.error_message,
        latest_evaluation=latest_eval,
        created_at=run.created_at,
    )


def serialize_step(step: TraceStep) -> TraceStepOut:
    return TraceStepOut(
        id=step.id,
        sequence_number=step.sequence_number,
        span_id=step.span_id,
        parent_span_id=step.parent_span_id,
        event_type=step.event_type,
        step_name=step.step_name,
        step_type=step.step_type,
        status=step.status,
        started_at=step.started_at,
        completed_at=step.completed_at,
        duration_ms=step.duration_ms,
        input_summary=step.input_summary,
        output_summary=step.output_summary,
        tool_name=step.tool_name,
        error_code=step.error_code,
        error_message=step.error_message,
        metadata_json=dict(step.metadata_json or {}),
    )

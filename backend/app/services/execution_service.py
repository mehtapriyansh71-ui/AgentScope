from datetime import datetime, timezone
import logging
import time
from typing import Any, Optional
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.agents.base import EventEmitter, TraceEventPayload
from app.agents.registry import get_adapter_for_config
from app.database.session import SessionLocal
from app.models.entities import (
    Agent,
    AgentRun,
    Evaluation,
    EvaluationProfile,
    EvaluationTestCase,
)
from app.services.evaluation_service import evaluate_run
from app.services.monitoring_service import MonitoringService, sanitize_trace_text

logger = logging.getLogger(__name__)


def build_agent_config_snapshot(agent: Agent) -> dict[str, Any]:
    """Build a safe, non-secret execution snapshot of an Agent at run creation time."""
    profile = agent.evaluation_profile
    return {
        "id": agent.id,
        "agent_key": agent.agent_key,
        "name": agent.name,
        "category": agent.category,
        "mode": agent.mode,
        "provider": agent.provider,
        "model_id": agent.model_id,
        "base_url": agent.base_url,
        "credential_ref": agent.credential_ref,
        "has_stored_key": bool(agent.encrypted_api_key),
        "system_instructions": agent.system_instructions,
        "request_timeout_sec": agent.request_timeout_sec,
        "evaluation_profile_id": agent.evaluation_profile_id,
        "evaluation_profile_version": (
            f"{profile.name} {profile.version}" if profile else "Standard Agent Quality v1"
        ),
        "evaluation_mode": agent.evaluation_mode,
        "agent_updated_at": agent.updated_at.isoformat() if agent.updated_at else None,
    }


def build_test_case_snapshot(tc: EvaluationTestCase) -> dict[str, Any]:
    return {
        "id": tc.id,
        "version": getattr(tc, "version", 1) or 1,
        "name": tc.name,
        "category": tc.category,
        "task_input": tc.task_input,
        "reference_answer": tc.reference_answer,
        "expected_facts": list(tc.expected_facts_json or []),
        "required_concepts": list(tc.required_concepts_json or []),
        "required_tools": list(tc.required_tools_json or []),
        "expected_outcome": tc.expected_outcome,
        "expected_outcome_checks": tc.expected_outcome_checks_json,
        "pass_threshold": float(tc.pass_threshold or 70.0),
    }


def build_profile_snapshot(profile: EvaluationProfile) -> dict[str, Any]:
    return {
        "id": profile.id,
        "name": profile.name,
        "version": profile.version,
        "criteria": list(profile.criteria_json or []),
    }


def create_run_record(
    db: Session,
    agent: Agent,
    task_input: str,
    test_case: Optional[EvaluationTestCase] = None,
    test_case_id: Optional[int] = None,
    ad_hoc_reference: Optional[dict] = None,
    comparison_id: Optional[str] = None,
    override_profile: Optional[EvaluationProfile] = None,
) -> AgentRun:
    run_uuid = f"run_{uuid.uuid4().hex[:12]}"

    resolved_tc = test_case
    if resolved_tc is None and test_case_id is not None:
        resolved_tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == test_case_id)
        ).scalar_one_or_none()

    profile = override_profile or agent.evaluation_profile
    if profile is None:
        profile = db.execute(
            select(EvaluationProfile).where(EvaluationProfile.id == agent.evaluation_profile_id)
        ).scalar_one_or_none()

    agent_snapshot = build_agent_config_snapshot(agent)
    if profile is not None:
        agent_snapshot["evaluation_profile_id"] = profile.id
        agent_snapshot["evaluation_profile_version"] = f"{profile.name} {profile.version}"

    run = AgentRun(
        run_id=run_uuid,
        comparison_id=comparison_id,
        agent_id=agent.id,
        task_input=task_input,
        ad_hoc_reference_json=ad_hoc_reference,
        agent_config_snapshot_json=agent_snapshot,
        test_case_snapshot_json=build_test_case_snapshot(resolved_tc) if resolved_tc else None,
        eval_profile_snapshot_json=build_profile_snapshot(profile) if profile else None,
        status="QUEUED",
        mode_snapshot=agent.mode,
        provider_snapshot=agent.provider,
        model_snapshot=agent.model_id,
        evaluation_test_case_id=resolved_tc.id if resolved_tc else test_case_id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def execute_run_by_id(run_id: str) -> None:
    """
    Background worker entrypoint (single-process MVP prototype).
    Opens an isolated SQLAlchemy session, claims the run atomically, executes, and evaluates.
    """
    db = SessionLocal()
    try:
        _execute_run_in_session(db, run_id)
    finally:
        db.close()


def _safe_ensure_terminal_evaluation(db: Session, run: AgentRun, monitor: MonitoringService, root_span_id: str) -> None:
    try:
        ev = evaluate_run(db, run)
        monitor.record_event(
            TraceEventPayload(
                event_type="EVALUATION",
                step_name=f"Evaluation ({ev.status})",
                step_type="evaluation",
                status="SUCCESS" if ev.status in ("EVALUATED", "NEEDS_REVIEW", "NOT_APPLICABLE") else "FAILED",
                parent_span_id=root_span_id,
                output_summary=(
                    f"Overall score: {ev.overall_score}/100 ({'Pass' if ev.passed else 'Fail'})"
                    if ev.overall_score is not None
                    else f"{ev.status}: {ev.explanation[:160]}"
                ),
                metadata_json={
                    "evaluation_id": ev.id,
                    "status": ev.status,
                    "profile": ev.profile_version_snapshot,
                },
            )
        )
    except Exception as eval_exc:
        logger.exception("Evaluation failed for run_id=%s", run.run_id)
        monitor.record_event(
            TraceEventPayload(
                event_type="ERROR",
                step_name="Evaluation Step Failed",
                step_type="evaluation",
                status="FAILED",
                parent_span_id=root_span_id,
                error_code="EVALUATION_ERROR",
                error_message=sanitize_trace_text(str(eval_exc), 300),
            )
        )


def _execute_run_in_session(db: Session, run_id: str) -> None:
    now = datetime.now(timezone.utc)
    # Atomic claim: only transition QUEUED -> RUNNING once
    claim_res = db.execute(
        update(AgentRun)
        .where(AgentRun.run_id == run_id, AgentRun.status == "QUEUED")
        .values(status="RUNNING", started_at=now)
    )
    db.commit()
    if claim_res.rowcount != 1:
        return

    run = db.execute(
        select(AgentRun)
        .options(joinedload(AgentRun.agent).joinedload(Agent.evaluation_profile), joinedload(AgentRun.test_case))
        .where(AgentRun.run_id == run_id)
    ).unique().scalar_one_or_none()
    if run is None:
        return

    monitor = MonitoringService(db, run.id)
    root_span_id = EventEmitter.new_span_id()
    t_start = time.perf_counter()

    monitor.record_event(
        TraceEventPayload(
            event_type="INPUT_RECEIVED",
            step_name="Task Claimed & Accepted",
            step_type="lifecycle",
            status="SUCCESS",
            span_id=root_span_id,
            parent_span_id=None,
            duration_ms=0,
            input_summary=run.task_input[:240],
            metadata_json={
                "run_id": run.run_id,
                "mode": run.mode_snapshot,
                "provider": run.provider_snapshot,
                "model": run.model_snapshot,
            },
        )
    )

    agent = run.agent
    snapshot = dict(run.agent_config_snapshot_json or {})
    if not snapshot and agent is not None:
        snapshot = build_agent_config_snapshot(agent)

    if agent is None:
        elapsed_ms = max(0, int((time.perf_counter() - t_start) * 1000))
        run.status = "FAILED"
        run.error_code = "AGENT_NOT_FOUND"
        run.error_message = "Associated agent record was not found."
        run.completed_at = datetime.now(timezone.utc)
        run.duration_ms = elapsed_ms
        db.commit()
        monitor.record_event(
            TraceEventPayload(
                event_type="RUN_COMPLETED",
                step_name="Run Terminated (Agent Missing)",
                step_type="lifecycle",
                status="FAILED",
                span_id=root_span_id,
                parent_span_id=None,
                duration_ms=elapsed_ms,
                error_code=run.error_code,
                error_message=run.error_message,
            )
        )
        _safe_ensure_terminal_evaluation(db, run, monitor, root_span_id)
        return

    if agent.is_archived or not agent.is_active:
        elapsed_ms = max(0, int((time.perf_counter() - t_start) * 1000))
        run.status = "FAILED"
        run.error_code = "AGENT_UNAVAILABLE"
        run.error_message = "Agent was disabled or archived before execution began."
        run.completed_at = datetime.now(timezone.utc)
        run.duration_ms = elapsed_ms
        db.commit()
        monitor.record_event(
            TraceEventPayload(
                event_type="RUN_COMPLETED",
                step_name="Run Terminated (Agent Unavailable)",
                step_type="lifecycle",
                status="FAILED",
                span_id=root_span_id,
                parent_span_id=None,
                duration_ms=elapsed_ms,
                error_code=run.error_code,
                error_message=run.error_message,
            )
        )
        _safe_ensure_terminal_evaluation(db, run, monitor, root_span_id)
        return

    try:
        adapter, secret_err = get_adapter_for_config(snapshot, encrypted_api_key=agent.encrypted_api_key)
        if secret_err and snapshot.get("mode") == "LIVE":
            elapsed_ms = max(0, int((time.perf_counter() - t_start) * 1000))
            monitor.record_event(
                TraceEventPayload(
                    event_type="ERROR",
                    step_name="Credential Resolution Failed",
                    step_type="error",
                    status="FAILED",
                    parent_span_id=root_span_id,
                    duration_ms=elapsed_ms,
                    error_code="MISSING_CREDENTIALS",
                    error_message=secret_err,
                )
            )
            run.status = "FAILED"
            run.error_code = "MISSING_CREDENTIALS"
            run.error_message = secret_err
            run.completed_at = datetime.now(timezone.utc)
            run.duration_ms = elapsed_ms
            db.commit()
            monitor.record_event(
                TraceEventPayload(
                    event_type="RUN_COMPLETED",
                    step_name="Run Terminated with Failure",
                    step_type="lifecycle",
                    status="FAILED",
                    span_id=root_span_id,
                    parent_span_id=None,
                    duration_ms=elapsed_ms,
                    error_code=run.error_code,
                    error_message=run.error_message,
                )
            )
            _safe_ensure_terminal_evaluation(db, run, monitor, root_span_id)
            return

        emitter = EventEmitter(monitor.record_event, root_span_id=root_span_id)
        result = adapter.execute(
            task_input=run.task_input,
            context={"run_id": run.run_id, "test_case_id": run.evaluation_test_case_id},
            emitter=emitter,
        )

        elapsed_ms = max(0, int((time.perf_counter() - t_start) * 1000))
        run.completed_at = datetime.now(timezone.utc)
        run.duration_ms = elapsed_ms
        run.input_tokens = result.input_tokens
        run.output_tokens = result.output_tokens

        if result.status == "SUCCESS":
            run.status = "SUCCESS"
            run.final_output = result.output
            if result.provider_metadata.get("model_id"):
                run.model_snapshot = result.provider_metadata["model_id"]
            db.commit()
            monitor.record_event(
                TraceEventPayload(
                    event_type="RUN_COMPLETED",
                    step_name="Run Completed",
                    step_type="lifecycle",
                    status="SUCCESS",
                    span_id=root_span_id,
                    parent_span_id=None,
                    duration_ms=elapsed_ms,
                    output_summary="Execution succeeded and final output persisted",
                )
            )
        else:
            run.status = "FAILED"
            run.error_code = result.error_code or "EXECUTION_FAILED"
            run.error_message = sanitize_trace_text(result.error_message or "Agent execution failed.", 500)
            db.commit()
            monitor.record_event(
                TraceEventPayload(
                    event_type="RUN_COMPLETED",
                    step_name="Run Terminated with Failure",
                    step_type="lifecycle",
                    status="FAILED",
                    span_id=root_span_id,
                    parent_span_id=None,
                    duration_ms=elapsed_ms,
                    error_code=run.error_code,
                    error_message=run.error_message,
                )
            )

        db.refresh(run)
        _safe_ensure_terminal_evaluation(db, run, monitor, root_span_id)

    except Exception as exc:
        elapsed_ms = max(0, int((time.perf_counter() - t_start) * 1000))
        safe_err = sanitize_trace_text(str(exc), 300) or "Unexpected execution error."
        logger.exception("Unhandled error during run_id=%s", run.run_id)
        try:
            db.rollback()
            run.status = "FAILED"
            run.error_code = "UNHANDLED_EXECUTION_ERROR"
            run.error_message = safe_err
            run.completed_at = datetime.now(timezone.utc)
            run.duration_ms = elapsed_ms
            db.commit()
        except Exception:
            logger.exception("Failed to save FAILED terminal state for run_id=%s", run.run_id)
            return

        monitor.record_event(
            TraceEventPayload(
                event_type="ERROR",
                step_name="Unexpected Execution Error",
                step_type="error",
                status="FAILED",
                parent_span_id=root_span_id,
                duration_ms=elapsed_ms,
                error_code="UNHANDLED_EXECUTION_ERROR",
                error_message=safe_err,
            )
        )
        monitor.record_event(
            TraceEventPayload(
                event_type="RUN_COMPLETED",
                step_name="Run Terminated with Error",
                step_type="lifecycle",
                status="FAILED",
                span_id=root_span_id,
                parent_span_id=None,
                duration_ms=elapsed_ms,
                error_code="UNHANDLED_EXECUTION_ERROR",
                error_message=safe_err,
            )
        )
        _safe_ensure_terminal_evaluation(db, run, monitor, root_span_id)


def recover_interrupted_runs(db: Session) -> int:
    """
    On backend startup, mark any leftover QUEUED or RUNNING runs from an interrupted
    previous process as FAILED (WORKER_INTERRUPTED) with recovery trace & evaluation records.
    """
    stale_runs = db.execute(
        select(AgentRun)
        .options(joinedload(AgentRun.agent).joinedload(Agent.evaluation_profile), joinedload(AgentRun.evaluations))
        .where(AgentRun.status.in_(["QUEUED", "RUNNING"]))
    ).unique().scalars().all()

    recovered = 0
    now = datetime.now(timezone.utc)
    for run in stale_runs:
        monitor = MonitoringService(db, run.id)
        run.status = "FAILED"
        run.error_code = "WORKER_INTERRUPTED"
        run.error_message = (
            "In-process background worker was interrupted by server shutdown or restart before completion."
        )
        run.completed_at = now
        if run.started_at is not None:
            started = run.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            run.duration_ms = max(0, int((now - started).total_seconds() * 1000))
        db.commit()

        monitor.record_event(
            TraceEventPayload(
                event_type="RUN_COMPLETED",
                step_name="Run Interrupted by Server Restart",
                step_type="lifecycle",
                status="FAILED",
                duration_ms=run.duration_ms,
                error_code="WORKER_INTERRUPTED",
                error_message=run.error_message,
            )
        )
        has_eval = db.execute(select(Evaluation).where(Evaluation.run_id == run.id)).scalars().first()
        if has_eval is None:
            evaluate_run(db, run)
        recovered += 1

    return recovered

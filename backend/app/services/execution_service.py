from datetime import datetime, timezone
import time
from typing import Optional
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import EventEmitter, TraceEventPayload
from app.agents.registry import get_adapter_for_agent
from app.database.session import SessionLocal
from app.models.entities import Agent, AgentRun, EvaluationTestCase
from app.services.evaluation_service import evaluate_run
from app.services.monitoring_service import MonitoringService


def create_run_record(
    db: Session,
    agent: Agent,
    task_input: str,
    test_case_id: Optional[int] = None,
    ad_hoc_reference: Optional[dict] = None,
    comparison_id: Optional[str] = None,
) -> AgentRun:
    run_uuid = f"run_{uuid.uuid4().hex[:12]}"
    run = AgentRun(
        run_id=run_uuid,
        comparison_id=comparison_id,
        agent_id=agent.id,
        task_input=task_input,
        ad_hoc_reference_json=ad_hoc_reference,
        status="QUEUED",
        mode_snapshot=agent.mode,
        provider_snapshot=agent.provider,
        model_snapshot=agent.model_id,
        evaluation_test_case_id=test_case_id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def execute_run_by_id(run_id: str) -> None:
    """
    Background worker entrypoint (single-process MVP prototype).
    Opens its own SQLAlchemy session, executes the run, captures trace spans, and triggers evaluation.
    """
    db = SessionLocal()
    try:
        _execute_run_in_session(db, run_id)
    finally:
        db.close()


def _execute_run_in_session(db: Session, run_id: str) -> None:
    run = db.execute(select(AgentRun).where(AgentRun.run_id == run_id)).scalar_one_or_none()
    if run is None:
        return

    agent = db.execute(select(Agent).where(Agent.id == run.agent_id)).scalar_one_or_none()
    if agent is None:
        run.status = "FAILED"
        run.error_code = "AGENT_NOT_FOUND"
        run.error_message = "Associated agent record was not found."
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        return

    monitor = MonitoringService(db, run.id)

    run.status = "RUNNING"
    run.started_at = datetime.now(timezone.utc)
    db.commit()

    t_start = time.perf_counter()

    monitor.record_event(
        TraceEventPayload(
            event_type="INPUT_RECEIVED",
            step_name="Task Queued & Accepted",
            step_type="lifecycle",
            status="SUCCESS",
            duration_ms=1,
            input_summary=run.task_input[:200],
            metadata_json={
                "run_id": run.run_id,
                "mode": run.mode_snapshot,
                "provider": run.provider_snapshot,
                "model": run.model_snapshot,
            },
        )
    )

    try:
        adapter, secret_err = get_adapter_for_agent(agent)
        if secret_err and agent.mode == "LIVE":
            monitor.record_event(
                TraceEventPayload(
                    event_type="ERROR",
                    step_name="Credential Resolution Failed",
                    step_type="error",
                    status="FAILED",
                    duration_ms=int((time.perf_counter() - t_start) * 1000),
                    error_code="MISSING_CREDENTIALS",
                    error_message=secret_err,
                )
            )
            run.status = "FAILED"
            run.error_code = "MISSING_CREDENTIALS"
            run.error_message = secret_err
            run.completed_at = datetime.now(timezone.utc)
            run.duration_ms = max(1, int((time.perf_counter() - t_start) * 1000))
            db.commit()
            evaluate_run(db, run)
            return

        emitter = EventEmitter(monitor.record_event)
        result = adapter.execute(
            task_input=run.task_input,
            context={"run_id": run.run_id, "test_case_id": run.evaluation_test_case_id},
            emitter=emitter,
        )

        elapsed_ms = max(1, int((time.perf_counter() - t_start) * 1000))
        run.completed_at = datetime.now(timezone.utc)
        run.duration_ms = elapsed_ms
        run.input_tokens = result.input_tokens
        run.output_tokens = result.output_tokens

        if result.status == "SUCCESS":
            run.status = "SUCCESS"
            run.final_output = result.output
            if result.provider_metadata.get("model_id"):
                run.model_snapshot = result.provider_metadata["model_id"]
            monitor.record_event(
                TraceEventPayload(
                    event_type="RUN_COMPLETED",
                    step_name="Run Completed",
                    step_type="lifecycle",
                    status="SUCCESS",
                    duration_ms=elapsed_ms,
                    output_summary="Execution succeeded and final output stored",
                )
            )
        else:
            run.status = "FAILED"
            run.error_code = result.error_code or "EXECUTION_FAILED"
            run.error_message = result.error_message or "Agent execution failed."
            monitor.record_event(
                TraceEventPayload(
                    event_type="RUN_COMPLETED",
                    step_name="Run Terminated with Failure",
                    step_type="lifecycle",
                    status="FAILED",
                    duration_ms=elapsed_ms,
                    error_code=run.error_code,
                    error_message=run.error_message,
                )
            )
        db.commit()
        db.refresh(run)

        # Trigger evaluation independently
        try:
            test_case = None
            if run.evaluation_test_case_id:
                test_case = db.execute(
                    select(EvaluationTestCase).where(EvaluationTestCase.id == run.evaluation_test_case_id)
                ).scalar_one_or_none()
            ev = evaluate_run(db, run, override_test_case=test_case)
            monitor.record_event(
                TraceEventPayload(
                    event_type="EVALUATION",
                    step_name=f"Evaluation ({ev.status})",
                    step_type="evaluation",
                    status="SUCCESS" if ev.status in ("EVALUATED", "NEEDS_REVIEW") else "FAILED",
                    output_summary=(
                        f"Overall score: {ev.overall_score}/100 ({'Pass' if ev.passed else 'Fail'})"
                        if ev.overall_score is not None
                        else ev.status
                    ),
                    metadata_json={
                        "evaluation_id": ev.id,
                        "status": ev.status,
                        "profile": ev.profile_version_snapshot,
                    },
                )
            )
        except Exception as eval_exc:
            monitor.record_event(
                TraceEventPayload(
                    event_type="ERROR",
                    step_name="Evaluation Step Failed",
                    step_type="evaluation",
                    status="FAILED",
                    error_code="EVALUATION_ERROR",
                    error_message=str(eval_exc)[:240],
                )
            )
    except Exception as exc:
        elapsed_ms = max(1, int((time.perf_counter() - t_start) * 1000))
        safe_err = str(exc)[:300]
        run.status = "FAILED"
        run.error_code = "UNHANDLED_EXECUTION_ERROR"
        run.error_message = safe_err
        run.completed_at = datetime.now(timezone.utc)
        run.duration_ms = elapsed_ms
        db.commit()
        monitor.record_event(
            TraceEventPayload(
                event_type="ERROR",
                step_name="Unexpected Execution Error",
                step_type="error",
                status="FAILED",
                duration_ms=elapsed_ms,
                error_code="UNHANDLED_EXECUTION_ERROR",
                error_message=safe_err,
            )
        )

from datetime import datetime, timezone

from sqlalchemy import select

from app.models.entities import Agent, AgentRun, Evaluation, TraceStep
from app.services.execution_service import (
    _execute_run_in_session,
    create_run_record,
    recover_interrupted_runs,
)


def test_atomic_claim_prevents_duplicate_execution(test_db_session):
    db = test_db_session()
    try:
        agent = db.execute(select(Agent).where(Agent.agent_key == "gpt-agent")).scalar_one()
        run = create_run_record(db, agent=agent, task_input="20% of 450")

        # First execution claims QUEUED -> RUNNING -> SUCCESS
        _execute_run_in_session(db, run.run_id)
        db.expire_all()
        first_steps = db.execute(
            select(TraceStep).where(TraceStep.run_id == run.id).order_by(TraceStep.sequence_number)
        ).scalars().all()
        assert len(first_steps) >= 4
        assert sum(1 for s in first_steps if s.event_type == "RUN_COMPLETED") == 1

        # Second invocation must skip cleanly without duplicating steps or mutating terminal run
        _execute_run_in_session(db, run.run_id)
        db.expire_all()
        second_steps = db.execute(
            select(TraceStep).where(TraceStep.run_id == run.id).order_by(TraceStep.sequence_number)
        ).scalars().all()
        assert len(second_steps) == len(first_steps)
    finally:
        db.close()


def test_startup_recovery_marks_stale_queued_and_running_runs_interrupted(test_db_session):
    db = test_db_session()
    try:
        agent = db.execute(select(Agent).where(Agent.agent_key == "claude-agent")).scalar_one()
        r_queued = create_run_record(db, agent=agent, task_input="Stale queued task")
        r_running = create_run_record(db, agent=agent, task_input="Stale running task")
        r_running.status = "RUNNING"
        r_running.started_at = datetime.now(timezone.utc)
        db.commit()

        count = recover_interrupted_runs(db)
        assert count == 2

        db.expire_all()
        for rid in (r_queued.run_id, r_running.run_id):
            row = db.execute(select(AgentRun).where(AgentRun.run_id == rid)).scalar_one()
            assert row.status == "FAILED"
            assert row.error_code == "WORKER_INTERRUPTED"
            assert row.completed_at is not None
            steps = db.execute(select(TraceStep).where(TraceStep.run_id == row.id)).scalars().all()
            assert any(s.event_type == "RUN_COMPLETED" and s.status == "FAILED" for s in steps)
            ev = db.execute(select(Evaluation).where(Evaluation.run_id == row.id)).scalar_one_or_none()
            assert ev is not None
            assert ev.status == "NOT_APPLICABLE"
    finally:
        db.close()


def test_agent_missing_during_execution_records_terminal_trace_and_eval(test_db_session):
    db = test_db_session()
    try:
        agent = db.execute(select(Agent).where(Agent.agent_key == "gemini-agent")).scalar_one()
        run = create_run_record(db, agent=agent, task_input="Test unavailable agent")
        agent.is_active = False
        db.commit()

        _execute_run_in_session(db, run.run_id)
        db.expire_all()
        row = db.execute(select(AgentRun).where(AgentRun.run_id == run.run_id)).scalar_one()
        assert row.status == "FAILED"
        assert row.error_code == "AGENT_UNAVAILABLE"
        assert row.completed_at is not None
        steps = db.execute(select(TraceStep).where(TraceStep.run_id == row.id)).scalars().all()
        assert any(s.event_type == "RUN_COMPLETED" and s.status == "FAILED" for s in steps)
        ev = db.execute(select(Evaluation).where(Evaluation.run_id == row.id)).scalar_one_or_none()
        assert ev is not None
        assert ev.status == "NOT_APPLICABLE"
    finally:
        db.close()

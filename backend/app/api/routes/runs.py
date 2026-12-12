from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.agents.base import TraceEventPayload
from app.api.serializers import ok, serialize_evaluation, serialize_run, serialize_step
from app.database.session import get_db
from app.models.entities import Agent, AgentRun, EvaluationTestCase, TraceStep
from app.schemas.evaluations import EvaluateRunRequest, ManualEvaluationRequest
from app.schemas.runs import RunCreate
from app.services.evaluation_service import evaluate_run, submit_manual_evaluation
from app.services.execution_service import create_run_record, execute_run_by_id
from app.services.monitoring_service import MonitoringService

router = APIRouter(prefix="/runs", tags=["runs"])

VALID_RUN_STATUSES = {"QUEUED", "RUNNING", "SUCCESS", "FAILED", "CANCELLED"}
VALID_RUN_MODES = {"DEMO", "LIVE"}
VALID_RUN_SORTS = {"newest", "oldest", "duration_desc", "duration_asc"}


@router.post("", status_code=201)
def create_run(
    payload: RunCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    agent = (
        db.execute(
            select(Agent).options(joinedload(Agent.evaluation_profile)).where(Agent.id == payload.agent_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if agent is None:
        raise HTTPException(status_code=404, detail="Selected agent not found.")
    if agent.is_archived:
        raise HTTPException(status_code=422, detail="Cannot execute an archived agent.")
    if not agent.is_active:
        raise HTTPException(status_code=422, detail="Agent is currently disabled. Enable it before running tasks.")

    tc = None
    if payload.test_case_id is not None:
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == payload.test_case_id)
        ).scalar_one_or_none()
        if tc is None:
            raise HTTPException(status_code=404, detail="Selected test case not found.")
        if not tc.is_active:
            raise HTTPException(status_code=422, detail="Selected test case is inactive and cannot be executed.")

    ad_hoc_dict = payload.ad_hoc_reference.model_dump() if payload.ad_hoc_reference else None
    run = create_run_record(
        db=db,
        agent=agent,
        task_input=payload.task_input,
        test_case=tc,
        test_case_id=payload.test_case_id,
        ad_hoc_reference=ad_hoc_dict,
    )
    background_tasks.add_task(execute_run_by_id, run.run_id)

    loaded = (
        db.execute(
            select(AgentRun)
            .options(joinedload(AgentRun.agent), joinedload(AgentRun.test_case), joinedload(AgentRun.evaluations))
            .where(AgentRun.id == run.id)
        )
        .unique()
        .scalar_one()
    )
    return ok(serialize_run(db, loaded))


@router.get("")
def list_runs(
    search: Optional[str] = Query(default=None, max_length=200),
    agent_id: Optional[int] = Query(default=None),
    status: Optional[str] = Query(default=None),
    mode: Optional[str] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    sort: str = Query(default="newest"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    if status is not None and status.upper() not in VALID_RUN_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported status filter '{status}'. Allowed: {', '.join(sorted(VALID_RUN_STATUSES))}",
        )
    if mode is not None and mode.upper() not in VALID_RUN_MODES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported mode filter '{mode}'. Allowed: DEMO, LIVE",
        )
    if sort not in VALID_RUN_SORTS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported sort '{sort}'. Allowed: {', '.join(sorted(VALID_RUN_SORTS))}",
        )

    filters = []
    if agent_id is not None:
        filters.append(AgentRun.agent_id == agent_id)
    if status:
        filters.append(AgentRun.status == status.upper())
    if mode:
        filters.append(AgentRun.mode_snapshot == mode.upper())
    if days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        filters.append(AgentRun.created_at >= cutoff)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                AgentRun.run_id.ilike(pattern),
                AgentRun.task_input.ilike(pattern),
                Agent.name.ilike(pattern),
            )
        )

    count_stmt = select(func.count(AgentRun.id)).join(Agent, AgentRun.agent_id == Agent.id)
    for f in filters:
        count_stmt = count_stmt.where(f)
    total = int(db.execute(count_stmt).scalar_one() or 0)

    stmt = (
        select(AgentRun)
        .join(Agent, AgentRun.agent_id == Agent.id)
        .options(
            joinedload(AgentRun.agent),
            joinedload(AgentRun.test_case),
            joinedload(AgentRun.evaluations),
        )
    )
    for f in filters:
        stmt = stmt.where(f)

    if sort == "oldest":
        stmt = stmt.order_by(asc(AgentRun.created_at), asc(AgentRun.id))
    elif sort == "duration_desc":
        stmt = stmt.order_by(desc(AgentRun.duration_ms), desc(AgentRun.created_at))
    elif sort == "duration_asc":
        stmt = stmt.order_by(asc(AgentRun.duration_ms), desc(AgentRun.created_at))
    else:
        stmt = stmt.order_by(desc(AgentRun.created_at), desc(AgentRun.id))

    stmt = stmt.offset(offset).limit(limit)
    paged = db.execute(stmt).unique().scalars().all()
    return ok({"items": [serialize_run(db, r) for r in paged], "total": total, "limit": limit, "offset": offset})


@router.get("/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = (
        db.execute(
            select(AgentRun)
            .options(
                joinedload(AgentRun.agent),
                joinedload(AgentRun.test_case),
                joinedload(AgentRun.evaluations),
            )
            .where(AgentRun.run_id == run_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return ok(serialize_run(db, run))


@router.get("/{run_id}/steps")
def get_run_steps(run_id: str, db: Session = Depends(get_db)):
    run = db.execute(select(AgentRun).where(AgentRun.run_id == run_id)).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    steps = db.execute(
        select(TraceStep).where(TraceStep.run_id == run.id).order_by(TraceStep.sequence_number)
    ).scalars().all()
    return ok([serialize_step(s) for s in steps])


@router.get("/{run_id}/evaluation")
def get_run_evaluations(run_id: str, db: Session = Depends(get_db)):
    run = (
        db.execute(select(AgentRun).options(joinedload(AgentRun.evaluations)).where(AgentRun.run_id == run_id))
        .unique()
        .scalar_one_or_none()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return ok([serialize_evaluation(e) for e in run.evaluations])


@router.post("/{run_id}/evaluate")
def trigger_run_evaluation(
    run_id: str,
    payload: Optional[EvaluateRunRequest] = None,
    db: Session = Depends(get_db),
):
    run = (
        db.execute(
            select(AgentRun)
            .options(joinedload(AgentRun.agent).joinedload(Agent.evaluation_profile), joinedload(AgentRun.test_case))
            .where(AgentRun.run_id == run_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    if run.status in ("QUEUED", "RUNNING"):
        raise HTTPException(status_code=422, detail="Cannot evaluate a run before it reaches a terminal state.")

    override_tc = None
    if payload and payload.test_case_id is not None:
        override_tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == payload.test_case_id)
        ).scalar_one_or_none()
        if override_tc is None:
            raise HTTPException(status_code=404, detail="Test case not found.")
        if not override_tc.is_active:
            raise HTTPException(status_code=422, detail="Selected test case is inactive.")

    ev = evaluate_run(db, run, override_test_case=override_tc)
    MonitoringService(db, run.id).record_event(
        TraceEventPayload(
            event_type="EVALUATION",
            step_name=f"Explicit Re-evaluation ({ev.status})",
            step_type="evaluation",
            status="SUCCESS" if ev.status in ("EVALUATED", "NEEDS_REVIEW", "NOT_APPLICABLE") else "FAILED",
            output_summary=(
                f"Overall score: {ev.overall_score}/100 ({'Pass' if ev.passed else 'Fail'})"
                if ev.overall_score is not None
                else ev.status
            ),
            metadata_json={"evaluation_id": ev.id, "status": ev.status, "explicit": True},
        )
    )
    return ok(serialize_evaluation(ev))


@router.post("/{run_id}/evaluate/manual")
def create_manual_evaluation(
    run_id: str,
    payload: ManualEvaluationRequest,
    db: Session = Depends(get_db),
):
    run = (
        db.execute(
            select(AgentRun).options(joinedload(AgentRun.agent).joinedload(Agent.evaluation_profile)).where(AgentRun.run_id == run_id)
        )
        .unique()
        .scalar_one_or_none()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    if run.status != "SUCCESS":
        raise HTTPException(status_code=422, detail="Manual quality scoring requires a completed SUCCESS run.")

    ev = submit_manual_evaluation(db, run, payload)
    MonitoringService(db, run.id).record_event(
        TraceEventPayload(
            event_type="EVALUATION",
            step_name="Manual Human Review Saved",
            step_type="evaluation",
            status="SUCCESS",
            output_summary=f"Human score: {ev.overall_score}/100 ({'Pass' if ev.passed else 'Fail'})",
            metadata_json={"evaluation_id": ev.id, "evaluator_type": "HUMAN"},
        )
    )
    return ok(serialize_evaluation(ev))

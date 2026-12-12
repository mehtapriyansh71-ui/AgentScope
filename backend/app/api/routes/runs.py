from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import ok, serialize_evaluation, serialize_run, serialize_step
from app.database.session import get_db
from app.models.entities import Agent, AgentRun, EvaluationTestCase, TraceStep
from app.schemas.evaluations import EvaluateRunRequest, ManualEvaluationRequest
from app.schemas.runs import RunCreate
from app.services.evaluation_service import evaluate_run, submit_manual_evaluation
from app.services.execution_service import create_run_record, execute_run_by_id

router = APIRouter(prefix="/runs", tags=["runs"])


@router.post("", status_code=201)
def create_run(
    payload: RunCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    agent = db.execute(select(Agent).where(Agent.id == payload.agent_id)).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=404, detail="Selected agent not found.")
    if agent.is_archived:
        raise HTTPException(status_code=422, detail="Cannot execute an archived agent.")
    if not agent.is_active:
        raise HTTPException(status_code=422, detail="Agent is currently disabled. Enable it before running tasks.")

    if payload.test_case_id is not None:
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == payload.test_case_id)
        ).scalar_one_or_none()
        if tc is None:
            raise HTTPException(status_code=404, detail="Selected test case not found.")

    ad_hoc_dict = payload.ad_hoc_reference.model_dump() if payload.ad_hoc_reference else None
    run = create_run_record(
        db=db,
        agent=agent,
        task_input=payload.task_input,
        test_case_id=payload.test_case_id,
        ad_hoc_reference=ad_hoc_dict,
    )
    background_tasks.add_task(execute_run_by_id, run.run_id)

    loaded = db.execute(
        select(AgentRun)
        .options(joinedload(AgentRun.agent), joinedload(AgentRun.test_case), joinedload(AgentRun.evaluations))
        .where(AgentRun.id == run.id)
    ).unique().scalar_one()
    return ok(serialize_run(db, loaded))


@router.get("")
def list_runs(
    search: Optional[str] = Query(default=None),
    agent_id: Optional[int] = Query(default=None),
    status: Optional[str] = Query(default=None),
    mode: Optional[str] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    sort: str = Query(default="newest"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(AgentRun).options(
        joinedload(AgentRun.agent),
        joinedload(AgentRun.test_case),
        joinedload(AgentRun.evaluations),
    )

    if agent_id is not None:
        stmt = stmt.where(AgentRun.agent_id == agent_id)
    if status:
        stmt = stmt.where(AgentRun.status == status.upper())
    if mode:
        stmt = stmt.where(AgentRun.mode_snapshot == mode.upper())
    if days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        stmt = stmt.where(AgentRun.created_at >= cutoff)

    if sort == "oldest":
        stmt = stmt.order_by(asc(AgentRun.created_at))
    elif sort == "duration_desc":
        stmt = stmt.order_by(desc(AgentRun.duration_ms), desc(AgentRun.created_at))
    elif sort == "duration_asc":
        stmt = stmt.order_by(asc(AgentRun.duration_ms), desc(AgentRun.created_at))
    else:
        stmt = stmt.order_by(desc(AgentRun.created_at))

    all_runs = db.execute(stmt).unique().scalars().all()

    if search:
        q = search.lower().strip()
        all_runs = [
            r
            for r in all_runs
            if q in r.run_id.lower()
            or q in r.task_input.lower()
            or (r.agent and q in r.agent.name.lower())
        ]

    total = len(all_runs)
    paged = all_runs[offset : offset + limit]
    return ok({"items": [serialize_run(db, r) for r in paged], "total": total, "limit": limit, "offset": offset})


@router.get("/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.execute(
        select(AgentRun)
        .options(
            joinedload(AgentRun.agent),
            joinedload(AgentRun.test_case),
            joinedload(AgentRun.evaluations),
        )
        .where(AgentRun.run_id == run_id)
    ).unique().scalar_one_or_none()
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
    run = db.execute(
        select(AgentRun).options(joinedload(AgentRun.evaluations)).where(AgentRun.run_id == run_id)
    ).unique().scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return ok([serialize_evaluation(e) for e in run.evaluations])


@router.post("/{run_id}/evaluate")
def trigger_run_evaluation(
    run_id: str,
    payload: Optional[EvaluateRunRequest] = None,
    db: Session = Depends(get_db),
):
    run = db.execute(
        select(AgentRun)
        .options(joinedload(AgentRun.agent).joinedload(Agent.evaluation_profile), joinedload(AgentRun.test_case))
        .where(AgentRun.run_id == run_id)
    ).unique().scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")

    override_tc = None
    if payload and payload.test_case_id is not None:
        override_tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == payload.test_case_id)
        ).scalar_one_or_none()
        if override_tc is None:
            raise HTTPException(status_code=404, detail="Test case not found.")

    ev = evaluate_run(db, run, override_test_case=override_tc)
    return ok(serialize_evaluation(ev))


@router.post("/{run_id}/evaluate/manual")
def create_manual_evaluation(
    run_id: str,
    payload: ManualEvaluationRequest,
    db: Session = Depends(get_db),
):
    run = db.execute(
        select(AgentRun).options(joinedload(AgentRun.agent).joinedload(Agent.evaluation_profile)).where(AgentRun.run_id == run_id)
    ).unique().scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    if run.status != "SUCCESS":
        raise HTTPException(status_code=422, detail="Manual quality scoring requires a completed SUCCESS run.")

    ev = submit_manual_evaluation(db, run, payload)
    return ok(serialize_evaluation(ev))

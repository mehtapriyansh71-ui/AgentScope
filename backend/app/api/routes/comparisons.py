import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import ok, serialize_run
from app.database.session import get_db
from app.models.entities import Agent, AgentRun, Comparison, EvaluationTestCase
from app.schemas.comparisons import ComparisonCreate, ComparisonOut
from app.services.execution_service import create_run_record, execute_run_by_id

router = APIRouter(prefix="/comparisons", tags=["comparisons"])


@router.post("", status_code=201)
def create_comparison(
    payload: ComparisonCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    unique_ids = list(dict.fromkeys(payload.agent_ids))
    if len(unique_ids) < 2:
        raise HTTPException(status_code=422, detail="Select at least 2 distinct agents to compare.")

    agents = db.execute(
        select(Agent).where(Agent.id.in_(unique_ids), Agent.is_archived.is_(False))
    ).scalars().all()
    if len(agents) != len(unique_ids):
        raise HTTPException(status_code=404, detail="One or more selected agents were not found or are archived.")
    inactive = [a.name for a in agents if not a.is_active]
    if inactive:
        raise HTTPException(status_code=422, detail=f"Disabled agents cannot participate in comparison: {', '.join(inactive)}")

    tc_name = None
    if payload.test_case_id is not None:
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == payload.test_case_id)
        ).scalar_one_or_none()
        if tc is None:
            raise HTTPException(status_code=404, detail="Selected test case not found.")
        tc_name = tc.name

    comp_id = f"cmp_{uuid.uuid4().hex[:12]}"
    comp = Comparison(
        comparison_id=comp_id,
        task_input=payload.task_input,
        test_case_id=payload.test_case_id,
    )
    db.add(comp)
    db.commit()
    db.refresh(comp)

    ad_hoc_dict = payload.ad_hoc_reference.model_dump() if payload.ad_hoc_reference else None
    ordered_agents = sorted(agents, key=lambda a: unique_ids.index(a.id))
    run_outs = []
    for agent in ordered_agents:
        run = create_run_record(
            db=db,
            agent=agent,
            task_input=payload.task_input,
            test_case_id=payload.test_case_id,
            ad_hoc_reference=ad_hoc_dict,
            comparison_id=comp_id,
        )
        background_tasks.add_task(execute_run_by_id, run.run_id)
        loaded = db.execute(
            select(AgentRun)
            .options(joinedload(AgentRun.agent), joinedload(AgentRun.test_case), joinedload(AgentRun.evaluations))
            .where(AgentRun.id == run.id)
        ).unique().scalar_one()
        run_outs.append(serialize_run(db, loaded))

    return ok(
        ComparisonOut(
            comparison_id=comp.comparison_id,
            task_input=comp.task_input,
            test_case_id=comp.test_case_id,
            test_case_name=tc_name,
            created_at=comp.created_at,
            runs=run_outs,
        )
    )


@router.get("")
def list_comparisons(limit: int = 20, db: Session = Depends(get_db)):
    comps = db.execute(select(Comparison).order_by(desc(Comparison.created_at)).limit(limit)).scalars().all()
    items = []
    for comp in comps:
        runs = db.execute(
            select(AgentRun)
            .options(joinedload(AgentRun.agent), joinedload(AgentRun.test_case), joinedload(AgentRun.evaluations))
            .where(AgentRun.comparison_id == comp.comparison_id)
            .order_by(AgentRun.id)
        ).unique().scalars().all()
        tc_name = None
        if comp.test_case_id:
            tc = db.execute(
                select(EvaluationTestCase).where(EvaluationTestCase.id == comp.test_case_id)
            ).scalar_one_or_none()
            tc_name = tc.name if tc else None
        items.append(
            ComparisonOut(
                comparison_id=comp.comparison_id,
                task_input=comp.task_input,
                test_case_id=comp.test_case_id,
                test_case_name=tc_name,
                created_at=comp.created_at,
                runs=[serialize_run(db, r) for r in runs],
            )
        )
    return ok(items)


@router.get("/{comparison_id}")
def get_comparison(comparison_id: str, db: Session = Depends(get_db)):
    comp = db.execute(
        select(Comparison).where(Comparison.comparison_id == comparison_id)
    ).scalar_one_or_none()
    if comp is None:
        raise HTTPException(status_code=404, detail="Comparison not found.")

    runs = db.execute(
        select(AgentRun)
        .options(joinedload(AgentRun.agent), joinedload(AgentRun.test_case), joinedload(AgentRun.evaluations))
        .where(AgentRun.comparison_id == comparison_id)
        .order_by(AgentRun.id)
    ).unique().scalars().all()

    tc_name = None
    if comp.test_case_id:
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == comp.test_case_id)
        ).scalar_one_or_none()
        tc_name = tc.name if tc else None

    return ok(
        ComparisonOut(
            comparison_id=comp.comparison_id,
            task_input=comp.task_input,
            test_case_id=comp.test_case_id,
            test_case_name=tc_name,
            created_at=comp.created_at,
            runs=[serialize_run(db, r) for r in runs],
        )
    )

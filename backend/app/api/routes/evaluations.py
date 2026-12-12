from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import ok, serialize_run
from app.database.session import get_db
from app.models.entities import Agent, AgentRun, EvaluationProfile, EvaluationTestCase
from app.schemas.evaluations import (
    EvaluationProfileOut,
    SuiteRunRequest,
    TestCaseCreate,
    TestCaseOut,
    TestCaseUpdate,
)
from app.services.execution_service import create_run_record, execute_run_by_id

router = APIRouter(tags=["evaluations"])


@router.get("/evaluation-profiles")
def list_evaluation_profiles(db: Session = Depends(get_db)):
    profiles = db.execute(select(EvaluationProfile).order_by(EvaluationProfile.id)).scalars().all()
    return ok([EvaluationProfileOut.model_validate(p, from_attributes=True) for p in profiles])


@router.get("/test-cases")
def list_test_cases(active_only: bool = False, db: Session = Depends(get_db)):
    stmt = select(EvaluationTestCase).order_by(desc(EvaluationTestCase.id))
    if active_only:
        stmt = stmt.where(EvaluationTestCase.is_active.is_(True))
    cases = db.execute(stmt).scalars().all()
    return ok([TestCaseOut.model_validate(c, from_attributes=True) for c in cases])


@router.post("/test-cases", status_code=201)
def create_test_case(payload: TestCaseCreate, db: Session = Depends(get_db)):
    tc = EvaluationTestCase(
        name=payload.name,
        description=payload.description,
        category=payload.category,
        task_input=payload.task_input,
        reference_answer=payload.reference_answer,
        expected_facts_json=payload.expected_facts,
        required_concepts_json=payload.required_concepts,
        required_tools_json=payload.required_tools,
        expected_outcome=payload.expected_outcome,
        expected_outcome_checks_json=(
            payload.expected_outcome_checks.model_dump() if payload.expected_outcome_checks else None
        ),
        version=1,
        pass_threshold=payload.pass_threshold,
        is_active=payload.is_active,
    )
    db.add(tc)
    db.commit()
    db.refresh(tc)
    return ok(TestCaseOut.model_validate(tc, from_attributes=True))


@router.put("/test-cases/{test_case_id}")
def update_test_case(test_case_id: int, payload: TestCaseUpdate, db: Session = Depends(get_db)):
    tc = db.execute(
        select(EvaluationTestCase).where(EvaluationTestCase.id == test_case_id)
    ).scalar_one_or_none()
    if tc is None:
        raise HTTPException(status_code=404, detail="Test case not found.")

    tc.name = payload.name
    tc.description = payload.description
    tc.category = payload.category
    tc.task_input = payload.task_input
    tc.reference_answer = payload.reference_answer
    tc.expected_facts_json = payload.expected_facts
    tc.required_concepts_json = payload.required_concepts
    tc.required_tools_json = payload.required_tools
    tc.expected_outcome = payload.expected_outcome
    tc.expected_outcome_checks_json = (
        payload.expected_outcome_checks.model_dump() if payload.expected_outcome_checks else None
    )
    tc.version = (tc.version or 1) + 1
    tc.pass_threshold = payload.pass_threshold
    tc.is_active = payload.is_active

    db.commit()
    db.refresh(tc)
    return ok(TestCaseOut.model_validate(tc, from_attributes=True))


@router.post("/evaluation-suites/run", status_code=201)
def run_evaluation_suite(
    payload: SuiteRunRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    tc = db.execute(
        select(EvaluationTestCase).where(EvaluationTestCase.id == payload.test_case_id)
    ).scalar_one_or_none()
    if tc is None:
        raise HTTPException(status_code=404, detail="Test case not found.")
    if not tc.is_active:
        raise HTTPException(status_code=422, detail="Inactive test cases cannot be executed in a suite.")

    if len(payload.agent_ids) != len(set(payload.agent_ids)):
        raise HTTPException(status_code=422, detail="Duplicate agent IDs are not allowed.")

    agents = (
        db.execute(
            select(Agent)
            .options(joinedload(Agent.evaluation_profile))
            .where(Agent.id.in_(payload.agent_ids), Agent.is_archived.is_(False))
        )
        .unique()
        .scalars()
        .all()
    )
    if len(agents) != len(payload.agent_ids):
        raise HTTPException(status_code=404, detail="One or more selected agents were not found or are archived.")
    inactive = [a.name for a in agents if not a.is_active]
    if inactive:
        raise HTTPException(status_code=422, detail=f"Disabled agents cannot run: {', '.join(inactive)}")

    ordered_agents = sorted(agents, key=lambda a: payload.agent_ids.index(a.id))
    created_runs = []
    for agent in ordered_agents:
        run = create_run_record(
            db=db,
            agent=agent,
            task_input=tc.task_input,
            test_case=tc,
            test_case_id=tc.id,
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
        created_runs.append(serialize_run(db, loaded))

    return ok({"test_case_id": tc.id, "runs": created_runs})

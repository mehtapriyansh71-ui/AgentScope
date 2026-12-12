from typing import Optional
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from app.api.serializers import ok, serialize_run
from app.database.session import get_db
from app.models.entities import Agent, AgentRun, Comparison, EvaluationProfile, EvaluationTestCase
from app.schemas.comparisons import ComparisonCreate, ComparisonOut
from app.services.execution_service import (
    build_profile_snapshot,
    build_test_case_snapshot,
    create_run_record,
    execute_run_by_id,
)

router = APIRouter(prefix="/comparisons", tags=["comparisons"])


def _resolve_common_comparison_profile(db: Session, agents: list[Agent]) -> EvaluationProfile:
    profile_ids = {a.evaluation_profile_id for a in agents}
    if len(profile_ids) == 1:
        prof = db.execute(
            select(EvaluationProfile).where(EvaluationProfile.id == next(iter(profile_ids)))
        ).scalar_one_or_none()
        if prof is not None:
            return prof

    # Force common default evaluation profile so all compared agents are scored on the exact same rubric
    default_prof = db.execute(
        select(EvaluationProfile).where(EvaluationProfile.is_default.is_(True))
    ).scalar_one_or_none()
    if default_prof is None:
        default_prof = db.execute(select(EvaluationProfile)).scalars().first()
    if default_prof is None:
        raise HTTPException(status_code=500, detail="Default evaluation profile is missing.")
    return default_prof


@router.post("", status_code=201)
def create_comparison(
    payload: ComparisonCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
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
        raise HTTPException(
            status_code=422,
            detail=f"Disabled agents cannot participate in comparison: {', '.join(inactive)}",
        )

    tc = None
    tc_name = None
    if payload.test_case_id is not None:
        tc = db.execute(
            select(EvaluationTestCase).where(EvaluationTestCase.id == payload.test_case_id)
        ).scalar_one_or_none()
        if tc is None:
            raise HTTPException(status_code=404, detail="Selected test case not found.")
        if not tc.is_active:
            raise HTTPException(status_code=422, detail="Inactive test cases cannot be used in comparisons.")
        tc_name = tc.name

    common_profile = _resolve_common_comparison_profile(db, agents)
    profile_label = f"{common_profile.name} {common_profile.version}"

    comp_id = f"cmp_{uuid.uuid4().hex[:12]}"
    comp = Comparison(
        comparison_id=comp_id,
        task_input=payload.task_input,
        test_case_id=payload.test_case_id,
        evaluation_profile_id=common_profile.id,
        evaluation_profile_snapshot_json=build_profile_snapshot(common_profile),
        test_case_snapshot_json=build_test_case_snapshot(tc) if tc else None,
    )
    db.add(comp)
    db.commit()
    db.refresh(comp)

    ad_hoc_dict = payload.ad_hoc_reference.model_dump() if payload.ad_hoc_reference else None
    ordered_agents = sorted(agents, key=lambda a: payload.agent_ids.index(a.id))
    run_outs = []
    for agent in ordered_agents:
        run = create_run_record(
            db=db,
            agent=agent,
            task_input=payload.task_input,
            test_case=tc,
            test_case_id=payload.test_case_id,
            ad_hoc_reference=ad_hoc_dict,
            comparison_id=comp_id,
            override_profile=common_profile,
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
        run_outs.append(serialize_run(db, loaded))

    return ok(
        ComparisonOut(
            comparison_id=comp.comparison_id,
            task_input=comp.task_input,
            test_case_id=comp.test_case_id,
            test_case_name=tc_name,
            evaluation_profile_name=profile_label,
            created_at=comp.created_at,
            runs=run_outs,
        )
    )


def _comparison_profile_label(comp: Comparison) -> Optional[str]:
    snap = comp.evaluation_profile_snapshot_json
    if snap and snap.get("name"):
        return f"{snap['name']} {snap.get('version', '')}".strip()
    return None


@router.get("")
def list_comparisons(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    comps = db.execute(select(Comparison).order_by(desc(Comparison.created_at)).limit(limit)).scalars().all()
    if not comps:
        return ok([])

    comp_ids = [c.comparison_id for c in comps]
    all_runs = (
        db.execute(
            select(AgentRun)
            .options(joinedload(AgentRun.agent), joinedload(AgentRun.test_case), joinedload(AgentRun.evaluations))
            .where(AgentRun.comparison_id.in_(comp_ids))
            .order_by(AgentRun.id)
        )
        .unique()
        .scalars()
        .all()
    )
    runs_by_comp: dict[str, list[AgentRun]] = {cid: [] for cid in comp_ids}
    for r in all_runs:
        if r.comparison_id in runs_by_comp:
            runs_by_comp[r.comparison_id].append(r)

    tc_ids = {c.test_case_id for c in comps if c.test_case_id is not None}
    tc_map: dict[int, str] = {}
    if tc_ids:
        tcs = db.execute(select(EvaluationTestCase).where(EvaluationTestCase.id.in_(tc_ids))).scalars().all()
        tc_map = {t.id: t.name for t in tcs}

    items = []
    for comp in comps:
        tc_name = (
            comp.test_case_snapshot_json.get("name")
            if comp.test_case_snapshot_json
            else tc_map.get(comp.test_case_id)
        )
        items.append(
            ComparisonOut(
                comparison_id=comp.comparison_id,
                task_input=comp.task_input,
                test_case_id=comp.test_case_id,
                test_case_name=tc_name,
                evaluation_profile_name=_comparison_profile_label(comp),
                created_at=comp.created_at,
                runs=[serialize_run(db, r) for r in runs_by_comp.get(comp.comparison_id, [])],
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

    runs = (
        db.execute(
            select(AgentRun)
            .options(joinedload(AgentRun.agent), joinedload(AgentRun.test_case), joinedload(AgentRun.evaluations))
            .where(AgentRun.comparison_id == comparison_id)
            .order_by(AgentRun.id)
        )
        .unique()
        .scalars()
        .all()
    )

    tc_name = comp.test_case_snapshot_json.get("name") if comp.test_case_snapshot_json else None
    if tc_name is None and comp.test_case_id:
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
            evaluation_profile_name=_comparison_profile_label(comp),
            created_at=comp.created_at,
            runs=[serialize_run(db, r) for r in runs],
        )
    )

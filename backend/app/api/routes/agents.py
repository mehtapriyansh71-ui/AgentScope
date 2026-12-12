import re
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.agents.registry import get_adapter_for_agent
from app.api.serializers import ok, serialize_agent
from app.config import get_settings
from app.database.session import get_db
from app.models.entities import Agent, EvaluationProfile
from app.schemas.agents import (
    AgentCreate,
    AgentStatusUpdate,
    AgentUpdate,
    ConnectionTestOut,
)
from app.utils.crypto import CredentialEncryptionError, encrypt_secret

router = APIRouter(prefix="/agents", tags=["agents"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "agent"
    return f"{base[:60]}-{uuid.uuid4().hex[:6]}"


def _default_profile_id(db: Session, requested_id: Optional[int]) -> int:
    if requested_id is not None:
        profile = db.execute(
            select(EvaluationProfile).where(EvaluationProfile.id == requested_id)
        ).scalar_one_or_none()
        if profile is None:
            raise HTTPException(status_code=422, detail="Selected evaluation profile does not exist.")
        return profile.id

    default_profile = db.execute(
        select(EvaluationProfile).where(EvaluationProfile.is_default.is_(True))
    ).scalar_one_or_none()
    if default_profile is None:
        default_profile = db.execute(select(EvaluationProfile)).scalars().first()
    if default_profile is None:
        raise HTTPException(status_code=500, detail="Default evaluation profile is missing.")
    return default_profile.id


@router.get("/credentials/env-options")
def list_env_credential_options():
    status = get_settings().get_env_credential_status()
    return ok(
        [
            {"env_var": name, "configured": is_set}
            for name, is_set in status.items()
        ]
    )


@router.get("")
def list_agents(
    search: Optional[str] = Query(default=None),
    provider: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    mode: Optional[str] = Query(default=None),
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    stmt = select(Agent).options(joinedload(Agent.evaluation_profile)).order_by(Agent.id)
    if not include_archived:
        stmt = stmt.where(Agent.is_archived.is_(False))
    agents = db.execute(stmt).scalars().all()

    results = []
    for agent in agents:
        if search:
            q = search.lower().strip()
            if q not in agent.name.lower() and q not in agent.description.lower() and q not in agent.agent_key.lower():
                continue
        if provider and agent.provider != provider:
            continue
        if category and agent.category != category:
            continue
        if mode and agent.mode != mode.upper():
            continue
        results.append(serialize_agent(db, agent))

    return ok(results)


@router.post("", status_code=201)
def create_agent(payload: AgentCreate, db: Session = Depends(get_db)):
    profile_id = _default_profile_id(db, payload.evaluation_profile_id)
    encrypted_key = None
    if payload.mode == "LIVE" and payload.api_key and payload.api_key.strip():
        try:
            encrypted_key = encrypt_secret(payload.api_key)
        except CredentialEncryptionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    agent = Agent(
        agent_key=_slugify(payload.name),
        name=payload.name,
        description=payload.description,
        category=payload.category,
        provider=payload.provider,
        model_id=payload.model_id,
        mode=payload.mode,
        system_instructions=payload.system_instructions,
        base_url=payload.base_url if payload.provider == "custom" else None,
        credential_ref=payload.credential_ref if payload.mode == "LIVE" else None,
        encrypted_api_key=encrypted_key,
        request_timeout_sec=payload.request_timeout_sec,
        evaluation_profile_id=profile_id,
        evaluation_mode=payload.evaluation_mode,
        applicable_suites_json=payload.applicable_suites,
        is_builtin=False,
        is_active=payload.is_active,
        is_archived=False,
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    agent = db.execute(
        select(Agent).options(joinedload(Agent.evaluation_profile)).where(Agent.id == agent.id)
    ).scalar_one()
    return ok(serialize_agent(db, agent))


@router.get("/{agent_id}")
def get_agent(agent_id: int, db: Session = Depends(get_db)):
    agent = db.execute(
        select(Agent).options(joinedload(Agent.evaluation_profile)).where(Agent.id == agent_id)
    ).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return ok(serialize_agent(db, agent))


@router.put("/{agent_id}")
def update_agent(agent_id: int, payload: AgentUpdate, db: Session = Depends(get_db)):
    agent = db.execute(
        select(Agent).options(joinedload(Agent.evaluation_profile)).where(Agent.id == agent_id)
    ).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")

    profile_id = _default_profile_id(db, payload.evaluation_profile_id)

    if payload.mode == "LIVE":
        has_new_key = bool(payload.api_key and payload.api_key.strip())
        has_cred_ref = bool(payload.credential_ref and payload.credential_ref.strip())
        kept_stored_key = bool(agent.encrypted_api_key and not payload.clear_stored_key)
        if not (has_new_key or has_cred_ref or kept_stored_key):
            raise HTTPException(
                status_code=422,
                detail="Live mode requires a credential environment variable or API key.",
            )

        if has_new_key:
            try:
                agent.encrypted_api_key = encrypt_secret(payload.api_key)
            except CredentialEncryptionError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        elif payload.clear_stored_key:
            agent.encrypted_api_key = None

        agent.credential_ref = payload.credential_ref.strip() if has_cred_ref else None
    else:
        agent.credential_ref = None
        if payload.clear_stored_key:
            agent.encrypted_api_key = None

    agent.name = payload.name
    agent.description = payload.description
    agent.category = payload.category
    agent.mode = payload.mode
    agent.provider = payload.provider
    agent.model_id = payload.model_id
    agent.base_url = payload.base_url if payload.provider == "custom" else None
    agent.system_instructions = payload.system_instructions
    agent.request_timeout_sec = payload.request_timeout_sec
    agent.evaluation_profile_id = profile_id
    agent.evaluation_mode = payload.evaluation_mode
    agent.applicable_suites_json = payload.applicable_suites
    agent.is_active = payload.is_active

    db.commit()
    db.refresh(agent)
    return ok(serialize_agent(db, agent))


@router.patch("/{agent_id}/status")
def update_agent_status(agent_id: int, payload: AgentStatusUpdate, db: Session = Depends(get_db)):
    agent = db.execute(
        select(Agent).options(joinedload(Agent.evaluation_profile)).where(Agent.id == agent_id)
    ).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")

    if payload.is_active is not None:
        agent.is_active = payload.is_active
    if payload.is_archived is not None:
        agent.is_archived = payload.is_archived
        if payload.is_archived:
            agent.is_active = False

    db.commit()
    db.refresh(agent)
    return ok(serialize_agent(db, agent))


@router.post("/{agent_id}/test-connection")
def test_agent_connection(agent_id: int, db: Session = Depends(get_db)):
    agent = db.execute(select(Agent).where(Agent.id == agent_id)).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")

    adapter, secret_err = get_adapter_for_agent(agent)
    if secret_err and agent.mode == "LIVE":
        return ok(
            ConnectionTestOut(
                ok=False,
                mode=agent.mode,
                provider=agent.provider,
                model_id=agent.model_id,
                message=secret_err,
            )
        )

    res = adapter.test_connection()
    return ok(
        ConnectionTestOut(
            ok=res.ok,
            mode=agent.mode,
            provider=agent.provider,
            model_id=agent.model_id,
            message=res.message,
            latency_ms=res.latency_ms,
        )
    )

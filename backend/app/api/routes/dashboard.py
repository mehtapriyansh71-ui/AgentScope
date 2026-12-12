from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.serializers import ok
from app.database.session import get_db
from app.services.analytics_service import (
    get_agent_performance,
    get_analytics,
    get_dashboard_summary,
)

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary")
def dashboard_summary(
    agent_id: Optional[int] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    db: Session = Depends(get_db),
):
    return ok(get_dashboard_summary(db, agent_id=agent_id, days=days))


@router.get("/dashboard/agent-performance")
def dashboard_agent_performance(
    agent_id: Optional[int] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    db: Session = Depends(get_db),
):
    return ok(get_agent_performance(db, agent_id=agent_id, days=days))


@router.get("/analytics")
def analytics_overview(
    agent_id: Optional[int] = Query(default=None),
    days: Optional[int] = Query(default=None, ge=1, le=365),
    db: Session = Depends(get_db),
):
    return ok(get_analytics(db, agent_id=agent_id, days=days))

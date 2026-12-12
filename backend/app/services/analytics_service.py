from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.entities import Agent, AgentRun
from app.schemas.dashboard import (
    AgentPerformanceOut,
    AnalyticsOut,
    DashboardSummaryOut,
    TimeSeriesPoint,
)


def _apply_run_filters(
    runs: list[AgentRun],
    agent_id: Optional[int] = None,
    days: Optional[int] = None,
) -> list[AgentRun]:
    cutoff = None
    if days is not None and days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    filtered = []
    for r in runs:
        if agent_id is not None and r.agent_id != agent_id:
            continue
        if cutoff is not None:
            created = r.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created < cutoff:
                continue
        filtered.append(r)
    return filtered


def _compute_summary(runs: list[AgentRun], active_agents_count: int) -> DashboardSummaryOut:
    total_runs = len(runs)
    successful = sum(1 for r in runs if r.status == "SUCCESS")
    failed = sum(1 for r in runs if r.status == "FAILED")
    cancelled = sum(1 for r in runs if r.status == "CANCELLED")
    active = sum(1 for r in runs if r.status in ("QUEUED", "RUNNING"))
    terminal = successful + failed + cancelled

    success_rate = round((successful / terminal) * 100.0, 2) if terminal > 0 else None
    failure_rate = round((failed / terminal) * 100.0, 2) if terminal > 0 else None

    durations = [
        r.duration_ms
        for r in runs
        if r.status in ("SUCCESS", "FAILED", "CANCELLED") and r.duration_ms is not None
    ]
    avg_latency = round(sum(durations) / len(durations), 2) if durations else None

    eval_scores = []
    for r in runs:
        if r.evaluations:
            latest = r.evaluations[0]
            if latest.status == "EVALUATED" and latest.overall_score is not None:
                eval_scores.append(latest.overall_score)
    avg_eval_score = round(sum(eval_scores) / len(eval_scores), 2) if eval_scores else None

    in_tokens = [r.input_tokens for r in runs if r.input_tokens is not None]
    out_tokens = [r.output_tokens for r in runs if r.output_tokens is not None]
    reported_in = sum(in_tokens) if in_tokens else None
    reported_out = sum(out_tokens) if out_tokens else None
    reported_total = (
        (reported_in or 0) + (reported_out or 0)
        if (reported_in is not None or reported_out is not None)
        else None
    )

    demo_count = sum(1 for r in runs if r.mode_snapshot == "DEMO")
    live_count = sum(1 for r in runs if r.mode_snapshot == "LIVE")

    return DashboardSummaryOut(
        total_runs=total_runs,
        successful_runs=successful,
        failed_runs=failed,
        active_runs=active,
        cancelled_runs=cancelled,
        terminal_runs=terminal,
        success_rate=success_rate,
        failure_rate=failure_rate,
        avg_latency_ms=avg_latency,
        avg_eval_score=avg_eval_score,
        evaluated_runs_count=len(eval_scores),
        reported_input_tokens=reported_in,
        reported_output_tokens=reported_out,
        reported_total_tokens=reported_total,
        active_agents_count=active_agents_count,
        demo_run_count=demo_count,
        live_run_count=live_count,
    )


def get_dashboard_summary(
    db: Session,
    agent_id: Optional[int] = None,
    days: Optional[int] = None,
) -> DashboardSummaryOut:
    runs = db.execute(
        select(AgentRun).options(joinedload(AgentRun.evaluations))
    ).unique().scalars().all()
    filtered = _apply_run_filters(runs, agent_id=agent_id, days=days)
    active_agents = db.execute(
        select(Agent).where(Agent.is_archived.is_(False), Agent.is_active.is_(True))
    ).scalars().all()
    return _compute_summary(filtered, len(active_agents))


def get_agent_performance(
    db: Session,
    agent_id: Optional[int] = None,
    days: Optional[int] = None,
) -> list[AgentPerformanceOut]:
    agents = db.execute(
        select(Agent).where(Agent.is_archived.is_(False)).order_by(Agent.id)
    ).scalars().all()
    if agent_id is not None:
        agents = [a for a in agents if a.id == agent_id]

    runs = db.execute(
        select(AgentRun).options(joinedload(AgentRun.evaluations))
    ).unique().scalars().all()
    filtered = _apply_run_filters(runs, agent_id=agent_id, days=days)
    by_agent: dict[int, list[AgentRun]] = defaultdict(list)
    for r in filtered:
        by_agent[r.agent_id].append(r)

    items: list[AgentPerformanceOut] = []
    for agent in agents:
        summary = _compute_summary(by_agent[agent.id], 1 if agent.is_active else 0)
        items.append(
            AgentPerformanceOut(
                agent_id=agent.id,
                agent_key=agent.agent_key,
                name=agent.name,
                category=agent.category,
                mode=agent.mode,
                provider=agent.provider,
                model_id=agent.model_id,
                is_active=agent.is_active,
                total_runs=summary.total_runs,
                successful_runs=summary.successful_runs,
                failed_runs=summary.failed_runs,
                success_rate=summary.success_rate,
                avg_latency_ms=summary.avg_latency_ms,
                avg_eval_score=summary.avg_eval_score,
                reported_total_tokens=summary.reported_total_tokens,
            )
        )
    return items


def get_analytics(
    db: Session,
    agent_id: Optional[int] = None,
    days: Optional[int] = 30,
) -> AnalyticsOut:
    runs = db.execute(
        select(AgentRun).options(joinedload(AgentRun.evaluations)).order_by(AgentRun.created_at)
    ).unique().scalars().all()
    filtered = _apply_run_filters(runs, agent_id=agent_id, days=days)

    active_agents = db.execute(
        select(Agent).where(Agent.is_archived.is_(False), Agent.is_active.is_(True))
    ).scalars().all()
    summary = _compute_summary(filtered, len(active_agents))

    buckets: dict[str, list[AgentRun]] = defaultdict(list)
    for r in filtered:
        created = r.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        key = created.strftime("%Y-%m-%d")
        buckets[key].append(r)

    series: list[TimeSeriesPoint] = []
    for bucket_key in sorted(buckets.keys()):
        b_runs = buckets[bucket_key]
        b_summary = _compute_summary(b_runs, len(active_agents))
        series.append(
            TimeSeriesPoint(
                bucket=bucket_key,
                total_runs=b_summary.total_runs,
                successful_runs=b_summary.successful_runs,
                failed_runs=b_summary.failed_runs,
                avg_latency_ms=b_summary.avg_latency_ms,
                avg_eval_score=b_summary.avg_eval_score,
            )
        )

    perf = get_agent_performance(db, agent_id=agent_id, days=days)
    return AnalyticsOut(summary=summary, series=series, agent_performance=perf)

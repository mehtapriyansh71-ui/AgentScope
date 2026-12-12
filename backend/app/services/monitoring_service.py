from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.base import TraceEventPayload
from app.models.entities import TraceStep


class MonitoringService:
    """Persists ordered trace spans for a given agent run."""

    def __init__(self, db: Session, run_db_id: int):
        self.db = db
        self.run_db_id = run_db_id
        current_max = db.execute(
            select(func.max(TraceStep.sequence_number)).where(TraceStep.run_id == run_db_id)
        ).scalar_one_or_none()
        self._seq = int(current_max or 0)

    def record_event(self, payload: TraceEventPayload) -> TraceStep:
        self._seq += 1
        now = datetime.now(timezone.utc)
        step = TraceStep(
            run_id=self.run_db_id,
            sequence_number=self._seq,
            event_type=payload.event_type,
            step_name=payload.step_name[:120],
            step_type=payload.step_type[:48],
            status=payload.status[:24],
            started_at=now,
            completed_at=now if payload.status in ("SUCCESS", "FAILED", "SKIPPED") else None,
            duration_ms=payload.duration_ms,
            input_summary=payload.input_summary,
            output_summary=payload.output_summary,
            tool_name=payload.tool_name,
            error_code=payload.error_code,
            error_message=payload.error_message,
            metadata_json=payload.metadata_json or {},
        )
        self.db.add(step)
        self.db.commit()
        self.db.refresh(step)
        return step

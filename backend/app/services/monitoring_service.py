from datetime import datetime, timezone
import logging
import re
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.base import TraceEventPayload
from app.models.entities import TraceStep

logger = logging.getLogger(__name__)

_SECRET_PATTERNS = [
    re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9\-_]{12,}\b"),
    re.compile(r"\bsk-ant-[A-Za-z0-9\-_]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
]


def sanitize_trace_text(text: Optional[str], max_len: int) -> Optional[str]:
    if text is None:
        return None
    cleaned = str(text)
    for pat in _SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def sanitize_metadata(meta: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not meta:
        return {}
    safe: dict[str, Any] = {}
    for k, v in list(meta.items())[:25]:
        key_lower = str(k).lower()
        if any(s in key_lower for s in ("api_key", "secret", "password", "authorization", "token_value")):
            safe[str(k)] = "[REDACTED]"
        elif isinstance(v, str):
            safe[str(k)] = sanitize_trace_text(v, 300)
        else:
            safe[str(k)] = v
    return safe


class MonitoringService:
    """Persists ordered trace events/spans for a given agent run."""

    def __init__(self, db: Session, run_db_id: int):
        self.db = db
        self.run_db_id = run_db_id
        current_max = db.execute(
            select(func.max(TraceStep.sequence_number)).where(TraceStep.run_id == run_db_id)
        ).scalar_one_or_none()
        self._seq = int(current_max or 0)

    def record_event(self, payload: TraceEventPayload) -> Optional[TraceStep]:
        self._seq += 1
        now = datetime.now(timezone.utc)
        is_terminal = payload.status in ("SUCCESS", "FAILED", "SKIPPED", "NOT_APPLICABLE")
        step = TraceStep(
            run_id=self.run_db_id,
            sequence_number=self._seq,
            span_id=payload.span_id,
            parent_span_id=payload.parent_span_id,
            event_type=payload.event_type[:48],
            step_name=payload.step_name[:120],
            step_type=payload.step_type[:48],
            status=payload.status[:24],
            started_at=now,
            completed_at=now if is_terminal else None,
            duration_ms=payload.duration_ms if is_terminal else None,
            input_summary=sanitize_trace_text(payload.input_summary, 500),
            output_summary=sanitize_trace_text(payload.output_summary, 1000),
            tool_name=payload.tool_name[:100] if payload.tool_name else None,
            error_code=payload.error_code[:80] if payload.error_code else None,
            error_message=sanitize_trace_text(payload.error_message, 500),
            metadata_json=sanitize_metadata(payload.metadata_json),
        )
        try:
            self.db.add(step)
            self.db.commit()
            self.db.refresh(step)
            return step
        except Exception:
            self.db.rollback()
            logger.exception("Failed to persist trace step for run_db_id=%s", self.run_db_id)
            return None

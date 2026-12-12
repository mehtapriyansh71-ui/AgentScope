from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
import uuid


@dataclass
class TraceEventPayload:
    event_type: str
    step_name: str
    step_type: str
    status: str = "SUCCESS"
    span_id: Optional[str] = None
    parent_span_id: Optional[str] = None
    duration_ms: Optional[int] = None
    input_summary: Optional[str] = None
    output_summary: Optional[str] = None
    tool_name: Optional[str] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    metadata_json: dict[str, Any] = field(default_factory=dict)


class EventEmitter:
    """Emits structured operational trace events to a persistence callback."""

    def __init__(self, sink: Callable[[TraceEventPayload], None], root_span_id: Optional[str] = None):
        self._sink = sink
        self.root_span_id = root_span_id

    @staticmethod
    def new_span_id() -> str:
        return f"sp_{uuid.uuid4().hex[:12]}"

    def emit(
        self,
        event_type: str,
        step_name: str,
        step_type: str,
        status: str = "SUCCESS",
        span_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        duration_ms: Optional[int] = None,
        input_summary: Optional[str] = None,
        output_summary: Optional[str] = None,
        tool_name: Optional[str] = None,
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
        metadata_json: Optional[dict[str, Any]] = None,
    ) -> None:
        self._sink(
            TraceEventPayload(
                event_type=event_type,
                step_name=step_name,
                step_type=step_type,
                status=status,
                span_id=span_id or self.new_span_id(),
                parent_span_id=parent_span_id if parent_span_id is not None else self.root_span_id,
                duration_ms=duration_ms,
                input_summary=input_summary,
                output_summary=output_summary,
                tool_name=tool_name,
                error_code=error_code,
                error_message=error_message,
                metadata_json=metadata_json or {},
            )
        )


@dataclass
class AgentExecutionResult:
    status: str  # SUCCESS | FAILED
    output: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    provider_metadata: dict[str, Any] = field(default_factory=dict)
    error_code: Optional[str] = None
    error_message: Optional[str] = None


@dataclass
class ConnectionCheckResult:
    ok: bool
    message: str
    latency_ms: Optional[int] = None


class BaseAgentAdapter(ABC):
    """Common execution contract shared across Demo and Live provider adapters."""

    def __init__(self, agent_config: dict[str, Any], resolved_secret: Optional[str] = None):
        self.agent_config = agent_config
        self._secret = resolved_secret

    def get_metadata(self) -> dict[str, Any]:
        return {
            "agent_key": self.agent_config.get("agent_key"),
            "name": self.agent_config.get("name"),
            "mode": self.agent_config.get("mode"),
            "provider": self.agent_config.get("provider"),
            "model_id": self.agent_config.get("model_id"),
            "category": self.agent_config.get("category"),
        }

    @abstractmethod
    def validate_config(self) -> tuple[bool, Optional[str]]:
        """Validate required configuration and credentials without exposing secrets."""

    @abstractmethod
    def test_connection(self) -> ConnectionCheckResult:
        """Validate live provider connectivity where supported."""

    @abstractmethod
    def execute(
        self,
        task_input: str,
        context: dict[str, Any],
        emitter: EventEmitter,
    ) -> AgentExecutionResult:
        """Execute task and emit ordered trace spans."""

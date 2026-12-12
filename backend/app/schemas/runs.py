from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class AdHocReference(BaseModel):
    reference_answer: Optional[str] = None
    expected_facts: list[str] = Field(default_factory=list)
    required_concepts: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    expected_outcome: str = "Answer returned"
    pass_threshold: float = Field(default=70.0, ge=0.0, le=100.0)


class RunCreate(BaseModel):
    agent_id: int
    task_input: str = Field(..., min_length=1, max_length=10000)
    test_case_id: Optional[int] = None
    ad_hoc_reference: Optional[AdHocReference] = None

    @field_validator("task_input")
    @classmethod
    def validate_task(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Task input cannot be empty.")
        return cleaned


class TraceStepOut(BaseModel):
    id: int
    sequence_number: int
    event_type: str
    step_name: str
    step_type: str
    status: str
    started_at: datetime
    completed_at: Optional[datetime]
    duration_ms: Optional[int]
    input_summary: Optional[str]
    output_summary: Optional[str]
    tool_name: Optional[str]
    error_code: Optional[str]
    error_message: Optional[str]
    metadata_json: dict[str, Any]


class EvaluationSummaryOut(BaseModel):
    id: int
    status: str
    evaluator_type: str
    profile_version_snapshot: str
    correctness_score: Optional[float]
    relevance_score: Optional[float]
    task_completion_score: Optional[float]
    tool_usage_score: Optional[float]
    response_quality_score: Optional[float]
    overall_score: Optional[float]
    passed: Optional[bool]
    applicable_criteria_json: list[dict[str, Any]]
    effective_weight_sum: float
    matched_facts_json: list[str]
    missing_facts_json: list[str]
    explanation: str
    test_case_id: Optional[int]
    created_at: datetime


class RunOut(BaseModel):
    id: int
    run_id: str
    comparison_id: Optional[str]
    agent_id: int
    agent_name: str
    task_input: str
    final_output: Optional[str]
    status: str
    mode_snapshot: str
    provider_snapshot: str
    model_snapshot: Optional[str]
    evaluation_test_case_id: Optional[int]
    evaluation_test_case_name: Optional[str] = None
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    duration_ms: Optional[int]
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    error_code: Optional[str]
    error_message: Optional[str]
    latest_evaluation: Optional[EvaluationSummaryOut] = None
    created_at: datetime

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.evaluations import ExpectedOutcomeChecks, _clean_string_list


class AdHocReference(BaseModel):
    reference_answer: Optional[str] = Field(default=None, max_length=5000)
    expected_facts: list[str] = Field(default_factory=list)
    required_concepts: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    expected_outcome: str = Field(default="Answer returned", max_length=200)
    expected_outcome_checks: Optional[ExpectedOutcomeChecks] = None
    pass_threshold: float = Field(default=70.0, ge=0.0, le=100.0)

    @field_validator("expected_facts")
    @classmethod
    def clean_facts(cls, v: list[str]) -> list[str]:
        return _clean_string_list(v, "expected_facts")

    @field_validator("required_concepts")
    @classmethod
    def clean_concepts(cls, v: list[str]) -> list[str]:
        return _clean_string_list(v, "required_concepts")

    @field_validator("required_tools")
    @classmethod
    def clean_tools(cls, v: list[str]) -> list[str]:
        return _clean_string_list(v, "required_tools", max_items=15)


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

    @model_validator(mode="after")
    def validate_reference_source(self):
        if self.test_case_id is not None and self.ad_hoc_reference is not None:
            raise ValueError(
                "Provide either test_case_id or ad_hoc_reference, not both."
            )
        return self


class TraceStepOut(BaseModel):
    id: int
    sequence_number: int
    span_id: Optional[str] = None
    parent_span_id: Optional[str] = None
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
    contradicted_facts_json: list[str] = Field(default_factory=list)
    is_latest: bool = True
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

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


def _clean_string_list(items: list[str], field_name: str, max_items: int = 30) -> list[str]:
    if len(items) > max_items:
        raise ValueError(f"{field_name} cannot exceed {max_items} items.")
    cleaned: list[str] = []
    for item in items:
        s = str(item).strip()
        if not s:
            raise ValueError(f"{field_name} cannot contain blank entries.")
        if len(s) > 200:
            raise ValueError(f"{field_name} items cannot exceed 200 characters.")
        cleaned.append(s)
    return cleaned


class ExpectedOutcomeChecks(BaseModel):
    required_status: Optional[str] = "SUCCESS"
    required_tools: list[str] = Field(default_factory=list)
    min_fact_match_ratio: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    expected_numeric_result: Optional[dict[str, float]] = None
    disallow_unsupported_fallback: bool = True

    @field_validator("required_tools")
    @classmethod
    def clean_tools(cls, v: list[str]) -> list[str]:
        return _clean_string_list(v, "required_tools", max_items=15)


class EvaluationProfileOut(BaseModel):
    id: int
    name: str
    version: str
    description: str
    criteria_json: list[dict[str, Any]]
    is_default: bool
    created_at: datetime


class TestCaseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="General", max_length=60)
    task_input: str = Field(..., min_length=1, max_length=10000)
    reference_answer: Optional[str] = Field(default=None, max_length=5000)
    expected_facts: list[str] = Field(default_factory=list)
    required_concepts: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    expected_outcome: str = Field(default="Answer returned", max_length=200)
    expected_outcome_checks: Optional[ExpectedOutcomeChecks] = None
    pass_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    is_active: bool = True

    @field_validator("name", "task_input")
    @classmethod
    def non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("expected_facts")
    @classmethod
    def validate_facts(cls, v: list[str]) -> list[str]:
        return _clean_string_list(v, "expected_facts")

    @field_validator("required_concepts")
    @classmethod
    def validate_concepts(cls, v: list[str]) -> list[str]:
        return _clean_string_list(v, "required_concepts")

    @field_validator("required_tools")
    @classmethod
    def validate_tools(cls, v: list[str]) -> list[str]:
        return _clean_string_list(v, "required_tools", max_items=15)


class TestCaseUpdate(TestCaseCreate):
    pass


class TestCaseOut(BaseModel):
    id: int
    version: int = 1
    name: str
    description: str
    category: str
    task_input: str
    reference_answer: Optional[str]
    expected_facts_json: list[str]
    required_concepts_json: list[str]
    required_tools_json: list[str]
    expected_outcome: str
    expected_outcome_checks_json: Optional[dict[str, Any]] = None
    pass_threshold: float
    is_active: bool
    created_at: datetime
    updated_at: datetime


class EvaluateRunRequest(BaseModel):
    test_case_id: Optional[int] = None


class ManualEvaluationRequest(BaseModel):
    correctness_score: float = Field(..., ge=0.0, le=100.0)
    relevance_score: float = Field(..., ge=0.0, le=100.0)
    task_completion_score: float = Field(..., ge=0.0, le=100.0)
    tool_usage_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    response_quality_score: float = Field(..., ge=0.0, le=100.0)
    pass_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    explanation: str = Field(..., min_length=1, max_length=2000)

    @field_validator("explanation")
    @classmethod
    def clean_explanation(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Reviewer explanation cannot be blank.")
        return cleaned


class SuiteRunRequest(BaseModel):
    test_case_id: int
    agent_ids: list[int] = Field(..., min_length=1, max_length=5)

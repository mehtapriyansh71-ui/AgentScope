from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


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
    reference_answer: Optional[str] = None
    expected_facts: list[str] = Field(default_factory=list)
    required_concepts: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    expected_outcome: str = Field(default="Answer returned", max_length=200)
    pass_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    is_active: bool = True

    @field_validator("name", "task_input")
    @classmethod
    def non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class TestCaseUpdate(TestCaseCreate):
    pass


class TestCaseOut(BaseModel):
    id: int
    name: str
    description: str
    category: str
    task_input: str
    reference_answer: Optional[str]
    expected_facts_json: list[str]
    required_concepts_json: list[str]
    required_tools_json: list[str]
    expected_outcome: str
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
    explanation: str = Field(default="Manual human rubric review.", max_length=2000)


class SuiteRunRequest(BaseModel):
    test_case_id: int
    agent_ids: list[int] = Field(..., min_length=1)

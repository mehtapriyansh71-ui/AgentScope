from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.runs import AdHocReference, RunOut


class ComparisonCreate(BaseModel):
    agent_ids: list[int] = Field(..., min_length=2, max_length=5)
    task_input: str = Field(..., min_length=1, max_length=10000)
    test_case_id: Optional[int] = None
    ad_hoc_reference: Optional[AdHocReference] = None

    @field_validator("task_input")
    @classmethod
    def validate_task_input(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Task input cannot be empty.")
        return cleaned

    @field_validator("agent_ids")
    @classmethod
    def validate_distinct_agents(cls, v: list[int]) -> list[int]:
        if len(v) != len(set(v)):
            raise ValueError("Duplicate agent IDs are not allowed in a comparison.")
        return v

    @model_validator(mode="after")
    def validate_reference_source(self):
        if self.test_case_id is not None and self.ad_hoc_reference is not None:
            raise ValueError(
                "Provide either test_case_id or ad_hoc_reference, not both."
            )
        return self


class ComparisonOut(BaseModel):
    comparison_id: str
    task_input: str
    test_case_id: Optional[int]
    test_case_name: Optional[str] = None
    evaluation_profile_name: Optional[str] = None
    created_at: datetime
    runs: list[RunOut]

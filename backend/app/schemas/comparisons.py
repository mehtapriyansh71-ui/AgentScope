from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.runs import AdHocReference, RunOut


class ComparisonCreate(BaseModel):
    agent_ids: list[int] = Field(..., min_length=2)
    task_input: str = Field(..., min_length=1, max_length=10000)
    test_case_id: Optional[int] = None
    ad_hoc_reference: Optional[AdHocReference] = None


class ComparisonOut(BaseModel):
    comparison_id: str
    task_input: str
    test_case_id: Optional[int]
    test_case_name: Optional[str] = None
    created_at: datetime
    runs: list[RunOut]

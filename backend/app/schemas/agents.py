from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.config import ALLOWED_CREDENTIAL_ENV_VARS
from app.utils.url_safety import validate_custom_endpoint_url


VALID_CATEGORIES = {
    "General",
    "Customer Support",
    "Research",
    "Data Analysis",
    "Coding",
    "Custom",
}
VALID_PROVIDERS = {"demo", "openai", "anthropic", "google", "custom"}
VALID_MODES = {"DEMO", "LIVE"}
VALID_EVAL_MODES = {"Reference-based", "Needs review"}


class AgentBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(..., min_length=1, max_length=1000)
    category: str = Field(default="General")
    mode: Literal["DEMO", "LIVE"] = "DEMO"
    provider: Literal["demo", "openai", "anthropic", "google", "custom"] = "demo"
    model_id: Optional[str] = Field(default=None, max_length=160)
    base_url: Optional[str] = Field(default=None, max_length=500)
    credential_ref: Optional[str] = Field(default=None, max_length=120)
    system_instructions: str = Field(default="")
    request_timeout_sec: int = Field(default=30, ge=5, le=300)
    evaluation_profile_id: Optional[int] = None
    evaluation_mode: Literal["Reference-based", "Needs review"] = "Reference-based"
    applicable_suites: list[int] = Field(default_factory=list)
    is_active: bool = True

    @field_validator("name", "description")
    @classmethod
    def strip_required_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        cleaned = v.strip()
        if cleaned not in VALID_CATEGORIES:
            raise ValueError(f"Category must be one of: {', '.join(sorted(VALID_CATEGORIES))}")
        return cleaned

    @field_validator("credential_ref")
    @classmethod
    def validate_credential_ref(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if cleaned not in ALLOWED_CREDENTIAL_ENV_VARS:
            raise ValueError(
                f"Credential environment variable must be one of: {', '.join(ALLOWED_CREDENTIAL_ENV_VARS)}"
            )
        return cleaned

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        return validate_custom_endpoint_url(cleaned)


class AgentCreate(AgentBase):
    api_key: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_mode_and_provider(self):
        if self.mode == "DEMO":
            if self.provider != "demo":
                self.provider = "demo"
            self.model_id = None
        else:
            if self.provider == "demo":
                raise ValueError("Live mode requires a live provider (openai, anthropic, google, or custom).")
            if not (self.model_id and self.model_id.strip()):
                raise ValueError("Live mode requires an exact Model ID.")
            self.model_id = self.model_id.strip()
            if self.provider == "custom" and not self.base_url:
                raise ValueError("Custom OpenAI-compatible provider requires a Base URL.")
            if not (self.system_instructions and self.system_instructions.strip()):
                raise ValueError("Live mode requires system instructions.")
            has_cred_ref = bool(self.credential_ref and self.credential_ref.strip())
            has_api_key = bool(self.api_key and self.api_key.strip())
            if not (has_cred_ref or has_api_key):
                raise ValueError("Live mode requires either a credential environment variable or an API key.")
        return self


class AgentUpdate(AgentBase):
    api_key: Optional[str] = Field(default=None, max_length=500)
    clear_stored_key: bool = False

    @model_validator(mode="after")
    def validate_update_mode(self):
        if self.mode == "DEMO":
            self.provider = "demo"
            self.model_id = None
        else:
            if self.provider == "demo":
                raise ValueError("Live mode requires a live provider (openai, anthropic, google, or custom).")
            if not (self.model_id and self.model_id.strip()):
                raise ValueError("Live mode requires an exact Model ID.")
            self.model_id = self.model_id.strip()
            if self.provider == "custom" and not self.base_url:
                raise ValueError("Custom OpenAI-compatible provider requires a Base URL.")
            if not (self.system_instructions and self.system_instructions.strip()):
                raise ValueError("Live mode requires system instructions.")
        return self


class AgentStatusUpdate(BaseModel):
    is_active: Optional[bool] = None
    is_archived: Optional[bool] = None


class AgentOut(BaseModel):
    id: int
    agent_key: str
    name: str
    description: str
    category: str
    provider: str
    model_id: Optional[str]
    mode: str
    system_instructions: str
    base_url: Optional[str]
    credential_ref: Optional[str]
    has_stored_key: bool
    credential_configured: bool
    request_timeout_sec: int
    evaluation_profile_id: int
    evaluation_profile_name: str
    evaluation_mode: str
    applicable_suites: list[int]
    is_builtin: bool
    is_active: bool
    is_archived: bool
    run_count: int = 0
    success_rate: Optional[float] = None
    avg_latency_ms: Optional[float] = None
    avg_eval_score: Optional[float] = None
    created_at: datetime
    updated_at: datetime


class ConnectionTestOut(BaseModel):
    ok: bool
    mode: str
    provider: str
    model_id: Optional[str]
    message: str
    latency_ms: Optional[int] = None

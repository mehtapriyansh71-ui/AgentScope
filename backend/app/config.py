from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_CREDENTIAL_ENV_VARS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_API_KEY",
    "CUSTOM_LLM_API_KEY",
)


class Settings(BaseSettings):
    app_name: str = "AgentScope API"
    app_env: str = "development"
    database_url: str = "sqlite:///./agentscope.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    allow_local_custom_endpoints: bool = False
    agentscope_encryption_key: str = ""

    # Optional provider credentials (never exposed via API)
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    google_api_key: str = ""
    custom_llm_api_key: str = ""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip() and o.strip() != "*"]

    def get_env_credential_status(self) -> dict[str, bool]:
        return {
            "OPENAI_API_KEY": bool(self.openai_api_key.strip()),
            "ANTHROPIC_API_KEY": bool(self.anthropic_api_key.strip()),
            "GOOGLE_API_KEY": bool(self.google_api_key.strip()),
            "CUSTOM_LLM_API_KEY": bool(self.custom_llm_api_key.strip()),
        }

    def resolve_env_secret(self, env_var_name: str) -> str | None:
        if env_var_name not in ALLOWED_CREDENTIAL_ENV_VARS:
            return None
        mapping = {
            "OPENAI_API_KEY": self.openai_api_key,
            "ANTHROPIC_API_KEY": self.anthropic_api_key,
            "GOOGLE_API_KEY": self.google_api_key,
            "CUSTOM_LLM_API_KEY": self.custom_llm_api_key,
        }
        val = mapping.get(env_var_name, "")
        return val.strip() or None


@lru_cache
def get_settings() -> Settings:
    return Settings()


BASE_DIR = Path(__file__).resolve().parent.parent

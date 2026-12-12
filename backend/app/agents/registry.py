from typing import Optional

from app.agents.anthropic_adapter import AnthropicAdapter
from app.agents.base import BaseAgentAdapter
from app.agents.demo import DemoAgentAdapter
from app.agents.gemini_adapter import GeminiAdapter
from app.agents.openai_adapter import OpenAICompatibleAdapter
from app.config import get_settings
from app.models.entities import Agent
from app.utils.crypto import CredentialEncryptionError, decrypt_secret


def resolve_agent_secret(agent: Agent) -> tuple[Optional[str], Optional[str]]:
    """
    Resolve secret from env ref or encrypted storage without returning it in APIs.
    Returns (secret_or_none, error_message_or_none).
    """
    if agent.mode == "DEMO":
        return None, None

    settings = get_settings()
    if agent.credential_ref:
        env_secret = settings.resolve_env_secret(agent.credential_ref)
        if env_secret:
            return env_secret, None
        return None, f"Environment credential '{agent.credential_ref}' is not set or empty on the backend."

    if agent.encrypted_api_key:
        try:
            return decrypt_secret(agent.encrypted_api_key), None
        except CredentialEncryptionError as exc:
            return None, str(exc)

    return None, "No credential source configured for Live agent."


def get_adapter_for_agent(agent: Agent) -> tuple[BaseAgentAdapter, Optional[str]]:
    config = {
        "id": agent.id,
        "agent_key": agent.agent_key,
        "name": agent.name,
        "category": agent.category,
        "mode": agent.mode,
        "provider": agent.provider,
        "model_id": agent.model_id,
        "base_url": agent.base_url,
        "system_instructions": agent.system_instructions,
        "request_timeout_sec": agent.request_timeout_sec,
    }
    if agent.mode == "DEMO" or agent.provider == "demo":
        return DemoAgentAdapter(config), None

    secret, secret_err = resolve_agent_secret(agent)
    if agent.provider in ("openai", "custom"):
        return OpenAICompatibleAdapter(config, resolved_secret=secret), secret_err
    if agent.provider == "anthropic":
        return AnthropicAdapter(config, resolved_secret=secret), secret_err
    if agent.provider == "google":
        return GeminiAdapter(config, resolved_secret=secret), secret_err

    raise ValueError(f"Unsupported provider '{agent.provider}'.")

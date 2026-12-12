from typing import Any, Optional

from app.agents.anthropic_adapter import AnthropicAdapter
from app.agents.base import BaseAgentAdapter
from app.agents.demo import DemoAgentAdapter
from app.agents.gemini_adapter import GeminiAdapter
from app.agents.openai_adapter import OpenAICompatibleAdapter
from app.config import get_settings
from app.models.entities import Agent
from app.utils.crypto import CredentialEncryptionError, decrypt_secret


def resolve_secret_from_sources(
    mode: str,
    credential_ref: Optional[str],
    encrypted_api_key: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    """
    Resolve secret from env ref or encrypted storage without returning it in APIs.
    Returns (secret_or_none, error_message_or_none).
    """
    if mode == "DEMO":
        return None, None

    settings = get_settings()
    if credential_ref:
        env_secret = settings.resolve_env_secret(credential_ref)
        if env_secret:
            return env_secret, None
        return None, f"Environment credential '{credential_ref}' is not set or empty on the backend."

    if encrypted_api_key:
        try:
            return decrypt_secret(encrypted_api_key), None
        except CredentialEncryptionError as exc:
            return None, str(exc)

    return None, "No credential source configured for Live agent."


def resolve_agent_secret(agent: Agent) -> tuple[Optional[str], Optional[str]]:
    return resolve_secret_from_sources(agent.mode, agent.credential_ref, agent.encrypted_api_key)


def get_adapter_for_config(
    config: dict[str, Any],
    encrypted_api_key: Optional[str] = None,
) -> tuple[BaseAgentAdapter, Optional[str]]:
    mode = config.get("mode", "DEMO")
    provider = config.get("provider", "demo")

    if mode == "DEMO" or provider == "demo":
        return DemoAgentAdapter(config), None

    secret, secret_err = resolve_secret_from_sources(
        mode=mode,
        credential_ref=config.get("credential_ref"),
        encrypted_api_key=encrypted_api_key,
    )
    if provider in ("openai", "custom"):
        return OpenAICompatibleAdapter(config, resolved_secret=secret), secret_err
    if provider == "anthropic":
        return AnthropicAdapter(config, resolved_secret=secret), secret_err
    if provider == "google":
        return GeminiAdapter(config, resolved_secret=secret), secret_err

    raise ValueError(f"Unsupported provider '{provider}'.")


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
        "credential_ref": agent.credential_ref,
        "system_instructions": agent.system_instructions,
        "request_timeout_sec": agent.request_timeout_sec,
    }
    return get_adapter_for_config(config, encrypted_api_key=agent.encrypted_api_key)

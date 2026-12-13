import json
import time
from typing import Any, Optional

import httpx

from app.agents.base import (
    AgentExecutionResult,
    BaseAgentAdapter,
    ConnectionCheckResult,
    EventEmitter,
)
from app.utils.http_stream import (
    MAX_RESPONSE_BYTES,
    ResponseTooLargeError,
    stream_request_bounded,
)
from app.utils.url_safety import sanitize_url_for_display, validate_custom_endpoint_url


def _safe_http_error(exc: Exception) -> str:
    msg = str(exc)
    return msg[:240] if msg else exc.__class__.__name__


class OpenAICompatibleAdapter(BaseAgentAdapter):
    """Adapter for OpenAI and Custom OpenAI-compatible chat/completions endpoints."""

    DEFAULT_BASE_URL = "https://api.openai.com/v1"

    def _base_url(self) -> str:
        url = (self.agent_config.get("base_url") or "").strip()
        return url.rstrip("/") if url else self.DEFAULT_BASE_URL

    def validate_config(self) -> tuple[bool, Optional[str]]:
        if not self.agent_config.get("model_id"):
            return False, "Model ID is required for Live mode."
        if self.agent_config.get("provider") == "custom":
            raw_url = self.agent_config.get("base_url")
            if not raw_url:
                return False, "Base URL is required for Custom OpenAI-compatible provider."
            try:
                validate_custom_endpoint_url(raw_url)
            except ValueError as exc:
                return False, str(exc)
        if not self._secret:
            return False, "API credential is missing or empty in the configured source."
        return True, None

    def test_connection(self) -> ConnectionCheckResult:
        ok, err = self.validate_config()
        if not ok:
            return ConnectionCheckResult(ok=False, message=err or "Invalid configuration.")

        t0 = time.perf_counter()
        url = f"{self._base_url()}/models"
        headers = {"Authorization": f"Bearer {self._secret}"}
        timeout = min(int(self.agent_config.get("request_timeout_sec") or 15), 15)
        try:
            with httpx.Client(timeout=timeout) as client:
                status_code, _body = stream_request_bounded(
                    client,
                    "GET",
                    url,
                    headers=headers,
                )
            latency = int((time.perf_counter() - t0) * 1000)
            if status_code in (401, 403):
                return ConnectionCheckResult(
                    ok=False,
                    message=f"Authentication rejected by provider (HTTP {status_code}). Check API key.",
                    latency_ms=latency,
                )
            if status_code >= 400:
                return ConnectionCheckResult(
                    ok=False,
                    message=f"Provider returned HTTP {status_code} from /models.",
                    latency_ms=latency,
                )
            return ConnectionCheckResult(
                ok=True,
                message=f"Connected successfully to {self._base_url()} (HTTP {status_code}).",
                latency_ms=latency,
            )
        except ResponseTooLargeError as exc:
            return ConnectionCheckResult(ok=False, message=str(exc))
        except httpx.TimeoutException:
            return ConnectionCheckResult(ok=False, message="Connection timed out while contacting provider.")
        except Exception as exc:
            return ConnectionCheckResult(ok=False, message=f"Connection check failed: {_safe_http_error(exc)}")

    def execute(
        self,
        task_input: str,
        context: dict[str, Any],
        emitter: EventEmitter,
    ) -> AgentExecutionResult:
        t_init = time.perf_counter()
        ok, err = self.validate_config()
        provider = self.agent_config.get("provider", "openai")
        model_id = self.agent_config.get("model_id")
        timeout = int(self.agent_config.get("request_timeout_sec") or 30)
        init_ms = max(0, int((time.perf_counter() - t_init) * 1000))

        emitter.emit(
            event_type="AGENT_START",
            step_name="Initialize Live Provider Adapter",
            step_type="lifecycle",
            status="SUCCESS" if ok else "FAILED",
            duration_ms=init_ms,
            input_summary=f"Provider={provider}, Model={model_id}",
            metadata_json={"mode": "LIVE", "provider": provider, "model_id": model_id},
        )

        if not ok:
            emitter.emit(
                event_type="ERROR",
                step_name="Credential Validation Failed",
                step_type="error",
                status="FAILED",
                error_code="MISSING_CREDENTIALS",
                error_message=err,
            )
            return AgentExecutionResult(
                status="FAILED",
                error_code="MISSING_CREDENTIALS",
                error_message=err,
            )

        url = f"{self._base_url()}/chat/completions"
        safe_url = sanitize_url_for_display(url)
        messages = []
        sys_inst = (self.agent_config.get("system_instructions") or "").strip()
        if sys_inst:
            messages.append({"role": "system", "content": sys_inst})
        messages.append({"role": "user", "content": task_input})

        payload = {
            "model": model_id,
            "messages": messages,
        }
        headers = {
            "Authorization": f"Bearer {self._secret}",
            "Content-Type": "application/json",
        }

        emitter.emit(
            event_type="MODEL_REQUEST",
            step_name=f"POST {safe_url}",
            step_type="model",
            status="SUCCESS",
            input_summary=f"model={model_id}, prompt_chars={len(task_input)}",
            metadata_json={"provider": provider, "model_id": model_id},
        )

        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout) as client:
                status_code, raw_body = stream_request_bounded(
                    client,
                    "POST",
                    url,
                    json_payload=payload,
                    headers=headers,
                    max_bytes=MAX_RESPONSE_BYTES,
                )
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

            if status_code == 429:
                msg = "Provider rate limit exceeded (HTTP 429). Retry shortly."
                emitter.emit(
                    event_type="ERROR",
                    step_name="Provider Rate Limit",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code="PROVIDER_RATE_LIMIT",
                    error_message=msg,
                )
                return AgentExecutionResult(status="FAILED", error_code="PROVIDER_RATE_LIMIT", error_message=msg)

            if status_code >= 400:
                safe_msg = f"Provider HTTP {status_code}"
                try:
                    err_json = json.loads(raw_body.decode("utf-8", errors="replace"))
                    if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                        safe_msg = f"Provider HTTP {status_code}: {str(err_json['error'].get('message', ''))[:240]}"
                except Exception:
                    pass
                emitter.emit(
                    event_type="ERROR",
                    step_name="Provider Request Failed",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code=f"HTTP_{status_code}",
                    error_message=safe_msg,
                )
                return AgentExecutionResult(status="FAILED", error_code=f"HTTP_{status_code}", error_message=safe_msg)

            data = json.loads(raw_body.decode("utf-8"))
            choices = data.get("choices") or []
            content = None
            if choices and isinstance(choices[0], dict):
                msg_obj = choices[0].get("message") or {}
                content = msg_obj.get("content")

            if not content or not str(content).strip():
                err_msg = "Provider returned HTTP 200 without usable message content."
                emitter.emit(
                    event_type="ERROR",
                    step_name="Empty Model Response",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code="EMPTY_MODEL_RESPONSE",
                    error_message=err_msg,
                )
                return AgentExecutionResult(status="FAILED", error_code="EMPTY_MODEL_RESPONSE", error_message=err_msg)

            usage = data.get("usage") or {}
            in_tok = usage.get("prompt_tokens")
            out_tok = usage.get("completion_tokens")
            returned_model = data.get("model") or model_id

            emitter.emit(
                event_type="MODEL_RESPONSE",
                step_name="Model Response Received",
                step_type="model",
                status="SUCCESS",
                duration_ms=latency_ms,
                output_summary=str(content)[:180],
                metadata_json={
                    "provider": provider,
                    "model_id": returned_model,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                },
            )
            return AgentExecutionResult(
                status="SUCCESS",
                output=str(content),
                input_tokens=int(in_tok) if isinstance(in_tok, int) else None,
                output_tokens=int(out_tok) if isinstance(out_tok, int) else None,
                provider_metadata={"provider": provider, "model_id": returned_model},
            )
        except ResponseTooLargeError as exc:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            msg = str(exc)
            emitter.emit(
                event_type="ERROR",
                step_name="Response Size Limit Exceeded",
                step_type="error",
                status="FAILED",
                duration_ms=latency_ms,
                error_code="RESPONSE_TOO_LARGE",
                error_message=msg,
            )
            return AgentExecutionResult(status="FAILED", error_code="RESPONSE_TOO_LARGE", error_message=msg)
        except httpx.TimeoutException:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            msg = f"Provider request timed out after {timeout}s."
            emitter.emit(
                event_type="ERROR",
                step_name="Provider Timeout",
                step_type="error",
                status="FAILED",
                duration_ms=latency_ms,
                error_code="PROVIDER_TIMEOUT",
                error_message=msg,
            )
            return AgentExecutionResult(status="FAILED", error_code="PROVIDER_TIMEOUT", error_message=msg)
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            msg = f"Provider execution error: {_safe_http_error(exc)}"
            emitter.emit(
                event_type="ERROR",
                step_name="Provider Exception",
                step_type="error",
                status="FAILED",
                duration_ms=latency_ms,
                error_code="PROVIDER_ERROR",
                error_message=msg,
            )
            return AgentExecutionResult(status="FAILED", error_code="PROVIDER_ERROR", error_message=msg)

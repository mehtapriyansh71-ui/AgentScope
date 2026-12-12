import time
from typing import Any, Optional

import httpx

from app.agents.base import (
    AgentExecutionResult,
    BaseAgentAdapter,
    ConnectionCheckResult,
    EventEmitter,
)

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class AnthropicAdapter(BaseAgentAdapter):
    """Adapter for Anthropic Messages API."""

    BASE_URL = "https://api.anthropic.com/v1"

    def validate_config(self) -> tuple[bool, Optional[str]]:
        if not self.agent_config.get("model_id"):
            return False, "Model ID is required for Anthropic Live mode."
        if not self._secret:
            return False, "Anthropic API credential is missing or empty."
        return True, None

    def test_connection(self) -> ConnectionCheckResult:
        ok, err = self.validate_config()
        if not ok:
            return ConnectionCheckResult(ok=False, message=err or "Invalid configuration.")

        t0 = time.perf_counter()
        headers = {
            "x-api-key": self._secret,
            "anthropic-version": "2023-06-01",
        }
        timeout = min(int(self.agent_config.get("request_timeout_sec") or 15), 15)
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(f"{self.BASE_URL}/models", headers=headers)
            latency = int((time.perf_counter() - t0) * 1000)
            if resp.status_code in (401, 403):
                return ConnectionCheckResult(
                    ok=False,
                    message=f"Anthropic rejected credentials (HTTP {resp.status_code}).",
                    latency_ms=latency,
                )
            if resp.status_code >= 400:
                return ConnectionCheckResult(
                    ok=False,
                    message=f"Anthropic returned HTTP {resp.status_code} during check.",
                    latency_ms=latency,
                )
            return ConnectionCheckResult(
                ok=True,
                message=f"Connected to Anthropic API (HTTP {resp.status_code}).",
                latency_ms=latency,
            )
        except httpx.TimeoutException:
            return ConnectionCheckResult(ok=False, message="Timed out contacting Anthropic API.")
        except Exception as exc:
            return ConnectionCheckResult(ok=False, message=f"Anthropic check error: {str(exc)[:240]}")

    def execute(
        self,
        task_input: str,
        context: dict[str, Any],
        emitter: EventEmitter,
    ) -> AgentExecutionResult:
        ok, err = self.validate_config()
        model_id = self.agent_config.get("model_id")
        timeout = int(self.agent_config.get("request_timeout_sec") or 30)

        emitter.emit(
            event_type="AGENT_START",
            step_name="Initialize Anthropic Adapter",
            step_type="lifecycle",
            status="SUCCESS" if ok else "FAILED",
            duration_ms=2,
            input_summary=f"Provider=anthropic, Model={model_id}",
            metadata_json={"mode": "LIVE", "provider": "anthropic", "model_id": model_id},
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
            return AgentExecutionResult(status="FAILED", error_code="MISSING_CREDENTIALS", error_message=err)

        headers = {
            "x-api-key": self._secret,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": model_id,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": task_input}],
        }
        sys_inst = (self.agent_config.get("system_instructions") or "").strip()
        if sys_inst:
            payload["system"] = sys_inst

        emitter.emit(
            event_type="MODEL_REQUEST",
            step_name="POST Anthropic /messages",
            step_type="model",
            status="SUCCESS",
            input_summary=f"model={model_id}, prompt_chars={len(task_input)}",
        )

        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(f"{self.BASE_URL}/messages", json=payload, headers=headers)
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

            if len(resp.content) > MAX_RESPONSE_BYTES:
                msg = "Anthropic response exceeded the 2 MB safety limit."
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

            if resp.status_code == 429:
                msg = "Anthropic rate limit exceeded (HTTP 429)."
                emitter.emit(
                    event_type="ERROR",
                    step_name="Anthropic Rate Limit",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code="PROVIDER_RATE_LIMIT",
                    error_message=msg,
                )
                return AgentExecutionResult(status="FAILED", error_code="PROVIDER_RATE_LIMIT", error_message=msg)

            if resp.status_code >= 400:
                safe_msg = f"Anthropic HTTP {resp.status_code}"
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                        safe_msg = f"Anthropic HTTP {resp.status_code}: {str(err_json['error'].get('message', ''))[:240]}"
                except Exception:
                    pass
                emitter.emit(
                    event_type="ERROR",
                    step_name="Anthropic Request Failed",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=safe_msg,
                )
                return AgentExecutionResult(status="FAILED", error_code=f"HTTP_{resp.status_code}", error_message=safe_msg)

            data = resp.json()
            blocks = data.get("content") or []
            texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
            content = "\n".join(t for t in texts if t).strip()
            if not content:
                msg = "Anthropic returned HTTP 200 without text content."
                emitter.emit(
                    event_type="ERROR",
                    step_name="Empty Anthropic Response",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code="EMPTY_MODEL_RESPONSE",
                    error_message=msg,
                )
                return AgentExecutionResult(status="FAILED", error_code="EMPTY_MODEL_RESPONSE", error_message=msg)

            usage = data.get("usage") or {}
            in_tok = usage.get("input_tokens")
            out_tok = usage.get("output_tokens")
            returned_model = data.get("model") or model_id

            emitter.emit(
                event_type="MODEL_RESPONSE",
                step_name="Anthropic Response Received",
                step_type="model",
                status="SUCCESS",
                duration_ms=latency_ms,
                output_summary=content[:180],
                metadata_json={"provider": "anthropic", "model_id": returned_model},
            )
            return AgentExecutionResult(
                status="SUCCESS",
                output=content,
                input_tokens=int(in_tok) if isinstance(in_tok, int) else None,
                output_tokens=int(out_tok) if isinstance(out_tok, int) else None,
                provider_metadata={"provider": "anthropic", "model_id": returned_model},
            )
        except httpx.TimeoutException:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            msg = f"Anthropic request timed out after {timeout}s."
            emitter.emit(
                event_type="ERROR",
                step_name="Anthropic Timeout",
                step_type="error",
                status="FAILED",
                duration_ms=latency_ms,
                error_code="PROVIDER_TIMEOUT",
                error_message=msg,
            )
            return AgentExecutionResult(status="FAILED", error_code="PROVIDER_TIMEOUT", error_message=msg)
        except Exception as exc:
            latency_ms = int((time.perf_counter() - t0) * 1000)
            msg = f"Anthropic execution error: {str(exc)[:240]}"
            emitter.emit(
                event_type="ERROR",
                step_name="Anthropic Exception",
                step_type="error",
                status="FAILED",
                duration_ms=latency_ms,
                error_code="PROVIDER_ERROR",
                error_message=msg,
            )
            return AgentExecutionResult(status="FAILED", error_code="PROVIDER_ERROR", error_message=msg)

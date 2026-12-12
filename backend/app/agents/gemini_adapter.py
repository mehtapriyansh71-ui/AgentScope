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


class GeminiAdapter(BaseAgentAdapter):
    """Adapter for Google Gemini Generative Language REST API."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def validate_config(self) -> tuple[bool, Optional[str]]:
        if not self.agent_config.get("model_id"):
            return False, "Model ID is required for Google Gemini Live mode."
        if not self._secret:
            return False, "Google API credential is missing or empty."
        return True, None

    def test_connection(self) -> ConnectionCheckResult:
        ok, err = self.validate_config()
        if not ok:
            return ConnectionCheckResult(ok=False, message=err or "Invalid configuration.")

        t0 = time.perf_counter()
        model_id = self.agent_config.get("model_id")
        timeout = min(int(self.agent_config.get("request_timeout_sec") or 15), 15)
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.get(
                    f"{self.BASE_URL}/models/{model_id}",
                    headers={"x-goog-api-key": self._secret},
                )
            latency = int((time.perf_counter() - t0) * 1000)
            if resp.status_code in (400, 401, 403):
                return ConnectionCheckResult(
                    ok=False,
                    message=f"Google Gemini rejected key or model (HTTP {resp.status_code}).",
                    latency_ms=latency,
                )
            if resp.status_code >= 400:
                return ConnectionCheckResult(
                    ok=False,
                    message=f"Google Gemini returned HTTP {resp.status_code}.",
                    latency_ms=latency,
                )
            return ConnectionCheckResult(
                ok=True,
                message=f"Connected to Google Gemini model '{model_id}' (HTTP {resp.status_code}).",
                latency_ms=latency,
            )
        except httpx.TimeoutException:
            return ConnectionCheckResult(ok=False, message="Timed out contacting Google Gemini API.")
        except Exception as exc:
            return ConnectionCheckResult(ok=False, message=f"Gemini check error: {str(exc)[:240]}")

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
            step_name="Initialize Gemini Adapter",
            step_type="lifecycle",
            status="SUCCESS" if ok else "FAILED",
            duration_ms=2,
            input_summary=f"Provider=google, Model={model_id}",
            metadata_json={"mode": "LIVE", "provider": "google", "model_id": model_id},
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

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": task_input}]}],
        }
        sys_inst = (self.agent_config.get("system_instructions") or "").strip()
        if sys_inst:
            payload["systemInstruction"] = {"parts": [{"text": sys_inst}]}

        emitter.emit(
            event_type="MODEL_REQUEST",
            step_name=f"POST Gemini {model_id}:generateContent",
            step_type="model",
            status="SUCCESS",
            input_summary=f"model={model_id}, prompt_chars={len(task_input)}",
        )

        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    f"{self.BASE_URL}/models/{model_id}:generateContent",
                    json=payload,
                    headers={"x-goog-api-key": self._secret, "Content-Type": "application/json"},
                )
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

            if len(resp.content) > MAX_RESPONSE_BYTES:
                msg = "Gemini response exceeded the 2 MB safety limit."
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
                msg = "Google Gemini rate limit exceeded (HTTP 429)."
                emitter.emit(
                    event_type="ERROR",
                    step_name="Gemini Rate Limit",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code="PROVIDER_RATE_LIMIT",
                    error_message=msg,
                )
                return AgentExecutionResult(status="FAILED", error_code="PROVIDER_RATE_LIMIT", error_message=msg)

            if resp.status_code >= 400:
                safe_msg = f"Gemini HTTP {resp.status_code}"
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                        safe_msg = f"Gemini HTTP {resp.status_code}: {str(err_json['error'].get('message', ''))[:240]}"
                except Exception:
                    pass
                emitter.emit(
                    event_type="ERROR",
                    step_name="Gemini Request Failed",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code=f"HTTP_{resp.status_code}",
                    error_message=safe_msg,
                )
                return AgentExecutionResult(status="FAILED", error_code=f"HTTP_{resp.status_code}", error_message=safe_msg)

            data = resp.json()
            candidates = data.get("candidates") or []
            parts = []
            if candidates and isinstance(candidates[0], dict):
                content_obj = candidates[0].get("content") or {}
                parts = content_obj.get("parts") or []
            content = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()

            if not content:
                msg = "Gemini returned HTTP 200 without text output."
                emitter.emit(
                    event_type="ERROR",
                    step_name="Empty Gemini Response",
                    step_type="error",
                    status="FAILED",
                    duration_ms=latency_ms,
                    error_code="EMPTY_MODEL_RESPONSE",
                    error_message=msg,
                )
                return AgentExecutionResult(status="FAILED", error_code="EMPTY_MODEL_RESPONSE", error_message=msg)

            usage = data.get("usageMetadata") or {}
            in_tok = usage.get("promptTokenCount")
            out_tok = usage.get("candidatesTokenCount")

            emitter.emit(
                event_type="MODEL_RESPONSE",
                step_name="Gemini Response Received",
                step_type="model",
                status="SUCCESS",
                duration_ms=latency_ms,
                output_summary=content[:180],
                metadata_json={"provider": "google", "model_id": model_id},
            )
            return AgentExecutionResult(
                status="SUCCESS",
                output=content,
                input_tokens=int(in_tok) if isinstance(in_tok, int) else None,
                output_tokens=int(out_tok) if isinstance(out_tok, int) else None,
                provider_metadata={"provider": "google", "model_id": model_id},
            )
        except httpx.TimeoutException:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

            if len(resp.content) > MAX_RESPONSE_BYTES:
                msg = "Gemini response exceeded the 2 MB safety limit."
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
            msg = f"Gemini request timed out after {timeout}s."
            emitter.emit(
                event_type="ERROR",
                step_name="Gemini Timeout",
                step_type="error",
                status="FAILED",
                duration_ms=latency_ms,
                error_code="PROVIDER_TIMEOUT",
                error_message=msg,
            )
            return AgentExecutionResult(status="FAILED", error_code="PROVIDER_TIMEOUT", error_message=msg)
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))

            if len(resp.content) > MAX_RESPONSE_BYTES:
                msg = "Gemini response exceeded the 2 MB safety limit."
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
            msg = f"Gemini execution error: {str(exc)[:240]}"
            emitter.emit(
                event_type="ERROR",
                step_name="Gemini Exception",
                step_type="error",
                status="FAILED",
                duration_ms=latency_ms,
                error_code="PROVIDER_ERROR",
                error_message=msg,
            )
            return AgentExecutionResult(status="FAILED", error_code="PROVIDER_ERROR", error_message=msg)

import httpx
import pytest

from app.agents.anthropic_adapter import AnthropicAdapter
from app.agents.base import EventEmitter
from app.agents.gemini_adapter import GeminiAdapter
from app.agents.openai_adapter import OpenAICompatibleAdapter
from app.utils.http_stream import ResponseTooLargeError, stream_request_bounded


def test_gemini_timeout_and_transport_error_do_not_reference_unbound_resp(monkeypatch):
    adapter = GeminiAdapter(
        {
            "agent_key": "gemini-live",
            "name": "Gemini Live",
            "mode": "LIVE",
            "provider": "google",
            "model_id": "gemini-2.0-flash",
            "request_timeout_sec": 5,
        },
        resolved_secret="fake-test-key",
    )

    def raise_timeout(*_args, **_kwargs):
        raise httpx.ReadTimeout("simulated timeout")

    monkeypatch.setattr("app.agents.gemini_adapter.stream_request_bounded", raise_timeout)
    events = []
    res = adapter.execute("Hello", {}, EventEmitter(events.append))
    assert res.status == "FAILED"
    assert res.error_code == "PROVIDER_TIMEOUT"
    assert any(e.event_type == "ERROR" and e.error_code == "PROVIDER_TIMEOUT" for e in events)

    def raise_conn_err(*_args, **_kwargs):
        raise httpx.ConnectError("simulated network error")

    monkeypatch.setattr("app.agents.gemini_adapter.stream_request_bounded", raise_conn_err)
    events2 = []
    res2 = adapter.execute("Hello", {}, EventEmitter(events2.append))
    assert res2.status == "FAILED"
    assert res2.error_code == "PROVIDER_ERROR"


def test_streaming_limit_aborts_oversized_chunked_response_without_full_buffering():
    chunks_yielded = 0

    class ChunkedStream(httpx.SyncByteStream):
        def __iter__(self):
            nonlocal chunks_yielded
            for _ in range(100):
                chunks_yielded += 1
                yield b"x" * 1024

    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, stream=ChunkedStream())
    )
    with httpx.Client(transport=transport) as client:
        with pytest.raises(ResponseTooLargeError):
            stream_request_bounded(client, "POST", "https://example.test/v1", max_bytes=4096)

    # Stream must abort shortly after crossing 4096 bytes instead of reading all 100 chunks
    assert chunks_yielded <= 6


def test_streaming_limit_rejects_oversized_content_length_before_reading_body():
    body_read = False

    class GuardedStream(httpx.SyncByteStream):
        def __iter__(self):
            nonlocal body_read
            body_read = True
            yield b"payload"

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={"content-length": str(10 * 1024 * 1024)},
            stream=GuardedStream(),
        )
    )
    with httpx.Client(transport=transport) as client:
        with pytest.raises(ResponseTooLargeError):
            stream_request_bounded(client, "POST", "https://example.test/v1", max_bytes=4096)

    assert body_read is False


def test_live_adapters_handle_streaming_size_limit_and_measure_init_duration(monkeypatch):
    def raise_large(*_args, **_kwargs):
        raise ResponseTooLargeError("Stream exceeded limit")

    for adapter_cls, provider in [
        (OpenAICompatibleAdapter, "openai"),
        (AnthropicAdapter, "anthropic"),
        (GeminiAdapter, "google"),
    ]:
        monkeypatch.setattr(
            f"app.agents.{'openai_adapter' if adapter_cls is OpenAICompatibleAdapter else 'anthropic_adapter' if adapter_cls is AnthropicAdapter else 'gemini_adapter'}.stream_request_bounded",
            raise_large,
        )
        adapter = adapter_cls(
            {
                "agent_key": f"{provider}-live",
                "name": f"{provider} Live",
                "mode": "LIVE",
                "provider": provider,
                "model_id": "test-model",
                "request_timeout_sec": 5,
            },
            resolved_secret="fake-test-key",
        )
        events = []
        res = adapter.execute("Hi", {}, EventEmitter(events.append))
        assert res.status == "FAILED"
        assert res.error_code == "RESPONSE_TOO_LARGE"

        start_event = next(e for e in events if e.event_type == "AGENT_START")
        # Measured duration from perf_counter (sub-millisecond local validation -> 0 ms, not hardcoded 2 ms)
        assert start_event.duration_ms is not None
        assert 0 <= start_event.duration_ms <= 50
        assert start_event.duration_ms != 2

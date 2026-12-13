from typing import Any, Optional

import httpx

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class ResponseTooLargeError(Exception):
    """Raised when a streaming HTTP response exceeds MAX_RESPONSE_BYTES."""


def _read_bounded_stream(resp: httpx.Response, max_bytes: int) -> bytes:
    content_len_hdr = resp.headers.get("content-length")
    parsed_len: Optional[int] = None
    if content_len_hdr is not None:
        try:
            parsed_len = int(content_len_hdr)
        except ValueError:
            parsed_len = None

    if parsed_len is not None and parsed_len > max_bytes:
        raise ResponseTooLargeError(
            f"Provider response Content-Length ({parsed_len} bytes) exceeds the {max_bytes} byte safety limit."
        )

    chunk_size = min(16384, max(1, max_bytes // 2))
    buf = bytearray()
    for chunk in resp.iter_bytes(chunk_size=chunk_size):
        if not chunk:
            continue
        if len(buf) + len(chunk) > max_bytes:
            raise ResponseTooLargeError(
                f"Provider response stream exceeded the {max_bytes} byte safety limit."
            )
        buf.extend(chunk)
    return bytes(buf)


def stream_request_bounded(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    json_payload: Optional[dict[str, Any]] = None,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> tuple[int, bytes]:
    """
    Execute an HTTP request using streaming and abort immediately if the payload
    exceeds max_bytes rather than buffering the entire oversized body in memory.
    """
    with client.stream(method, url, headers=headers, json=json_payload) as resp:
        body = _read_bounded_stream(resp, max_bytes=max_bytes)
        return resp.status_code, body

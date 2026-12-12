import ipaddress
import socket
from urllib.parse import urlparse

from app.config import get_settings

BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
}


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, allow_local: bool) -> bool:
    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        return True
    if not allow_local and (ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_reserved):
        return True
    return False


def validate_custom_endpoint_url(raw_url: str) -> str:
    """
    Validate a custom OpenAI-compatible base URL against SSRF and secret-leak risks.
    Returns the normalized URL without trailing slash.
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("Base URL cannot be empty.")
    if len(cleaned) > 500:
        raise ValueError("Base URL exceeds maximum allowed length (500 characters).")

    parsed = urlparse(cleaned)
    settings = get_settings()
    allow_local = bool(settings.allow_local_custom_endpoints)

    if parsed.scheme not in ("http", "https"):
        raise ValueError("Base URL must use http:// or https://.")
    if settings.app_env.lower() != "development" and parsed.scheme != "https":
        raise ValueError("Non-development environments require https:// for custom endpoints.")
    if parsed.username or parsed.password:
        raise ValueError("Base URL must not embed credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Base URL must not contain query parameters or fragments.")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Base URL must include a valid hostname.")
    if host in BLOCKED_HOSTS:
        raise ValueError("Destination host is blocked for security reasons.")
    if not allow_local and host in ("localhost", "localhost.localdomain"):
        raise ValueError(
            "Loopback destinations are blocked unless ALLOW_LOCAL_CUSTOM_ENDPOINTS=true is set."
        )

    # Check literal IP first
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_disallowed_ip(ip_obj, allow_local=allow_local):
            raise ValueError("Destination IP address is in a blocked/private range.")
    except ValueError as exc:
        if "blocked/private" in str(exc):
            raise
        # Resolve DNS hostname if resolvable; skip offline DNS failure unless explicitly blocked
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
            for _fam, _type, _proto, _canon, sockaddr in infos:
                ip_str = sockaddr[0]
                ip_obj = ipaddress.ip_address(ip_str)
                if _is_disallowed_ip(ip_obj, allow_local=allow_local):
                    raise ValueError("Destination resolves to a blocked/private IP address.")
        except socket.gaierror:
            pass

    return cleaned.rstrip("/")


def sanitize_url_for_display(url: str) -> str:
    """Strip query/credentials from any URL before logging or displaying in trace summaries."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}{parsed.path}"

"""
URL safety check to prevent SSRF.

A webhook delivery platform must let customers point at arbitrary URLs, but
it must NOT let them point at internal-only addresses (loopback, private
networks, cloud metadata services, etc.).

The check is done *before* every delivery (not just at endpoint creation)
because DNS can change between create and send.
"""
import ipaddress
import socket
from urllib.parse import urlparse

from app.config import settings


def is_safe_url(url: str) -> tuple[bool, str]:
    """
    Returns (is_safe, reason). `reason` is a short human-readable string
    that's useful for logging / error classification.
    """
    try:
        parsed = urlparse(url)
    except Exception as e:
        return False, f"invalid_url: {e}"

    if parsed.scheme not in ("http", "https"):
        return False, f"invalid_scheme: {parsed.scheme!r}"

    hostname = parsed.hostname
    if not hostname:
        return False, "no_hostname"

    # If local URLs are explicitly allowed (local dev only), skip the IP check.
    if settings.ALLOW_LOCAL_URLS:
        return True, "allowed_local"

    try:
        infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as e:
        return False, f"dns_error: {e}"

    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            return False, f"invalid_ip: {ip_str}"

        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return False, f"blocked_ip: {ip_str}"

    return True, "ok"
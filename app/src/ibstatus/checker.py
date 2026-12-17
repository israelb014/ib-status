"""Performs a single HTTP check against a target."""

from __future__ import annotations

import socket
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class Target:
    id: str
    name: str
    url: str


@dataclass(frozen=True)
class CheckResult:
    target_id: str
    checked_at: datetime
    status_code: int | None
    latency_ms: float | None
    up: bool
    cert_days_left: int | None
    error: str | None


CertFn = Callable[[str, int, float], int | None]


def cert_days_left(host: str, port: int = 443, timeout: float = 10.0) -> int | None:
    """Return whole days until the TLS certificate of host:port expires."""
    context = ssl.create_default_context()
    with (
        socket.create_connection((host, port), timeout=timeout) as sock,
        context.wrap_socket(sock, server_hostname=host) as tls,
    ):
        cert = tls.getpeercert()
    if not cert or "notAfter" not in cert:
        return None
    not_after = ssl.cert_time_to_seconds(str(cert["notAfter"]))
    return int((not_after - time.time()) // 86400)


def is_up(status_code: int) -> bool:
    return 200 <= status_code < 400


def check_target(
    target: Target,
    client: httpx.Client,
    cert_fn: CertFn = cert_days_left,
    timeout: float = 10.0,
) -> CheckResult:
    """GET the target (following redirects) and, for https, read the cert expiry."""
    checked_at = datetime.now(UTC)
    status_code: int | None = None
    latency_ms: float | None = None
    error: str | None = None
    up = False

    start = time.perf_counter()
    try:
        response = client.get(target.url, timeout=timeout, follow_redirects=True)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        status_code = response.status_code
        up = is_up(status_code)
        if not up:
            error = f"HTTP {status_code}"
    except httpx.HTTPError as exc:
        error = f"{type(exc).__name__}: {exc}"[:500]

    days: int | None = None
    parts = urlsplit(target.url)
    if parts.scheme == "https" and parts.hostname:
        try:
            days = cert_fn(parts.hostname, parts.port or 443, timeout)
        except (OSError, ValueError) as exc:
            if error is None:
                error = f"TLS: {exc}"[:500]

    return CheckResult(
        target_id=target.id,
        checked_at=checked_at,
        status_code=status_code,
        latency_ms=latency_ms,
        up=up,
        cert_days_left=days,
        error=error,
    )

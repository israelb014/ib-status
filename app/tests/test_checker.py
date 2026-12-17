import ssl
import time
from unittest import mock

import httpx
import pytest

from ibstatus import checker
from ibstatus.checker import Target, cert_days_left, check_target, is_up

T = Target(id="t", name="T", url="https://example.test/path")


def _client(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


def test_is_up_boundaries() -> None:
    assert is_up(200)
    assert is_up(399)
    assert not is_up(400)
    assert not is_up(199)


def test_successful_check_follows_redirects_and_reads_cert() -> None:
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if req.url.path == "/path":
            return httpx.Response(301, headers={"Location": "https://example.test/final"})
        return httpx.Response(200, text="ok")

    seen: list[tuple[str, int]] = []

    def cert(host: str, port: int, timeout: float) -> int:
        seen.append((host, port))
        return 42

    r = check_target(T, _client(httpx.MockTransport(handler)), cert_fn=cert)
    assert r.up is True
    assert r.status_code == 200
    assert r.latency_ms is not None
    assert r.latency_ms >= 0
    assert r.cert_days_left == 42
    assert r.error is None
    assert calls == ["https://example.test/path", "https://example.test/final"]
    assert seen == [("example.test", 443)]


def test_http_error_status_is_down() -> None:
    client = _client(httpx.MockTransport(lambda req: httpx.Response(503)))
    r = check_target(T, client, cert_fn=lambda h, p, t: 10)
    assert r.up is False
    assert r.status_code == 503
    assert r.error == "HTTP 503"


def test_connection_error_is_down_and_cert_error_does_not_override() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=req)

    def cert(host: str, port: int, timeout: float) -> int:
        raise OSError("no tls")

    r = check_target(T, _client(httpx.MockTransport(handler)), cert_fn=cert)
    assert r.up is False
    assert r.status_code is None
    assert r.latency_ms is None
    assert r.error is not None
    assert r.error.startswith("ConnectError")


def test_tls_error_reported_when_http_ok() -> None:
    def cert(host: str, port: int, timeout: float) -> int:
        raise ssl.SSLError("bad cert")

    client = _client(httpx.MockTransport(lambda req: httpx.Response(200)))
    r = check_target(T, client, cert_fn=cert)
    assert r.up is True
    assert r.cert_days_left is None
    assert r.error is not None
    assert r.error.startswith("TLS:")


def test_plain_http_skips_cert() -> None:
    t = Target(id="h", name="H", url="http://example.test:8080/")

    def cert(host: str, port: int, timeout: float) -> int:
        pytest.fail("cert should not be checked for http")

    client = _client(httpx.MockTransport(lambda req: httpx.Response(204)))
    r = check_target(t, client, cert_fn=cert)
    assert r.up is True
    assert r.cert_days_left is None


def test_custom_port_passed_to_cert_fn() -> None:
    t = Target(id="p", name="P", url="https://example.test:8443/")
    got: list[int] = []
    client = _client(httpx.MockTransport(lambda req: httpx.Response(200)))
    check_target(t, client, cert_fn=lambda h, p, to: got.append(p) or 1)
    assert got == [8443]


def _fake_tls(cert: dict[str, str] | None) -> mock.MagicMock:
    tls = mock.MagicMock()
    tls.__enter__.return_value = tls
    tls.getpeercert.return_value = cert
    return tls


def test_cert_days_left_parses_not_after(monkeypatch: pytest.MonkeyPatch) -> None:
    sock = mock.MagicMock()
    sock.__enter__.return_value = sock
    monkeypatch.setattr(checker.socket, "create_connection", lambda *a, **k: sock)
    future = time.time() + 10.5 * 86400
    not_after = time.strftime("%b %d %H:%M:%S %Y GMT", time.gmtime(future))
    ctx = mock.MagicMock()
    ctx.wrap_socket.return_value = _fake_tls({"notAfter": not_after})
    monkeypatch.setattr(checker.ssl, "create_default_context", lambda: ctx)
    assert cert_days_left("example.test") == 10
    ctx.wrap_socket.assert_called_once_with(sock, server_hostname="example.test")


def test_cert_days_left_none_without_cert(monkeypatch: pytest.MonkeyPatch) -> None:
    sock = mock.MagicMock()
    sock.__enter__.return_value = sock
    monkeypatch.setattr(checker.socket, "create_connection", lambda *a, **k: sock)
    ctx = mock.MagicMock()
    ctx.wrap_socket.return_value = _fake_tls({})
    monkeypatch.setattr(checker.ssl, "create_default_context", lambda: ctx)
    assert cert_days_left("example.test") is None

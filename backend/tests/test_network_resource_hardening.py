from __future__ import annotations

import asyncio
import socket
from pathlib import Path
from typing import Any

import httpx
import pytest

import backend.retrieval.web.fetch as fetch
from backend.retrieval.web.fetch import FetchError
from backend.server.service_container import GlobalJobGuard
from backend.server.ws_handlers import handle_streaming_command
from backend.services.annotation_service import _validate_brush_mask_dimensions


_JPEG_BODY = b"\xff\xd8\xff\xe0" + b"x" * 2048


def _dns_result(address: str) -> list[tuple[Any, ...]]:
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return [(family, socket.SOCK_STREAM, 6, "", (address, 443))]


def test_remote_url_validation_blocks_non_http_and_private_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(FetchError, match="HTTP and HTTPS"):
        fetch._validate_remote_url("file:///etc/passwd")

    monkeypatch.setattr(
        fetch.socket,
        "getaddrinfo",
        lambda *args, **kwargs: _dns_result("127.0.0.1"),
    )
    with pytest.raises(FetchError, match="non-public"):
        fetch._validate_remote_url("https://images.example/image.jpg")


def test_remote_url_validation_accepts_public_dns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        fetch.socket,
        "getaddrinfo",
        lambda *args, **kwargs: _dns_result("93.184.216.34"),
    )
    pinned = fetch._validate_remote_url(
        "https://upload.wikimedia.org:8443/image.jpg?size=large"
    )

    assert pinned.url == "https://93.184.216.34:8443/image.jpg?size=large"
    assert pinned.host_header == "upload.wikimedia.org:8443"
    assert pinned.sni_hostname == "upload.wikimedia.org"


@pytest.mark.parametrize(
    "address",
    [
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "::ffff:169.254.1.1",
        "::ffff:224.0.0.1",
        "::ffff:240.0.0.1",
        "::ffff:0.0.0.0",
    ],
)
def test_remote_url_validation_blocks_mapped_ipv4_non_public_addresses(
    address: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        fetch.socket,
        "getaddrinfo",
        lambda *args, **kwargs: _dns_result(address),
    )

    with pytest.raises(FetchError, match="non-public"):
        fetch._validate_remote_url("https://images.example/image.jpg")


def test_remote_url_validation_accepts_mapped_public_ipv4(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        fetch.socket,
        "getaddrinfo",
        lambda *args, **kwargs: _dns_result("::ffff:93.184.216.34"),
    )

    pinned = fetch._validate_remote_url("https://images.example/image.jpg")

    assert pinned.url == "https://[::ffff:93.184.216.34]/image.jpg"
    assert pinned.host_header == "images.example"
    assert pinned.sni_hostname == "images.example"


def test_download_validates_redirect_and_streams_to_disk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []
    resolved_hosts: list[str] = []

    def transport(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "93.184.216.34":
            return httpx.Response(
                302,
                headers={"location": "https://cdn.example/image.jpg"},
                request=request,
            )
        return httpx.Response(200, content=_JPEG_BODY, request=request)

    def getaddrinfo(host: str, *args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        resolved_hosts.append(host)
        address = {
            "origin.example": "93.184.216.34",
            "cdn.example": "151.101.1.140",
        }[host]
        return _dns_result(address)

    client = httpx.Client(transport=httpx.MockTransport(transport))
    monkeypatch.setattr(fetch, "_DOWNLOAD_CLIENT", client)
    monkeypatch.setattr(fetch.socket, "getaddrinfo", getaddrinfo)
    destination = tmp_path / "image.jpg"

    fetch.download_image("https://origin.example/start", destination)

    assert resolved_hosts == ["origin.example", "cdn.example"]
    assert [str(request.url) for request in requests] == [
        "https://93.184.216.34/start",
        "https://151.101.1.140/image.jpg",
    ]
    assert [request.headers["host"] for request in requests] == [
        "origin.example",
        "cdn.example",
    ]
    assert [request.extensions["sni_hostname"] for request in requests] == [
        "origin.example",
        "cdn.example",
    ]
    assert destination.read_bytes() == _JPEG_BODY
    client.close()


def test_download_relative_redirect_re_resolves_logical_host(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []
    resolution_count = 0

    def transport(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                302,
                headers={"location": "/final.jpg"},
                request=request,
            )
        return httpx.Response(200, content=_JPEG_BODY, request=request)

    def getaddrinfo(*args: Any, **kwargs: Any) -> list[tuple[Any, ...]]:
        nonlocal resolution_count
        resolution_count += 1
        address = "93.184.216.34" if resolution_count == 1 else "93.184.216.35"
        return _dns_result(address)

    client = httpx.Client(transport=httpx.MockTransport(transport))
    monkeypatch.setattr(fetch, "_DOWNLOAD_CLIENT", client)
    monkeypatch.setattr(fetch.socket, "getaddrinfo", getaddrinfo)
    destination = tmp_path / "image.jpg"

    fetch.download_image("https://origin.example/start", destination)

    assert [str(request.url) for request in requests] == [
        "https://93.184.216.34/start",
        "https://93.184.216.35/final.jpg",
    ]
    assert all(request.headers["host"] == "origin.example" for request in requests)
    assert all(
        request.extensions["sni_hostname"] == "origin.example"
        for request in requests
    )
    assert all(request.headers["connection"] == "close" for request in requests)
    client.close()


def test_download_size_cap_removes_partial_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def transport(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=_JPEG_BODY, request=request)

    client = httpx.Client(transport=httpx.MockTransport(transport))
    monkeypatch.setattr(fetch, "_DOWNLOAD_CLIENT", client)
    monkeypatch.setattr(
        fetch.socket,
        "getaddrinfo",
        lambda *args, **kwargs: _dns_result("151.101.1.140"),
    )
    monkeypatch.setattr(fetch, "MINING_MAX_DOWNLOAD_BYTES", 1500)
    destination = tmp_path / "partial.jpg"

    with pytest.raises(FetchError, match="size limit"):
        fetch.download_image("https://cdn.example/image.jpg", destination)

    assert not destination.exists()
    client.close()


class _RecordingWebSocket:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def send_text(self, raw: str) -> None:
        import json

        self.events.append(json.loads(raw))


class _BusyServices:
    def __init__(self) -> None:
        self.job_guard = GlobalJobGuard()


def test_global_job_guard_returns_stable_busy_error() -> None:
    services = _BusyServices()
    assert services.job_guard.try_acquire("run_agent")
    websocket = _RecordingWebSocket()

    handled = asyncio.run(
        handle_streaming_command(
            "run_pipeline",
            {},
            services,  # type: ignore[arg-type]
            websocket,  # type: ignore[arg-type]
            "busy-1",
        )
    )

    assert handled
    assert websocket.events == [
        {
            "type": "error",
            "code": "JOB_BUSY",
            "message": "Another resource-intensive job is already running.",
            "request_id": "busy-1",
        }
    ]
    assert services.job_guard.active_job == "run_agent"


@pytest.mark.parametrize(
    ("width", "height"),
    [(0, 10), (-1, 10), (32_769, 10), (20_000, 20_000)],
)
def test_brush_mask_dimensions_are_bounded(width: int, height: int) -> None:
    with pytest.raises(ValueError):
        _validate_brush_mask_dimensions(width, height)


def test_brush_mask_dimensions_accept_normal_image() -> None:
    _validate_brush_mask_dimensions(4096, 4096)

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import backend.server.app as app_module
from backend.server.app import (
    TOKEN_ENV,
    TOKEN_HEADER,
    configured_token,
    create_app,
    health_proof,
    origin_is_allowed,
)
from backend.server.service_container import GlobalJobGuard, ServiceContainer
from backend.server.ws_handlers import dispatch_command, handle_streaming_command

TOKEN = "test-only-backend-token"
HEALTH_CHALLENGE = "a" * 64


def test_backend_token_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    with pytest.raises(RuntimeError, match=TOKEN_ENV):
        configured_token()


def test_health_fails_closed_and_accepts_matching_token() -> None:
    with TestClient(create_app(backend_token=TOKEN)) as client:
        assert (
            client.get("/health", params={"challenge": HEALTH_CHALLENGE}).status_code
            == 401
        )
        assert (
            client.get(
                "/health",
                params={"challenge": HEALTH_CHALLENGE},
                headers={TOKEN_HEADER: "wrong"},
            ).status_code
            == 401
        )
        response = client.get(
            "/health",
            params={"challenge": HEALTH_CHALLENGE},
            headers={TOKEN_HEADER: TOKEN},
        )

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "challenge": HEALTH_CHALLENGE,
        "proof": health_proof(TOKEN, HEALTH_CHALLENGE),
    }


@pytest.mark.parametrize("challenge", [None, "", "a" * 63, "g" * 64])
def test_health_rejects_invalid_challenges(challenge: str | None) -> None:
    params = {} if challenge is None else {"challenge": challenge}
    with TestClient(create_app(backend_token=TOKEN)) as client:
        response = client.get(
            "/health",
            params=params,
            headers={TOKEN_HEADER: TOKEN},
        )

    assert response.status_code == 400


def test_health_endpoint_requires_token() -> None:
    params = {"challenge": HEALTH_CHALLENGE}
    with TestClient(create_app(backend_token=TOKEN)) as client:
        assert client.get("/health", params=params).status_code == 401
        assert (
            client.get(
                "/health",
                params=params,
                headers={TOKEN_HEADER: "wrong"},
            ).status_code
            == 401
        )


def test_websocket_auth_and_direct_request_correlation() -> None:
    with TestClient(create_app(backend_token=TOKEN)) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws"):
                pass

        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/ws",
                headers={TOKEN_HEADER: TOKEN, "Origin": "https://example.com"},
            ):
                pass

        with client.websocket_connect(
            "/ws",
            headers={TOKEN_HEADER: TOKEN},
        ) as websocket:
            websocket.send_json(
                {"request_id": "request-1", "command": "ping", "payload": {}}
            )
            assert websocket.receive_json() == {
                "type": "pong",
                "request_id": "request-1",
            }


def test_origin_validation_allows_native_and_loopback_only() -> None:
    assert origin_is_allowed(None)
    assert origin_is_allowed("http://localhost:3000")
    assert origin_is_allowed("https://127.0.0.1")
    assert not origin_is_allowed("https://example.com")
    assert not origin_is_allowed("http://localhost:not-a-port")
    assert not origin_is_allowed("http://localhost/path")
    assert not origin_is_allowed("null")


def test_websocket_rejects_oversized_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "WEBSOCKET_MAX_MESSAGE_BYTES", 64)
    with TestClient(create_app(backend_token=TOKEN)) as client:
        with client.websocket_connect(
            "/ws",
            headers={TOKEN_HEADER: TOKEN},
        ) as websocket:
            websocket.send_text("x" * 65)
            assert websocket.receive_json() == {
                "type": "error",
                "code": "MESSAGE_TOO_LARGE",
                "message": "WebSocket message exceeds the size limit.",
            }


def test_invalid_envelope_is_stable() -> None:
    response = asyncio.run(
        dispatch_command(
            json.dumps({"command": "ping", "payload": {}}),
            ServiceContainer(),
            _RecordingWebSocket(),  # type: ignore[arg-type]
        )
    )
    assert response == {
        "type": "error",
        "code": "INVALID_ENVELOPE",
        "message": "Invalid command envelope.",
    }


class _RecordingWebSocket:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def send_text(self, raw: str) -> None:
        self.events.append(json.loads(raw))


class _Pipeline:
    async def run(self, payload: dict[str, Any]):
        yield {"type": "pipeline_progress", "current": 1}
        yield {"type": "pipeline_result", "ok": True}


class _StreamingServices:
    pipeline_service = _Pipeline()
    job_guard = GlobalJobGuard()


def test_streamed_responses_echo_request_id() -> None:
    websocket = _RecordingWebSocket()
    handled = asyncio.run(
        handle_streaming_command(
            "run_pipeline",
            {},
            _StreamingServices(),  # type: ignore[arg-type]
            websocket,  # type: ignore[arg-type]
            "stream-1",
        )
    )

    assert handled
    assert websocket.events == [
        {
            "type": "pipeline_progress",
            "current": 1,
            "request_id": "stream-1",
        },
        {"type": "pipeline_result", "ok": True, "request_id": "stream-1"},
    ]

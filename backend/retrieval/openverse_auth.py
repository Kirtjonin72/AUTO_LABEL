from __future__ import annotations

import logging
import threading
import time

import httpx

from backend.config import (
    MINING_HTTP_USER_AGENT,
    OPENVERSE_API_BASE,
    OPENVERSE_CLIENT_ID,
    OPENVERSE_CLIENT_SECRET,
)
from backend.retrieval.http_client import mining_request_headers

logger = logging.getLogger(__name__)

_TOKEN_LOCK = threading.Lock()
_CACHED_TOKEN: str | None = None
_TOKEN_EXPIRES_AT = 0.0


def openverse_credentials_configured() -> bool:
    return bool(OPENVERSE_CLIENT_ID and OPENVERSE_CLIENT_SECRET)


def fetch_openverse_access_token(*, force_refresh: bool = False) -> str:
    global _CACHED_TOKEN, _TOKEN_EXPIRES_AT

    if not openverse_credentials_configured():
        raise RuntimeError(
            "Openverse OAuth credentials missing. Register at "
            "https://openverse.org/register/ and set OPENVERSE_CLIENT_ID and "
            "OPENVERSE_CLIENT_SECRET in .env"
        )

    with _TOKEN_LOCK:
        now = time.time()
        if not force_refresh and _CACHED_TOKEN and now < _TOKEN_EXPIRES_AT - 30:
            return _CACHED_TOKEN

        headers = {
            **mining_request_headers(),
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {
            "grant_type": "client_credentials",
            "client_id": OPENVERSE_CLIENT_ID,
            "client_secret": OPENVERSE_CLIENT_SECRET,
        }

        token_urls = (
            f"{OPENVERSE_API_BASE.rstrip('/')}/auth_tokens/token/",
            f"{OPENVERSE_API_BASE.rstrip('/')}/token",
        )

        with httpx.Client(timeout=30.0, headers={"User-Agent": MINING_HTTP_USER_AGENT}) as client:
            response: httpx.Response | None = None
            for token_url in token_urls:
                response = client.post(token_url, data=data, headers=headers)
                if response.status_code != 404:
                    break
            assert response is not None
            response.raise_for_status()
            payload = response.json()

        token = str(payload.get("access_token") or "").strip()
        if not token:
            raise RuntimeError("Openverse token response did not include access_token")

        expires_in = payload.get("expires_in")
        ttl = float(expires_in) if isinstance(expires_in, (int, float)) else 3600.0
        _CACHED_TOKEN = token
        _TOKEN_EXPIRES_AT = now + max(60.0, ttl)
        logger.info("Openverse access token refreshed (expires in %.0fs)", ttl)
        return token

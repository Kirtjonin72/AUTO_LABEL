from __future__ import annotations

from backend.config import MINING_HTTP_USER_AGENT


def mining_request_headers() -> dict[str, str]:
    """Headers required by Wikimedia and recommended for all retrieval downloads."""
    return {"User-Agent": MINING_HTTP_USER_AGENT}

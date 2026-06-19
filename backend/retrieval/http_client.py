from __future__ import annotations

import os


def mining_request_headers() -> dict[str, str]:
    """Headers for Wikimedia/Openverse API calls and retrieval downloads."""
    from backend.services.mining_contact import user_saved_contact_email

    explicit_user_agent = os.getenv("MINING_HTTP_USER_AGENT", "").strip()
    if explicit_user_agent:
        return {"User-Agent": explicit_user_agent}

    email = user_saved_contact_email()
    contact = email or "unknown@localhost"
    return {"User-Agent": f"AUTOLABEL/1.0 ({contact}) Python-httpx"}

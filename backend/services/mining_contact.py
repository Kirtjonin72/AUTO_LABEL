from __future__ import annotations

import re
from typing import Any

import backend.config as config

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_USER_ENV_KEY = "APP_CONTACT_EMAIL"


def _read_user_saved_contact_email() -> str:
    """Contact email saved by the user in user_data/.env (not repo root .env)."""
    path = config.USER_ENV_PATH
    if not path.is_file():
        return ""

    prefix = f"{_USER_ENV_KEY}="
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(prefix):
            value = stripped[len(prefix) :].strip().strip('"').strip("'")
            return value
    return ""


def user_saved_contact_email() -> str:
    return _read_user_saved_contact_email().strip()


def mining_contact_configured() -> bool:
    email = user_saved_contact_email()
    if not email or email == "unknown@localhost":
        return False
    return "@" in email


def validate_contact_email(email: str) -> str:
    normalized = email.strip()
    if not normalized:
        raise ValueError("Contact email is required")
    if not _EMAIL_RE.match(normalized):
        raise ValueError("Invalid email address")
    return normalized


def get_mining_contact() -> dict[str, Any]:
    email = user_saved_contact_email()
    configured = mining_contact_configured()
    return {
        "configured": configured,
        "email": email if configured else "",
    }


def set_mining_contact(email: str) -> dict[str, Any]:
    normalized = validate_contact_email(email)
    config.write_user_env_value(_USER_ENV_KEY, normalized)
    config.reload_mining_contact_config()

    from backend.retrieval.resolver import reset_download_client

    reset_download_client()

    return get_mining_contact()


def require_mining_contact_for_wikimedia(source_names: list[str]) -> None:
    if "wikimedia" not in {name.lower() for name in source_names}:
        return
    if mining_contact_configured():
        return
    raise ValueError(
        "Contact email is required for Wikimedia Commons web download. "
        "Enter your email in Create dataset before downloading."
    )

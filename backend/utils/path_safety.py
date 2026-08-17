"""Small, shared checks for paths built from untrusted request data."""

from __future__ import annotations

import re
from pathlib import Path


_PROJECT_ID_RE = re.compile(r"^[0-9a-f]{12}$")


def validate_project_id(project_id: str) -> str:
    """Return a valid project ID or raise ``ValueError``.

    Project IDs are generated from the first 12 lowercase hexadecimal
    characters of a UUID. Keeping the accepted format equally narrow prevents
    separators, drive names, and traversal components from becoming paths.
    """
    value = str(project_id)
    if not _PROJECT_ID_RE.fullmatch(value):
        raise ValueError("Project ID must be 12 lowercase hexadecimal characters")
    return value


def validate_file_name(file_name: str) -> str:
    """Return a safe, non-empty basename or raise ``ValueError``.

    Both slash styles are rejected explicitly so this check behaves the same
    on Windows and POSIX systems.
    """
    value = str(file_name)
    if (
        not value
        or value in {".", ".."}
        or "/" in value
        or "\\" in value
        or "\x00" in value
        or Path(value).name != value
    ):
        raise ValueError("File name must be a basename without path separators")
    return value


def safe_join_under_root(root: Path, *parts: str) -> Path:
    """Resolve a child path and require its canonical location under ``root``.

    ``Path.resolve`` follows existing symlinks in both the root and child. The
    containment check therefore blocks ``..`` traversal and symlinks that
    redirect a child outside the canonical root. The target need not exist.
    """
    canonical_root = Path(root).resolve(strict=False)
    candidate = canonical_root.joinpath(*(str(part) for part in parts)).resolve(
        strict=False
    )
    try:
        candidate.relative_to(canonical_root)
    except ValueError as exc:
        raise ValueError("Resolved path escapes the allowed root") from exc
    if candidate == canonical_root:
        raise ValueError("Resolved path must be below the allowed root")
    return candidate


def paths_equal(
    left: str | Path,
    right: str | Path,
    *,
    compare_text_on_error: bool = False,
) -> bool:
    """Compare canonical paths while preserving caller-specific error behavior."""
    try:
        return Path(left).resolve() == Path(right).resolve()
    except OSError:
        if compare_text_on_error:
            return str(left).rstrip("\\/") == str(right).rstrip("\\/")
        return False

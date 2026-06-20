"""Hugging Face Hub workarounds for Windows (no Developer Mode / WinError 1314)."""

from __future__ import annotations

import os
from pathlib import Path


def force_copy_mode(cache_dir: Path | None = None) -> None:
    """Force huggingface_hub to copy files instead of creating symlinks.

    HF checks symlink support per repo subfolder, not only the hub root.
    Setting the hub dict entry alone is not enough on Windows.
    """
    if os.name != "nt":
        return

    from huggingface_hub import file_download

    if not getattr(file_download, "_autolabel_force_copy_mode", False):

        def _always_copy_mode(_cache_dir: str | Path | None = None) -> bool:
            return False

        file_download.are_symlinks_supported = _always_copy_mode  # type: ignore[assignment]
        file_download._autolabel_force_copy_mode = True

    if cache_dir is not None:
        key = str(Path(cache_dir).expanduser().resolve())
        file_download._are_symlinks_supported_in_dir[key] = False


def is_windows_hf_cache_error(exc: BaseException) -> bool:
    """True for symlink / cache write failures we should recover from."""
    if os.name != "nt":
        return False
    if isinstance(exc, OSError):
        winerror = getattr(exc, "winerror", None)
        errno = getattr(exc, "errno", None)
        if winerror in (1314, 87) or errno in (13, 22):
            return True
    text = str(exc).lower()
    return "1314" in text or "errno 22" in text or "symlink" in text

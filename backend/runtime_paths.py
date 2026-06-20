"""Install vs dev path resolution for packaged and local runs."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_root() -> Path:
    env_root = os.environ.get("AUTOLABEL_INSTALL_ROOT", "").strip()
    if env_root:
        return Path(env_root)
    if is_frozen():
        return Path(sys.executable).resolve().parent.parent
    return Path(__file__).resolve().parents[1]


def is_dev_install(root: Path | None = None) -> bool:
    root = root or install_root()
    return (root / ".git").is_dir() and (root / "instructions.md").is_file()


def user_data_dir(root: Path | None = None) -> Path:
    root = root or install_root()
    if is_dev_install(root):
        return root / "user_data"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(root)
        return Path(base) / "AUTOLABEL" / "user_data"
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "AUTOLABEL"
            / "user_data"
        )
    return Path.home() / ".local" / "share" / "AUTOLABEL" / "user_data"


def logs_dir(root: Path | None = None) -> Path:
    root = root or install_root()
    if is_dev_install(root):
        return root / "backend" / "logs"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(root)
        return Path(base) / "AUTOLABEL" / "logs"
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "AUTOLABEL"
            / "logs"
        )
    return Path.home() / ".local" / "share" / "AUTOLABEL" / "logs"


def app_support_dir(root: Path | None = None) -> Path:
    """Writable AUTOLABEL root for release installs (Program Files is read-only)."""
    root = root or install_root()
    if is_dev_install(root):
        return root
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(root)
        return Path(base) / "AUTOLABEL"
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "AUTOLABEL"
        )
    return Path.home() / ".local" / "share" / "AUTOLABEL"


def runtime_dir(root: Path | None = None) -> Path:
    return app_support_dir(root) / "runtime"


def checkpoints_dir(root: Path | None = None) -> Path:
    root = root or install_root()
    if is_dev_install(root):
        return root / "checkpoints"
    return app_support_dir(root) / "checkpoints"


def hf_cache_dir(root: Path | None = None) -> Path:
    """Hugging Face hub cache (Florence, CLIP). Release installs use AppData, not ~/.cache."""
    root = root or install_root()
    if is_dev_install(root):
        return Path.home() / ".cache" / "huggingface"
    return app_support_dir(root) / "hf_cache"

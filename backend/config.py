from __future__ import annotations

from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECKPOINTS_DIR = PROJECT_ROOT / "checkpoints"
CHECKPOINTS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_ENGINE_CONFIG = {
    "detection_model": "florence-2-base",
    "segmentation_model": None,
    "device": "cuda",
    "dtype": "float16",
}

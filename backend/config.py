from __future__ import annotations

import os
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECKPOINTS_DIR = PROJECT_ROOT / "checkpoints"
CHECKPOINTS_DIR.mkdir(parents=True, exist_ok=True)

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

DEFAULT_ENGINE_CONFIG = {
    "detection_model": "florence-2-base",
    "segmentation_model": None,
    "device": "cuda",
    "dtype": "float16",
}

BING_SEARCH_API_KEY = os.getenv("BING_SEARCH_API_KEY", "").strip()
MINING_CONCURRENCY = max(1, int(os.getenv("MINING_CONCURRENCY", "4")))
MINING_SEARCH_BATCH_SIZE = max(10, int(os.getenv("MINING_SEARCH_BATCH_SIZE", "40")))
MINING_MAX_SEARCH_BATCHES = max(1, int(os.getenv("MINING_MAX_SEARCH_BATCHES", "20")))

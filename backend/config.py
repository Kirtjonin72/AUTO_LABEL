from __future__ import annotations

import os
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECKPOINTS_DIR = PROJECT_ROOT / "checkpoints"
CHECKPOINTS_DIR.mkdir(parents=True, exist_ok=True)

USER_DATA_DIR = PROJECT_ROOT / "user_data"
PROJECTS_DIR = USER_DATA_DIR / "projects"
USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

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

HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
IMAGENET_ROOT = os.getenv("IMAGENET_ROOT", "").strip()
IMAGENET_ENABLE_HF = os.getenv("IMAGENET_ENABLE_HF", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}
IMAGENET_HF_DATASET = os.getenv("IMAGENET_HF_DATASET", "ILSVRC/imagenet-1k").strip()
MINING_CONCURRENCY = max(1, int(os.getenv("MINING_CONCURRENCY", "2")))
MINING_SEARCH_BATCH_SIZE = max(10, int(os.getenv("MINING_SEARCH_BATCH_SIZE", "15")))
MINING_MAX_SEARCH_BATCHES = max(1, int(os.getenv("MINING_MAX_SEARCH_BATCHES", "20")))
RETRIEVAL_BATCH_MULTIPLIER = max(1, int(os.getenv("RETRIEVAL_BATCH_MULTIPLIER", "3")))
MINING_LOCAL_DIRS = os.getenv("MINING_LOCAL_DIRS", "").strip()
HF_MINING_DATASETS = os.getenv("HF_MINING_DATASETS", "").strip()
MINING_ENABLE_FIFTYONE = os.getenv("MINING_ENABLE_FIFTYONE", "false").strip().lower() in {
    "1",
    "true",
    "yes",
}
FIFTYONE_DATASET = os.getenv("FIFTYONE_DATASET", "coco-2017").strip()
FIFTYONE_SPLIT = os.getenv("FIFTYONE_SPLIT", "validation").strip()
IMAGENET_HF_PREFETCH = os.getenv("IMAGENET_HF_PREFETCH", "false").strip().lower() in {
    "1",
    "true",
    "yes",
}
IMAGENET_HF_PREFETCH_MAX = max(0, int(os.getenv("IMAGENET_HF_PREFETCH_MAX", "24")))

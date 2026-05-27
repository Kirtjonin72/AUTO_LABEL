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
APP_CONTACT_EMAIL = os.getenv("APP_CONTACT_EMAIL", "").strip()
_custom_user_agent = os.getenv("WIKIMEDIA_USER_AGENT", "").strip()
if _custom_user_agent:
    MINING_HTTP_USER_AGENT = _custom_user_agent
else:
    _contact = APP_CONTACT_EMAIL or "unknown@localhost"
    MINING_HTTP_USER_AGENT = f"AUTOLABEL/1.0 ({_contact}) Python-httpx"
MINING_SEARCH_BATCH_SIZE = max(10, int(os.getenv("MINING_SEARCH_BATCH_SIZE", "15")))
MINING_MAX_SEARCH_BATCHES = max(1, int(os.getenv("MINING_MAX_SEARCH_BATCHES", "20")))
MINING_DOWNLOAD_WORKERS = max(1, int(os.getenv("MINING_DOWNLOAD_WORKERS", "8")))
WIKIMEDIA_DOWNLOAD_WORKERS = max(
    1, int(os.getenv("WIKIMEDIA_DOWNLOAD_WORKERS", "2"))
)
MINING_DOWNLOAD_TIMEOUT = max(5.0, float(os.getenv("MINING_DOWNLOAD_TIMEOUT", "20")))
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
RETRIEVAL_CLIP_ENABLE = os.getenv("RETRIEVAL_CLIP_ENABLE", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}
RETRIEVAL_CLIP_MODEL = os.getenv(
    "RETRIEVAL_CLIP_MODEL",
    "openai/clip-vit-base-patch32",
).strip()
RETRIEVAL_CLIP_THRESHOLD = float(os.getenv("RETRIEVAL_CLIP_THRESHOLD", "0.22"))
RETRIEVAL_CLIP_BATCH_SIZE = max(1, int(os.getenv("RETRIEVAL_CLIP_BATCH_SIZE", "16")))
RETRIEVAL_CLIP_DEVICE = os.getenv("RETRIEVAL_CLIP_DEVICE", "cuda").strip().lower()
RETRIEVAL_CLIP_IMAGE_SIZE = max(64, int(os.getenv("RETRIEVAL_CLIP_IMAGE_SIZE", "224")))

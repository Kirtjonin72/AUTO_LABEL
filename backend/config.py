from __future__ import annotations

import os

from backend.runtime_paths import (
    checkpoints_dir,
    hf_cache_dir,
    install_root,
    is_dev_install,
    user_data_dir,
)

HOST = "127.0.0.1"

PORT = 8765

WEBSOCKET_MAX_MESSAGE_BYTES = max(
    1024, int(os.getenv("WEBSOCKET_MAX_MESSAGE_BYTES", str(1024 * 1024)))
)

PROJECT_ROOT = install_root()
CHECKPOINTS_DIR = checkpoints_dir(PROJECT_ROOT)
try:
    CHECKPOINTS_DIR.mkdir(parents=True, exist_ok=True)
except OSError as exc:
    import logging

    logging.getLogger(__name__).error(
        "Could not create checkpoints directory %s: %s",
        CHECKPOINTS_DIR,
        exc,
    )
    raise

USER_DATA_DIR = user_data_dir(PROJECT_ROOT)
PROJECTS_DIR = USER_DATA_DIR / "projects"
USER_ENV_PATH = USER_DATA_DIR / ".env"
USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

try:
    from dotenv import load_dotenv

    if is_dev_install(PROJECT_ROOT):
        load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(USER_ENV_PATH, override=True)
except ImportError:
    pass

HF_CACHE_DIR = hf_cache_dir(PROJECT_ROOT)
HF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
_hub = HF_CACHE_DIR / "hub"
_hub.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(HF_CACHE_DIR))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(_hub))
if os.name == "nt":
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    from backend.ai.hf_hub_windows import force_copy_mode

    force_copy_mode(_hub)



DEFAULT_ENGINE_CONFIG = {

    "detection_model": "florence-2-base",

    "segmentation_model": None,

    "device": "cuda",

    "dtype": "float16",

    "inference_max_side": 0,

}



HF_TOKEN = os.getenv("HF_TOKEN", "").strip()


def _env_int(name: str, default: int, minimum: int) -> int:
    return max(minimum, int(os.getenv(name, str(default))))


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes"}


# --- Web image retrieval ---
MINING_DOWNLOAD_WORKERS = _env_int("MINING_DOWNLOAD_WORKERS", 16, 1)
MINING_PER_HOST_CONNECTIONS = _env_int("MINING_PER_HOST_CONNECTIONS", 4, 1)
MINING_DOWNLOAD_TIMEOUT = max(5.0, float(os.getenv("MINING_DOWNLOAD_TIMEOUT", "20")))
MINING_MAX_DOWNLOAD_BYTES = _env_int("MINING_MAX_DOWNLOAD_BYTES", 50 * 1024 * 1024, 1024)
MINING_MAX_PAGE_BYTES = _env_int("MINING_MAX_PAGE_BYTES", 3 * 1024 * 1024, 64 * 1024)
MINING_MIN_IMAGE_SIDE = _env_int("MINING_MIN_IMAGE_SIDE", 256, 32)
MINING_SEARCH_PAGES = _env_int("MINING_SEARCH_PAGES", 8, 1)
MINING_MAX_PAGES_TO_SCAN = _env_int("MINING_MAX_PAGES_TO_SCAN", 40, 0)
MINING_IMAGES_PER_PAGE = _env_int("MINING_IMAGES_PER_PAGE", 12, 1)
MINING_CANDIDATE_BUDGET_FACTOR = _env_int("MINING_CANDIDATE_BUDGET_FACTOR", 25, 2)
MINING_DUPLICATE_HAMMING = _env_int("MINING_DUPLICATE_HAMMING", 6, 0)
MINING_PHOTOS_ONLY = _env_flag("MINING_PHOTOS_ONLY", True)

RETRIEVAL_CLIP_ENABLE = _env_flag("RETRIEVAL_CLIP_ENABLE", True)
RETRIEVAL_CLIP_MODEL = os.getenv(
    "RETRIEVAL_CLIP_MODEL",
    "openai/clip-vit-base-patch32",
).strip()
RETRIEVAL_CLIP_THRESHOLD = float(os.getenv("RETRIEVAL_CLIP_THRESHOLD", "0.22"))
RETRIEVAL_CLIP_BATCH_SIZE = _env_int("RETRIEVAL_CLIP_BATCH_SIZE", 16, 1)
RETRIEVAL_CLIP_DEVICE = os.getenv("RETRIEVAL_CLIP_DEVICE", "cuda").strip().lower()
RETRIEVAL_CLIP_IMAGE_SIZE = _env_int("RETRIEVAL_CLIP_IMAGE_SIZE", 224, 64)

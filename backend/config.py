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

APP_CONTACT_EMAIL = os.getenv("APP_CONTACT_EMAIL", "").strip()

_custom_user_agent = os.getenv("MINING_HTTP_USER_AGENT", "").strip()

if _custom_user_agent:

    MINING_HTTP_USER_AGENT = _custom_user_agent

else:

    _contact = APP_CONTACT_EMAIL or "unknown@localhost"

    MINING_HTTP_USER_AGENT = f"AUTOLABEL/1.0 ({_contact}) Python-httpx"

OPENVERSE_CLIENT_ID = os.getenv("OPENVERSE_CLIENT_ID", "").strip()

OPENVERSE_CLIENT_SECRET = os.getenv("OPENVERSE_CLIENT_SECRET", "").strip()

OPENVERSE_API_BASE = os.getenv("OPENVERSE_API_BASE", "https://api.openverse.org/v1").strip()

OPENVERSE_SEARCH_DELAY_MS = max(

    0, int(os.getenv("OPENVERSE_SEARCH_DELAY_MS", "200"))

)

MINING_ENABLE_OPENVERSE = os.getenv("MINING_ENABLE_OPENVERSE", "false").strip().lower() in {

    "1",

    "true",

    "yes",

}

MINING_SEARCH_BATCH_SIZE = max(10, int(os.getenv("MINING_SEARCH_BATCH_SIZE", "50")))

MINING_MAX_SEARCH_BATCHES = max(1, int(os.getenv("MINING_MAX_SEARCH_BATCHES", "20")))

MINING_TURBO_MAX_SEARCH_BATCHES = max(

    MINING_MAX_SEARCH_BATCHES,

    int(os.getenv("MINING_TURBO_MAX_SEARCH_BATCHES", "50")),

)

MINING_DOWNLOAD_WORKERS = max(1, int(os.getenv("MINING_DOWNLOAD_WORKERS", "8")))

WIKIMEDIA_DOWNLOAD_WORKERS = max(1, int(os.getenv("WIKIMEDIA_DOWNLOAD_WORKERS", "3")))

WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS = max(

    1, min(3, int(os.getenv("WIKIMEDIA_MAX_CONCURRENT_DOWNLOADS", "3")))

)

WIKIMEDIA_API_REQUESTS_PER_MIN = max(

    10, int(os.getenv("WIKIMEDIA_API_REQUESTS_PER_MIN", "180"))

)

WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC = max(

    0.5, float(os.getenv("WIKIMEDIA_DOWNLOAD_REQUESTS_PER_SEC", "4.5"))

)

WIKIMEDIA_THUMB_WIDTH = max(400, int(os.getenv("WIKIMEDIA_THUMB_WIDTH", "1200")))

WIKIMEDIA_URL_QUEUE_REFILL = max(1, int(os.getenv("WIKIMEDIA_URL_QUEUE_REFILL", "10")))

MINING_DOWNLOAD_TIMEOUT = max(5.0, float(os.getenv("MINING_DOWNLOAD_TIMEOUT", "20")))

MINING_MAX_DOWNLOAD_BYTES = max(

    1024, int(os.getenv("MINING_MAX_DOWNLOAD_BYTES", str(50 * 1024 * 1024)))

)

RETRIEVAL_BATCH_MULTIPLIER = max(1, int(os.getenv("RETRIEVAL_BATCH_MULTIPLIER", "3")))

MINING_TURBO_BATCH_MULTIPLIER = max(

    RETRIEVAL_BATCH_MULTIPLIER,

    int(os.getenv("MINING_TURBO_BATCH_MULTIPLIER", "5")),

)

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





def write_user_env_value(key: str, value: str) -> None:

    """Persist or update a single key in user_data/.env."""

    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []

    if USER_ENV_PATH.is_file():

        lines = USER_ENV_PATH.read_text(encoding="utf-8").splitlines()



    prefix = f"{key}="

    updated = False

    new_lines: list[str] = []

    for line in lines:

        if line.startswith(prefix):

            new_lines.append(f"{prefix}{value}")

            updated = True

        else:

            new_lines.append(line)

    if not updated:

        new_lines.append(f"{prefix}{value}")



    USER_ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")





def reload_mining_contact_config() -> None:

    """Reload contact email and User-Agent after user_data/.env changes."""

    global APP_CONTACT_EMAIL, MINING_HTTP_USER_AGENT

    from backend.services.mining_contact import user_saved_contact_email

    APP_CONTACT_EMAIL = user_saved_contact_email()

    custom_user_agent = os.getenv("MINING_HTTP_USER_AGENT", "").strip()

    if custom_user_agent:

        MINING_HTTP_USER_AGENT = custom_user_agent

    else:

        contact = APP_CONTACT_EMAIL or "unknown@localhost"

        MINING_HTTP_USER_AGENT = f"AUTOLABEL/1.0 ({contact}) Python-httpx"



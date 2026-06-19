"""Local Python server entry point (FastAPI + Uvicorn).

Sets up logging and crash handling, then serves the app on HOST:PORT (8765 by default).
Flutter spawns this process via BackendProcessManager.
"""
from __future__ import annotations

import faulthandler
import logging
import sys
from pathlib import Path

import uvicorn

from backend.runtime_paths import install_root, is_dev_install, logs_dir

ROOT = install_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import HOST, PORT
from backend.server.app import create_app

LOG_DIR = logs_dir(ROOT)
LOG_DIR.mkdir(parents=True, exist_ok=True)
CRASH_LOG = LOG_DIR / "crash.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

with CRASH_LOG.open("a", encoding="utf-8") as crash_stream:
    faulthandler.enable(file=crash_stream, all_threads=True)

app = create_app()


def main() -> None:
    if is_dev_install(ROOT):
        uvicorn.run(
            "backend.main:app",
            host=HOST,
            port=PORT,
            reload=False,
            log_level="info",
        )
    else:
        uvicorn.run(
            app,
            host=HOST,
            port=PORT,
            reload=False,
            log_level="info",
        )


if __name__ == "__main__":
    main()

"""Windows / platform checks before importing the sam3 package."""

from __future__ import annotations

import importlib.util
import sys


def ensure_sam3_importable() -> None:
    if importlib.util.find_spec("triton") is None:
        if sys.platform == "win32":
            raise RuntimeError(
                "SAM 3.1 requires triton-windows on Windows. "
                "Run: pip install triton-windows pycocotools psutil"
            )
        raise RuntimeError(
            "SAM 3.1 requires the triton package. Install backend requirements and retry."
        )

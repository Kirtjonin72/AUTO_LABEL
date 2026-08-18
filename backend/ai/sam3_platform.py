"""Windows / platform checks before importing the sam3 package."""

from __future__ import annotations

import importlib.util
import sys
import types
from importlib.resources import files


def _ensure_pkg_resources_shim() -> None:
    """Provide pkg_resources.resource_filename when setuptools 82+ removed the module.

    Upstream sam3 still imports pkg_resources in model_builder.py (fixed in sam3 PR #537,
    not yet in our pinned commit). SAM3 only needs resource_filename for bundled assets.
    """
    if importlib.util.find_spec("pkg_resources") is not None:
        return

    shim = types.ModuleType("pkg_resources")

    def resource_filename(package: str, resource: str) -> str:
        return str(files(package).joinpath(resource))

    shim.resource_filename = resource_filename  # type: ignore[attr-defined]
    sys.modules["pkg_resources"] = shim


def ensure_sam3_importable() -> None:
    _ensure_pkg_resources_shim()
    if importlib.util.find_spec("triton") is None:
        if sys.platform == "win32":
            raise RuntimeError(
                "SAM 3.1 requires triton-windows on Windows. "
                "Run: pip install triton-windows pycocotools psutil"
            )
        raise RuntimeError(
            "SAM 3.1 requires the triton package. Install backend requirements and retry."
        )

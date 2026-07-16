# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the AUTOLABEL Python backend (release builds only)."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent

backend_hidden = collect_submodules("backend")
uvicorn_hidden = collect_submodules("uvicorn")
fastapi_hidden = collect_submodules("fastapi")

hiddenimports = sorted(
    set(
        backend_hidden
        + uvicorn_hidden
        + fastapi_hidden
        + [
            "engineio.async_drivers.threading",
            "multipart",
            "sklearn.utils._typedefs",
            "cv2",
            "torch",
            "torchvision",
            "transformers",
            "sam2",
            "sam3",
            "pycocotools",
            "pycocotools._mask",
            "httpx",
            "huggingface_hub",
            "datasets",
            "einops",
            "timm",
            "psutil",
            "dotenv",
        ]
    )
)

a = Analysis(
    [str(ROOT / "backend" / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "download_sam3_checkpoint",
        "backend.download_sam3_checkpoint",
        "tkinter",
        "matplotlib",
        "notebook",
        "IPython",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="autolabel_backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="autolabel_backend",
)

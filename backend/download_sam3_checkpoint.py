"""Download SAM 3.1 weights into checkpoints/ for offline distribution.

Run once on a build machine with Hugging Face access:
  set HF_TOKEN=...   (or hf auth login)
  python backend/download_sam3_checkpoint.py

End users only need the file at checkpoints/sam3.1_multiplex.pt — no HF account.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.ai.registry import SAM3_MODELS
from backend.config import CHECKPOINTS_DIR


def main() -> None:
    spec = SAM3_MODELS["sam3.1"]
    dest = CHECKPOINTS_DIR / spec.checkpoint_file
    if dest.is_file() and dest.stat().st_size > 1_000_000:
        print(f"Checkpoint already present: {dest}")
        return

    from backend.ai.sam3_platform import ensure_sam3_importable

    ensure_sam3_importable()
    try:
        from sam3.model_builder import download_ckpt_from_hf
    except ImportError as exc:
        raise SystemExit(
            "Install backend dependencies first (pip install -r backend/requirements.txt)."
        ) from exc

    print("Downloading SAM 3.1 from Hugging Face (requires approved HF access)...")
    try:
        downloaded = Path(download_ckpt_from_hf(version=spec.hf_version))
    except Exception as exc:
        raise SystemExit(
            "Download failed. Request access at https://huggingface.co/facebook/sam3.1 "
            "then authenticate with `hf auth login` or HF_TOKEN in .env.\n"
            f"Details: {exc}"
        ) from exc

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(downloaded, dest)
    print(f"Saved to {dest}")
    print("Ship this file with your app installer so users do not need Hugging Face.")


if __name__ == "__main__":
    main()

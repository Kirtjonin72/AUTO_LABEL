"""CPU-only subprocess worker for ImageNet HF streaming.

Hugging Face ``datasets`` (pyarrow) crashes on Windows when CUDA is already
initialized in the parent process. This module must not import torch.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path


def fetch_candidates(
    *,
    split: str,
    class_indices: set[int],
    scan_limit: int,
    output_dir: Path,
    dataset_id: str,
    token: str | None,
) -> list[dict[str, str]]:
    from datasets import load_dataset

    output_dir.mkdir(parents=True, exist_ok=True)
    dataset = load_dataset(
        dataset_id,
        split=split,
        streaming=True,
        token=token or None,
    )

    found: list[dict[str, str]] = []
    scanned = 0
    for row_index, row in enumerate(dataset):
        if scanned >= scan_limit:
            break
        label = int(row["label"])
        if label not in class_indices:
            continue
        image = row.get("image")
        if image is None or not hasattr(image, "convert"):
            continue

        photo_id = f"{split}_{label}_{row_index}"
        dest = output_dir / f"{photo_id}.jpg"
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="JPEG", quality=95)
        payload = buffer.getvalue()
        if len(payload) < 1024:
            continue
        dest.write_bytes(payload)
        found.append({"photo_id": photo_id, "path": str(dest)})
        scanned += 1

    return found


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("usage: imagenet_hf_worker.py <request.json>", file=sys.stderr)
        return 2

    request = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    candidates = fetch_candidates(
        split=str(request["split"]),
        class_indices={int(value) for value in request["class_indices"]},
        scan_limit=max(1, int(request.get("scan_limit", 64))),
        output_dir=Path(request["output_dir"]),
        dataset_id=str(request["dataset_id"]),
        token=request.get("token") or None,
    )
    sys.stdout.write(json.dumps({"candidates": candidates}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

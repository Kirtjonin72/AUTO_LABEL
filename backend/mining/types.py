from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ImageCandidate:
    url: str
    source: str
    photo_id: str
    image_bytes: bytes | None = None
    local_path: Path | None = None

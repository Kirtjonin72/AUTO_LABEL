from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ImageCandidate:
    url: str
    source: str
    photo_id: str

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class OpenverseImageMeta:
    openverse_id: str
    title: str
    creator: str
    creator_url: str
    license: str
    license_version: str
    license_url: str
    foreign_landing_url: str
    attribution: str
    source_provider: str
    image_url: str

    @classmethod
    def from_api_result(cls, item: dict[str, Any]) -> OpenverseImageMeta:
        license_code = str(item.get("license") or "").strip()
        license_version = str(item.get("license_version") or "").strip()
        creator = str(item.get("creator") or "Unknown").strip()
        creator_url = str(item.get("creator_url") or "").strip()
        title = str(item.get("title") or "").strip()
        license_url = str(item.get("license_url") or "").strip()
        foreign_landing_url = str(item.get("foreign_landing_url") or "").strip()
        attribution = str(item.get("attribution") or "").strip()
        if not attribution:
            attribution = build_attribution_text(
                creator=creator,
                creator_url=creator_url,
                license=license_code,
                license_version=license_version,
                title=title,
                landing_url=foreign_landing_url,
            )
        return cls(
            openverse_id=str(item.get("id") or ""),
            title=title,
            creator=creator,
            creator_url=creator_url,
            license=license_code,
            license_version=license_version,
            license_url=license_url,
            foreign_landing_url=foreign_landing_url,
            attribution=attribution,
            source_provider=str(item.get("source") or item.get("provider") or ""),
            image_url=str(item.get("url") or "").strip(),
        )

    def to_sidecar_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["source"] = "openverse"
        payload["retrieved_at"] = datetime.now(UTC).isoformat()
        return payload


def build_attribution_text(
    *,
    creator: str,
    creator_url: str,
    license: str,
    license_version: str,
    title: str,
    landing_url: str,
) -> str:
    name = creator or "Unknown"
    work = f'"{title}"' if title else "Work"
    license_label = license
    if license_version:
        license_label = f"{license} {license_version}".strip()
    parts = [f"{work} by {name}"]
    if landing_url:
        parts.append(f"({landing_url})")
    if license_label:
        parts.append(f"— licensed under {license_label.upper()}")
    if creator_url:
        parts.append(f"Creator: {creator_url}")
    return " ".join(parts)


def sidecar_path_for_image(image_path: Path) -> Path:
    return image_path.with_name(f"{image_path.stem}.openverse.json")


def write_sidecar_for_staged_image(staged_path: Path, meta: OpenverseImageMeta) -> None:
    sidecar = sidecar_path_for_image(staged_path)
    sidecar.write_text(
        json.dumps(meta.to_sidecar_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def move_sidecar_with_image(staged_path: Path, dest_path: Path) -> None:
    staged_sidecar = sidecar_path_for_image(staged_path)
    if not staged_sidecar.is_file():
        return
    dest_sidecar = sidecar_path_for_image(dest_path)
    dest_sidecar.write_text(staged_sidecar.read_text(encoding="utf-8"), encoding="utf-8")
    staged_sidecar.unlink(missing_ok=True)

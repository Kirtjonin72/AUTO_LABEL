from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

SAM2_DOWNLOAD_BASE = "https://dl.fbaipublicfiles.com/segment_anything_2/092824"


@dataclass(frozen=True)
class FlorenceSpec:
    id: str
    hf_model_id: str


@dataclass(frozen=True)
class Sam2Spec:
    id: str
    title: str
    checkpoint_file: str
    config_relpath: str


@dataclass(frozen=True)
class Sam3Spec:
    id: str
    title: str
    checkpoint_file: str
    hf_version: str


FLORENCE_MODELS: dict[str, FlorenceSpec] = {
    "florence-2-base": FlorenceSpec("florence-2-base", "ducviet00/Florence-2-base-hf"),
    "florence-2-large": FlorenceSpec("florence-2-large", "ducviet00/Florence-2-large-hf"),
}

SAM2_MODELS: dict[str, Sam2Spec] = {
    "sam2-tiny": Sam2Spec(
        "sam2-tiny",
        "Tiny",
        "sam2.1_hiera_tiny.pt",
        "sam2.1/sam2.1_hiera_t.yaml",
    ),
    "sam2-small": Sam2Spec(
        "sam2-small",
        "Small",
        "sam2.1_hiera_small.pt",
        "sam2.1/sam2.1_hiera_s.yaml",
    ),
    "sam2-base-plus": Sam2Spec(
        "sam2-base-plus",
        "Base+",
        "sam2.1_hiera_base_plus.pt",
        "sam2.1/sam2.1_hiera_b+.yaml",
    ),
    "sam2-large": Sam2Spec(
        "sam2-large",
        "Large",
        "sam2.1_hiera_large.pt",
        "sam2.1/sam2.1_hiera_l.yaml",
    ),
}

SAM3_MODELS: dict[str, Sam3Spec] = {
    "sam3.1": Sam3Spec(
        "sam3.1",
        "SAM 3.1",
        "sam3.1_multiplex.pt",
        "sam3.1",
    ),
}

ALL_SEGMENTATION_MODELS = {**SAM2_MODELS, **SAM3_MODELS}


def is_sam3_model(model_id: str | None) -> bool:
    return model_id is not None and model_id.startswith("sam3")


def is_sam2_model(model_id: str | None) -> bool:
    return model_id is not None and model_id.startswith("sam2")


def normalize_segmentation_model_id(model_id: str | None) -> str | None:
    if model_id is None:
        return None
    if model_id in ALL_SEGMENTATION_MODELS:
        return model_id
    return None


def sam2_download_url(spec: Sam2Spec) -> str:
    return f"{SAM2_DOWNLOAD_BASE}/{spec.checkpoint_file}"


def sam2_config_path(spec: Sam2Spec) -> Path:
    import sam2

    return Path(sam2.__file__).resolve().parent / "configs" / spec.config_relpath

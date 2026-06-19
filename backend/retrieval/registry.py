"""Priority-ordered source registry for SmartRetrievalPipeline."""

from __future__ import annotations

import logging
from pathlib import Path

from backend.config import (
    HF_MINING_DATASETS,
    MINING_ENABLE_FIFTYONE,
    MINING_ENABLE_OPENVERSE,
    MINING_LOCAL_DIRS,
)
from backend.retrieval.base import BaseImageDataset
from backend.retrieval.openverse_auth import openverse_credentials_configured
from backend.retrieval.sources.fiftyone_source import FiftyOneDataset
from backend.retrieval.sources.huggingface import HuggingFaceDataset
from backend.retrieval.sources.local_directory import LocalDirectoryDataset
from backend.retrieval.sources.openverse import OpenverseDataset
from backend.retrieval.sources.wikimedia import WikimediaCommonsDataset
from backend.services.mining_contact import mining_contact_configured

logger = logging.getLogger(__name__)


def build_default_sources(cache_dir: Path) -> list[BaseImageDataset]:
    """Build retrieval sources ordered from cheapest/most precise to broadest."""
    sources: list[BaseImageDataset] = []

    wikimedia = WikimediaCommonsDataset()
    if wikimedia.is_available():
        sources.append(wikimedia)

    if MINING_ENABLE_OPENVERSE:
        openverse = OpenverseDataset()
        if openverse.is_available():
            sources.append(openverse)

    for dataset_id in _configured_hf_datasets():
        hf_source = HuggingFaceDataset(dataset_id, cache_dir / "hf" / dataset_id)
        if hf_source.is_available():
            sources.append(hf_source)

    for root in _configured_local_dirs():
        local_source = LocalDirectoryDataset(root)
        if local_source.is_available():
            sources.append(local_source)

    if MINING_ENABLE_FIFTYONE:
        fiftyone_source = FiftyOneDataset()
        if fiftyone_source.is_available():
            sources.append(fiftyone_source)

    logger.info(
        "Retrieval registry enabled sources: %s",
        [source.name for source in sources] or "(none)",
    )
    return sources


def available_source_names() -> list[str]:
    return [source.name for source in build_default_sources(Path("."))]


def missing_sources_message() -> str:
    if not mining_contact_configured():
        return (
            "Web download requires your contact email for Wikimedia Commons. "
            "Enter it in Create dataset before downloading. Optional: "
            "MINING_LOCAL_DIRS, HF_MINING_DATASETS, or MINING_ENABLE_FIFTYONE."
        )
    if MINING_ENABLE_OPENVERSE and not openverse_credentials_configured():
        return (
            "Openverse is enabled but OAuth credentials are missing. Set "
            "OPENVERSE_CLIENT_ID and OPENVERSE_CLIENT_SECRET in .env, or set "
            "MINING_ENABLE_OPENVERSE=false to use Wikimedia only."
        )
    return (
        "No image sources available. Enter your Wikimedia contact email, or "
        "configure MINING_LOCAL_DIRS, HF_MINING_DATASETS, or MINING_ENABLE_FIFTYONE."
    )


def select_sources(
    cache_dir: Path,
    requested: list[str] | None = None,
) -> list[BaseImageDataset]:
    all_sources = build_default_sources(cache_dir)
    if not requested:
        return all_sources

    requested_set = {name.strip().lower() for name in requested if name.strip()}
    selected = [
        source
        for source in all_sources
        if source.name.lower() in requested_set
        or source.name.split(":", 1)[0].lower() in requested_set
    ]
    return selected


def _configured_hf_datasets() -> list[str]:
    if not HF_MINING_DATASETS:
        return []
    return [item.strip() for item in HF_MINING_DATASETS.split(",") if item.strip()]


def source_plan_message(sources: list[BaseImageDataset]) -> str:
    """Human-readable search order for UI progress."""
    labels = [source_display_label(source) for source in sources]
    if not labels:
        return "No image sources available"
    if len(labels) == 1:
        return f"Searching {labels[0]}..."
    if len(labels) == 2:
        return f"Searching {labels[0]}, then {labels[1]}..."
    middle = ", then ".join(labels[1:-1])
    return f"Searching {labels[0]}, then {middle}, then {labels[-1]}..."


def source_display_label(source: BaseImageDataset) -> str:
    """Human-readable label for UI and logs."""
    name = source.name
    static_labels = {
        "wikimedia": "Wikimedia Commons",
        "openverse": "Openverse (CC commercial)",
    }
    if name in static_labels:
        return static_labels[name]

    prefix, _, suffix = name.partition(":")
    if prefix == "local":
        return f"Local folder: {suffix or name}"
    if prefix == "huggingface":
        return f"Hugging Face: {suffix or name}"
    if prefix == "fiftyone":
        return f"FiftyOne: {suffix or name}"
    return name


def list_retrieval_sources_metadata() -> list[dict[str, str]]:
    import tempfile

    cache_dir = Path(tempfile.mkdtemp(prefix="autolabel_source_probe_"))
    return [
        {"id": source.name, "label": source_display_label(source)}
        for source in build_default_sources(cache_dir)
    ]


def _configured_local_dirs() -> list[Path]:
    if not MINING_LOCAL_DIRS:
        return []
    roots: list[Path] = []
    for chunk in MINING_LOCAL_DIRS.replace(";", ",").split(","):
        path = Path(chunk.strip())
        if path.is_dir():
            roots.append(path)
        elif chunk.strip():
            logger.warning("MINING_LOCAL_DIRS entry is not a directory: %s", chunk.strip())
    return roots

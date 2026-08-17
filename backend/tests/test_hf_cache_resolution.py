from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import torch

from backend.ai import model_catalog
from backend.ai.loaders import florence
from backend.ai.registry import FLORENCE_MODELS
from backend.retrieval import clip_scorer
from backend.services import pipeline_service


def _snapshot(
    cache_root: Path,
    repo_id: str,
    revision: str,
    *,
    config: str = '{"model_type": "test"}',
    weight_bytes: int = 1_000_000,
) -> Path:
    snapshot = (
        cache_root
        / f"models--{repo_id.replace('/', '--')}"
        / "snapshots"
        / revision
    )
    snapshot.mkdir(parents=True)
    (snapshot / "config.json").write_text(config, encoding="utf-8")
    (snapshot / "model.safetensors").write_bytes(b"x" * weight_bytes)
    return snapshot


def test_resolver_finds_complete_legacy_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release_cache = tmp_path / "release" / "hub"
    legacy_cache = tmp_path / "legacy" / "hub"
    repo_id = "example/model"
    _snapshot(release_cache, repo_id, "partial", weight_bytes=100)
    expected = _snapshot(legacy_cache, repo_id, "complete")
    monkeypatch.setattr(
        model_catalog,
        "_hf_cache_dirs",
        lambda: [release_cache, legacy_cache],
    )

    assert model_catalog.resolve_hf_snapshot(repo_id) == expected
    assert model_catalog._is_hf_model_cached(repo_id)
    assert model_catalog._hf_cache_size_bytes(repo_id) == sum(
        path.stat().st_size for path in expected.iterdir()
    )


def test_resolver_prefers_complete_release_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release_cache = tmp_path / "release" / "hub"
    legacy_cache = tmp_path / "legacy" / "hub"
    repo_id = "example/model"
    expected = _snapshot(release_cache, repo_id, "release")
    _snapshot(legacy_cache, repo_id, "legacy")
    monkeypatch.setattr(
        model_catalog,
        "_hf_cache_dirs",
        lambda: [release_cache, legacy_cache],
    )

    assert model_catalog.resolve_hf_snapshot(repo_id) == expected


@pytest.mark.parametrize(
    ("config", "weight_bytes"),
    [
        ("not-json", 1_000_000),
        ("{}", 1_000_000),
        ('{"model_type": "test"}', 999_999),
    ],
)
def test_resolver_rejects_partial_snapshots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: str,
    weight_bytes: int,
) -> None:
    cache_root = tmp_path / "hub"
    repo_id = "example/model"
    _snapshot(
        cache_root,
        repo_id,
        "partial",
        config=config,
        weight_bytes=weight_bytes,
    )
    monkeypatch.setattr(model_catalog, "_hf_cache_dirs", lambda: [cache_root])

    assert model_catalog.resolve_hf_snapshot(repo_id) is None
    assert not model_catalog._is_hf_model_cached(repo_id)
    assert model_catalog._hf_cache_size_bytes(repo_id) is None


def test_florence_loads_from_resolved_local_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = FLORENCE_MODELS["florence-2-base"]
    cache_root = tmp_path / "hub"
    snapshot = _snapshot(cache_root, spec.hf_model_id, "complete")
    processor_factory = Mock(return_value=object())
    loaded_model = Mock()
    loaded_model.to.return_value = loaded_model
    model_factory = Mock(return_value=loaded_model)
    monkeypatch.setattr(model_catalog, "_hf_cache_dirs", lambda: [cache_root])
    monkeypatch.setattr(model_catalog, "assert_model_installed", Mock())
    monkeypatch.setattr(florence.AutoProcessor, "from_pretrained", processor_factory)
    monkeypatch.setattr(
        florence.Florence2ForConditionalGeneration,
        "from_pretrained",
        model_factory,
    )

    handle = florence.FlorenceModelHandle(spec, "cpu", torch.float32)
    handle.load()

    processor_factory.assert_called_once_with(
        str(snapshot),
        local_files_only=True,
    )
    model_factory.assert_called_once_with(
        str(snapshot),
        torch_dtype=torch.float32,
        local_files_only=True,
    )


def test_clip_loads_from_resolved_local_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    processor_factory = Mock(return_value=object())
    loaded_model = Mock()
    model_factory = Mock(return_value=loaded_model)
    monkeypatch.setattr(clip_scorer, "assert_model_installed", Mock())
    monkeypatch.setattr(
        clip_scorer,
        "resolve_hf_snapshot",
        Mock(return_value=snapshot),
    )

    import transformers

    monkeypatch.setattr(
        transformers.CLIPProcessor,
        "from_pretrained",
        processor_factory,
    )
    monkeypatch.setattr(transformers.CLIPModel, "from_pretrained", model_factory)

    scorer = clip_scorer.ClipScorer(model_id="example/clip", device="cpu")
    scorer.ensure_loaded()

    processor_factory.assert_called_once_with(
        str(snapshot),
        local_files_only=True,
    )
    model_factory.assert_called_once_with(
        str(snapshot),
        local_files_only=True,
    )


def test_pipeline_preload_failure_stops_before_image_loop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    image_path = tmp_path / "image.jpg"
    image_path.touch()
    output_dir = tmp_path / "output"
    preload = Mock(side_effect=RuntimeError("weights are incomplete"))
    release = Mock()
    factory = SimpleNamespace(
        config=SimpleNamespace(
            segmentation_model=None,
            detection_model="florence-2-base",
        ),
        preload_labeling_models=preload,
        release_labeling_memory=release,
    )
    runner = Mock()
    monkeypatch.setattr(
        model_catalog,
        "assert_labeling_models_installed",
        Mock(),
    )
    monkeypatch.setitem(pipeline_service._PIPELINE_RUNNERS, "detection", runner)
    service = pipeline_service.PipelineService(factory)

    async def collect_events() -> list[dict[str, object]]:
        return [
            event
            async for event in service.run(
                {
                    "pipeline_mode": "detection",
                    "output_dir": str(output_dir),
                    "image_paths": [str(image_path)],
                    "classes": [{"id": 1, "name": "object"}],
                }
            )
        ]

    events = asyncio.run(collect_events())

    assert events == [
        {
            "type": "error",
            "message": (
                "Could not load required labeling models: weights are incomplete"
            ),
        }
    ]
    preload.assert_called_once_with("detection")
    release.assert_called_once_with()
    runner.assert_not_called()

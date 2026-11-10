from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import backend.retrieval.pipeline as pipeline_module
from backend.retrieval.clip_scorer import _clip_negative_variants, _normalized_embedding
from backend.retrieval.image_quality import difference_hash, normalize_to_jpeg
from backend.retrieval.pipeline import WebImagePipeline
from backend.retrieval.web.fetch import FetchError, sniff_image_type
from backend.retrieval.web.html_images import best_srcset_url, extract_page_images
from backend.retrieval.web.search import WebImageSearch, query_variants, rrf_merge
from backend.retrieval.web.urls import (
    ImageCandidate,
    dedup_key,
    is_stock_photo_url,
    looks_like_content_image,
)


def _candidate(url: str, **kwargs) -> ImageCandidate:
    return ImageCandidate(image_url=url, **kwargs)


def _photo(seed: int, size: tuple[int, int] = (320, 288)) -> Image.Image:
    rng = np.random.default_rng(seed)
    blocks = rng.integers(0, 256, size=(9, 10, 3), dtype=np.uint8)
    return Image.fromarray(blocks).resize(size, Image.NEAREST)


# --- URLs ---


def test_dedup_key_ignores_cdn_resize_params_and_cosmetic_differences() -> None:
    a = dedup_key("https://WWW.Example.com/photos/drone.jpg/?w=800&q=80&id=7")
    b = dedup_key("https://example.com/photos/drone.jpg?id=7&w=1600")
    assert a == b
    assert dedup_key("https://example.com/a.jpg?id=1") != dedup_key("https://example.com/a.jpg?id=2")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://cdn.example/photos/drone-flying.jpg", True),
        ("https://cdn.example/img/logo.png", False),
        ("https://cdn.example/assets/favicon.ico", False),
        ("https://cdn.example/icons/site-icon-32.png", False),
        ("https://cdn.example/anim.gif", False),
        ("https://cdn.example/vector.svg", False),
        ("data:image/png;base64,AAAA", False),
        ("https://cdn.example/photos/iconic-bridge.jpg", True),
    ],
)
def test_looks_like_content_image(url: str, expected: bool) -> None:
    assert looks_like_content_image(url) is expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://c8.alamy.com/comp/FB43C3/drone.jpg", True),
        ("https://thumbs.dreamstime.com/z/drone-100380026.jpg", True),
        ("https://st.depositphotos.com/1/2/i/450/stock-photo.jpg", True),
        ("https://as1.ftcdn.net/v2/jpg/01/drone.jpg", True),
        ("https://stock.adobe.com/images/drone/123", True),
        ("https://www.shutterstock.com/image-photo/drone-123", True),
        ("https://static.vecteezy.com/system/resources/previews/014/drone.jpg", True),
        ("https://images.pexels.com/photos/1/drone.jpeg", False),
        ("https://img.freepik.com/premium-photo/close-up-drone.jpg", False),
        ("https://notalamy.com/drone.jpg", False),
        (None, False),
    ],
)
def test_is_stock_photo_url(url: str | None, expected: bool) -> None:
    assert is_stock_photo_url(url) is expected
    if url and expected:
        assert not looks_like_content_image(url)


# --- HTML extraction ---


def test_best_srcset_url_picks_largest_candidate() -> None:
    assert best_srcset_url("a.jpg 320w, b.jpg 1280w, c.jpg 640w") == "b.jpg"
    assert best_srcset_url("a.jpg 1x, b.jpg 2x") == "b.jpg"
    assert best_srcset_url("https://cdn.example/x.jpg?a=1,2 800w") == "https://cdn.example/x.jpg?a=1,2"


def test_extract_page_images_skips_boilerplate_and_resolves_lazy_sources() -> None:
    html = """
    <html><head>
      <base href="https://site.example/blog/">
      <meta property="og:image" content="/media/hero.jpg">
    </head><body>
      <header><img src="/media/header-banner.jpg"></header>
      <nav><img src="/media/nav-photo.jpg"></nav>
      <div class="sidebar"><img src="/media/ad-photo.jpg"></div>
      <article>
        <img data-src="images/drone-1.jpg" src="placeholder.gif" alt="A drone">
        <img srcset="images/drone-2-small.jpg 400w, images/drone-2-large.jpg 1600w">
        <img src="images/tiny.jpg" width="40" height="40">
        <picture><source srcset="images/drone-3.webp 1x, images/drone-3@2x.webp 2x"></picture>
      </article>
      <img src="images/body-photo.jpg">
      <footer><img src="/media/footer.jpg"></footer>
    </body></html>
    """

    urls = [image.url for image in extract_page_images(html, "https://site.example/blog/post")]

    assert urls[0] == "https://site.example/media/hero.jpg"
    assert "https://site.example/blog/images/drone-1.jpg" in urls
    assert "https://site.example/blog/images/drone-2-large.jpg" in urls
    assert "https://site.example/blog/images/drone-3@2x.webp" in urls
    assert urls[-1] == "https://site.example/blog/images/body-photo.jpg"
    joined = " ".join(urls)
    for skipped in ("header-banner", "nav-photo", "ad-photo", "tiny", "footer", "placeholder"):
        assert skipped not in joined


# --- search ---


def test_query_variants_do_not_repeat_words_already_in_prompt() -> None:
    variants = query_variants("  red   drone photo ")
    assert variants[0] == "red drone photo"
    assert "red drone photo photo" not in variants
    assert len(variants) == len(set(variants))


def test_rrf_merge_ranks_consensus_first_and_dedups() -> None:
    lists = [
        [_candidate("https://a.example/1.jpg"), _candidate("https://a.example/2.jpg")],
        [_candidate("https://a.example/2.jpg?w=300"), _candidate("https://a.example/3.jpg")],
    ]
    merged = [c.image_url for c in rrf_merge(lists)]
    assert merged[0] == "https://a.example/2.jpg"
    assert len(merged) == 3


class _FakeEngine:
    name = "fake"

    def __init__(self, pages: dict[int, list[str]]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, *, offset: int) -> list[ImageCandidate]:
        self.calls.append((query, offset))
        return [
            _candidate(url, page_url=f"{url}.html", query=query, origin="search")
            for url in self.pages.get(offset, [])
        ]


def test_web_image_search_pages_variants_until_dry() -> None:
    engine = _FakeEngine({0: ["https://x.example/a.jpg", "https://x.example/b.jpg"]})
    search = WebImageSearch("drone", engine, max_pages=5)

    first = search.next_round()
    second = search.next_round()

    assert {c.image_url for c in first} == {"https://x.example/a.jpg", "https://x.example/b.jpg"}
    assert second == []
    assert search.exhausted
    assert {offset for _, offset in engine.calls} == {0, 35}


# --- bytes & quality ---


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"\xff\xd8\xff\xe0" + b"\0" * 12, "jpeg"),
        (b"\x89PNG\r\n\x1a\n" + b"\0" * 8, "png"),
        (b"RIFF\0\0\0\0WEBPVP8 " + b"\0" * 4, "webp"),
        (b"\0\0\0\x1cftypavif" + b"\0" * 4, "avif"),
        (b"<!DOCTYPE html><html>", None),
    ],
)
def test_sniff_image_type(head: bytes, expected: str | None) -> None:
    assert sniff_image_type(head) == expected


def test_normalize_to_jpeg_converts_and_enforces_min_side(tmp_path: Path) -> None:
    png = tmp_path / "in.download"
    image = _photo(1).convert("RGBA")
    image.save(png, "PNG")
    out = tmp_path / "out.jpg"

    assert normalize_to_jpeg(png, out, image_format="png", min_side=256)
    with Image.open(out) as saved:
        assert saved.format == "JPEG"

    small = tmp_path / "small.download"
    _photo(2, (200, 150)).save(small, "PNG")
    assert not normalize_to_jpeg(small, tmp_path / "small.jpg", image_format="png", min_side=256)


def test_clip_embedding_accepts_tensor_and_model_output() -> None:
    import torch
    from transformers.modeling_outputs import BaseModelOutputWithPooling

    raw = torch.tensor([[3.0, 4.0]])
    expected = torch.tensor([[0.6, 0.8]])
    assert torch.allclose(_normalized_embedding(raw), expected)
    wrapped = BaseModelOutputWithPooling(pooler_output=raw)
    assert torch.allclose(_normalized_embedding(wrapped), expected)


def test_clip_negatives_skip_concepts_named_in_prompt() -> None:
    negatives = _clip_negative_variants("company logo on a shirt")
    assert "a logo" not in negatives
    assert "a screenshot of a website" in negatives
    assert "a map" in _clip_negative_variants("drone")


# --- pipeline ---


def test_pipeline_dedups_numbers_and_writes_sidecars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images_dir = tmp_path / "images"
    images_dir.mkdir()
    _photo(99).save(images_dir / "0001.jpg", "JPEG")

    payloads = {
        "https://x.example/a.jpg": 10,
        "https://x.example/a-copy.jpg": 10,
        "https://x.example/existing.jpg": 99,
        "https://x.example/b.jpg": 11,
        "https://x.example/c.jpg": 12,
    }

    def fake_download(url: str, dest: Path, **kwargs) -> str:
        if url not in payloads:
            raise FetchError("not found")
        _photo(payloads[url]).save(dest, "JPEG", quality=95)
        return "jpeg"

    monkeypatch.setattr(pipeline_module, "download_image", fake_download)
    monkeypatch.setattr(pipeline_module, "fetch_page", lambda *a, **k: (_ for _ in ()).throw(FetchError("offline")))
    monkeypatch.setattr(pipeline_module, "allowed_by_robots", lambda *a, **k: True)

    engine = _FakeEngine({0: [*payloads, "https://x.example/missing.jpg"]})
    progress = []
    pipeline = WebImagePipeline(
        clip_scorer=None,
        cache_dir=tmp_path / "cache",
        images_dir=images_dir,
        image_index_offset=1,
        engine=engine,
        workers=1,
    )

    verified, scanned = pipeline.run("drone", 10, progress.append)

    assert [path.name for path in verified] == ["0002.jpg", "0003.jpg", "0004.jpg"]
    assert scanned == 5
    hashes = {difference_hash(path) for path in verified}
    assert len(hashes) == 3
    sidecar = json.loads((tmp_path / "sources" / "0002.source.json").read_text(encoding="utf-8"))
    assert not (images_dir / "0002.source.json").exists()
    assert sidecar["image_url"] == "https://x.example/a.jpg"
    assert sidecar["found_via"] == "search"
    assert [p.verified for p in progress] == sorted(p.verified for p in progress)
    assert not any((tmp_path / "cache").iterdir())


def test_pipeline_stops_when_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _FakeEngine({0: ["https://x.example/a.jpg"]})
    monkeypatch.setattr(pipeline_module, "download_image", lambda *a, **k: "jpeg")
    pipeline = WebImagePipeline(
        clip_scorer=None,
        cache_dir=tmp_path / "cache",
        images_dir=tmp_path,
        engine=engine,
    )
    verified, _ = pipeline.run("drone", 5, should_stop=lambda: True)
    assert verified == []

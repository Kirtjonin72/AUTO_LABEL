"""
Extract content images from an HTML page, modelled on Firecrawl's
``transform_html`` + ``extract_images``:

* boilerplate (header, footer, nav, sidebars, ads, cookie banners, share
  widgets...) is skipped before images are collected;
* each ``<img>``/``<picture>`` yields its largest ``srcset`` candidate, falling
  back to lazy-load attributes and then ``src``;
* ``og:image``/``twitter:image`` are kept as high-confidence candidates;
* URLs are resolved against ``<base href>`` and the final page URL.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin

from backend.retrieval.web.urls import dedup_key, looks_like_content_image

_SKIPPED_TAGS = frozenset(
    {
        "aside",
        "button",
        "footer",
        "form",
        "header",
        "iframe",
        "nav",
        "noscript",
        "script",
        "select",
        "style",
        "svg",
        "template",
    }
)

_BOILERPLATE_HINT = re.compile(
    r"(?:^|[\s_-])(?:nav|navbar|menu|header|footer|sidebar|breadcrumbs?|cookies?|consent|"
    r"advert|adverts|ads?|sponsor(?:ed)?|promo|newsletter|subscribe|social|share|sharing|"
    r"comments?|related|recommended|popup|modal|overlay|logo|widget)(?:$|[\s_-])",
    re.IGNORECASE,
)

_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

_LAZY_SRC_ATTRS = ("data-src", "data-lazy-src", "data-original", "data-url", "data-lazy")
_LAZY_SRCSET_ATTRS = ("data-srcset", "data-lazy-srcset")
_META_IMAGE_KEYS = frozenset(
    {
        "og:image",
        "og:image:url",
        "og:image:secure_url",
        "twitter:image",
        "twitter:image:src",
    }
)

# Commas inside CDN URLs (e.g. "w_300,c_fill") are not followed by whitespace
# or the start of a new URL, so they do not split a srcset candidate.
_SRCSET_SPLIT = re.compile(r",\s+|,(?=(?:https?:)?//|/)")

_MIN_DECLARED_SIDE = 100

PRIORITY_META = 3
PRIORITY_MAIN = 2
PRIORITY_BODY = 1


@dataclass(frozen=True)
class PageImage:
    url: str
    alt: str
    priority: int


def best_srcset_url(srcset: str) -> str | None:
    """Return the largest candidate of a ``srcset`` (``w`` or ``x`` descriptors)."""
    best_url: str | None = None
    best_size = -1.0
    for part in _SRCSET_SPLIT.split(srcset.strip()):
        bits = part.strip().split()
        if not bits:
            continue
        size = 1000.0
        if len(bits) > 1:
            descriptor = bits[-1].lower()
            try:
                if descriptor.endswith("w"):
                    size = float(descriptor[:-1])
                elif descriptor.endswith("x"):
                    size = float(descriptor[:-1]) * 1000.0
            except ValueError:
                pass
        if size > best_size:
            best_url, best_size = bits[0], size
    return best_url


def extract_page_images(html: str, page_url: str, *, limit: int = 50) -> list[PageImage]:
    """Content images of ``html``, best candidates first, de-duplicated."""
    parser = _ImageCollector()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        pass

    base = urljoin(page_url, parser.base_href) if parser.base_href else page_url
    seen: set[str] = set()
    images: list[PageImage] = []
    for raw_url, alt, priority in sorted(
        parser.found,
        key=lambda item: -item[2],
    ):
        url = urljoin(base, raw_url.strip())
        if not looks_like_content_image(url):
            continue
        key = dedup_key(url)
        if key in seen:
            continue
        seen.add(key)
        images.append(PageImage(url=url, alt=alt, priority=priority))
        if len(images) >= limit:
            break
    return images


class _ImageCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str, int]] = []
        self.base_href: str | None = None
        self._stack: list[tuple[str, bool, bool]] = []
        self._skip_depth = 0
        self._main_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): (value or "") for name, value in attrs}
        if tag == "base" and self.base_href is None and values.get("href"):
            self.base_href = values["href"]
        elif tag == "meta":
            self._collect_meta(values)
        elif tag == "link" and "image_src" in values.get("rel", "").lower():
            self._add(values.get("href"), "", PRIORITY_META)
        elif self._skip_depth == 0:
            if tag == "img":
                self._collect_img(values)
            elif tag == "source":
                self._collect_source(values)
            elif tag == "video" and values.get("poster"):
                self._add(values["poster"], "", self._body_priority())

        if tag in _VOID_TAGS:
            return
        skipped = tag in _SKIPPED_TAGS or self._is_boilerplate(values)
        main = tag in {"main", "article"} or values.get("role") == "main"
        self._stack.append((tag, skipped, main))
        self._skip_depth += skipped
        self._main_depth += main

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID_TAGS:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if not any(open_tag == tag for open_tag, _, _ in self._stack):
            return
        while self._stack:
            open_tag, skipped, main = self._stack.pop()
            self._skip_depth -= skipped
            self._main_depth -= main
            if open_tag == tag:
                return

    def _is_boilerplate(self, values: dict[str, str]) -> bool:
        if values.get("aria-hidden") == "true" or "hidden" in values:
            return True
        hint = f"{values.get('class', '')} {values.get('id', '')}"
        return _BOILERPLATE_HINT.search(hint) is not None

    def _body_priority(self) -> int:
        return PRIORITY_MAIN if self._main_depth > 0 else PRIORITY_BODY

    def _collect_meta(self, values: dict[str, str]) -> None:
        key = (values.get("property") or values.get("name") or "").lower()
        if key in _META_IMAGE_KEYS or values.get("itemprop", "").lower() == "image":
            self._add(values.get("content"), "", PRIORITY_META)

    def _collect_img(self, values: dict[str, str]) -> None:
        if _declared_too_small(values):
            return
        url = _first_srcset(values, ("srcset", *_LAZY_SRCSET_ATTRS))
        url = url or next((values[a] for a in _LAZY_SRC_ATTRS if values.get(a)), None)
        url = url or values.get("src")
        self._add(url, values.get("alt", ""), self._body_priority())

    def _collect_source(self, values: dict[str, str]) -> None:
        if "svg" in values.get("type", "").lower():
            return
        url = _first_srcset(values, ("srcset", *_LAZY_SRCSET_ATTRS))
        self._add(url, "", self._body_priority())

    def _add(self, url: str | None, alt: str, priority: int) -> None:
        if not url:
            return
        url = url.strip()
        if not url or url.startswith(("data:", "blob:", "javascript:")):
            return
        self.found.append((url, " ".join(alt.split()), priority))


def _first_srcset(values: dict[str, str], attrs: tuple[str, ...]) -> str | None:
    for attr in attrs:
        if values.get(attr):
            best = best_srcset_url(values[attr])
            if best:
                return best
    return None


def _declared_too_small(values: dict[str, str]) -> bool:
    sizes: list[int] = []
    for attr in ("width", "height"):
        raw = values.get(attr, "").strip().removesuffix("px")
        if raw.isdigit():
            sizes.append(int(raw))
    return bool(sizes) and min(sizes) < _MIN_DECLARED_SIDE

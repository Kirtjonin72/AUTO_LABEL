"""URL normalization and decoration filters for web image candidates."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit

# Query parameters CDNs use to resize or re-encode the same picture.
_RESIZE_PARAMS = frozenset(
    {
        "auto",
        "c",
        "crop",
        "cs",
        "dpr",
        "fit",
        "fm",
        "format",
        "h",
        "height",
        "ixid",
        "ixlib",
        "q",
        "quality",
        "resize",
        "s",
        "scale",
        "size",
        "sz",
        "w",
        "width",
    }
)

_NON_PHOTO_EXTENSIONS = (".svg", ".svgz", ".ico", ".gif", ".cur")

_DECORATION_PATTERN = re.compile(
    r"(?<![a-z])(?:favicons?|sprites?|logos?|icons?|avatars?|emojis?|spacer|pixel|"
    r"placeholder|badges?|blank|transparent|loader|loading|spinner|gravatar)(?![a-z])"
)

_TRACKING_HOSTS = (
    "doubleclick.net",
    "google-analytics.com",
    "googletagmanager.com",
    "facebook.com",
    "scorecardresearch.com",
    "pixel.",
    "analytics.",
)

# Stock agencies serve search engines watermarked previews; a watermark baked
# into training images teaches the labeler the wrong pattern.
_STOCK_PHOTO_DOMAINS = frozenset(
    {
        "123rf.com",
        "agefotostock.com",
        "alamy.com",
        "alamyimages.fr",
        "alamy.de",
        "alamy.es",
        "bigstockphoto.com",
        "canstockphoto.com",
        "colourbox.com",
        "crushpixel.com",
        "depositphotos.com",
        "dreamstime.com",
        "envato.com",
        "featurepics.com",
        "fotolia.com",
        "fotosearch.com",
        "ftcdn.net",
        "gettyimages.com",
        "gettyimages.es",
        "imago-images.com",
        "istockphoto.com",
        "lovepik.com",
        "masterfile.com",
        "megapixl.com",
        "mostphotos.com",
        "panthermedia.net",
        "pixta.jp",
        "pngtree.com",
        "pond5.com",
        "shutterstock.com",
        "stock.adobe.com",
        "stockphoto.com",
        "stocksy.com",
        "storyblocks.com",
        "superstock.com",
        "vecteezy.com",
        "vectorstock.com",
        "yayimages.com",
    }
)


@dataclass(frozen=True)
class ImageCandidate:
    """One image found on the web, with where it came from."""

    image_url: str
    page_url: str | None = None
    title: str = ""
    thumbnail_url: str | None = None
    origin: str = "search"
    query: str = ""


def dedup_key(url: str) -> str:
    """
    Identity of an image URL for de-duplication: scheme, ``www.``, port,
    fragment, trailing slash and CDN resize parameters are ignored.
    """
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = parts.path.rstrip("/") or "/"
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in _RESIZE_PARAMS
    )
    return f"{host}{path}?{urlencode(query)}" if query else f"{host}{path}"


def is_stock_photo_url(url: str | None) -> bool:
    """True for images or pages hosted by a stock agency (watermarked previews)."""
    if not url:
        return False
    host = (urlsplit(url.strip()).hostname or "").lower()
    labels = host.split(".")
    return any(".".join(labels[i:]) in _STOCK_PHOTO_DOMAINS for i in range(len(labels) - 1))


def looks_like_content_image(url: str) -> bool:
    """Reject icons, logos, sprites, tracking pixels and non-photo formats."""
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        return False
    host = parts.hostname.lower()
    if any(token in host for token in _TRACKING_HOSTS) or is_stock_photo_url(url):
        return False
    path = parts.path.lower()
    if path.endswith(_NON_PHOTO_EXTENSIONS):
        return False
    return _DECORATION_PATTERN.search(path) is None

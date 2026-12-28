"""Extract and cache a poster-frame color from an image URL."""

import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor, wait
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests
from django.conf import settings
from django.core.cache import cache
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)

FALLBACK_COLOR = "#242830"
SUCCESS_TTL = 60 * 60 * 24 * 30
FAILURE_TTL = 60 * 60
FETCH_TIMEOUT = 3
PREFETCH_TIMEOUT = 8
PREFETCH_WORKERS = 6
QUANTIZE_COLORS = 8
LETTERBOX_SHARE = 0.85
NEAR_BLACK = 18
NEAR_WHITE = 237
USER_AGENT = (
    "Mozilla/5.0 (compatible; Yamtrack/1.0; +https://github.com/FuzzyGrim/Yamtrack)"
)
RGB_CHANNELS = 3
EDGE_SAMPLE = 64


def cache_key(url):
    """Return the Django cache key for an image URL."""
    digest = sha256((url or "").encode("utf-8")).hexdigest()
    return f"dominant_color:{digest}"


def _is_near_black(rgb):
    return all(channel <= NEAR_BLACK for channel in rgb)


def _is_near_white(rgb):
    return all(channel >= NEAR_WHITE for channel in rgb)


def _is_letterbox(rgb):
    return _is_near_black(rgb) or _is_near_white(rgb)


def _hex_color(rgb):
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _rank_colors(pixels):
    """Return quantized colors ranked by frequency."""
    if not pixels:
        return [], 0
    sample = Image.new("RGB", (len(pixels), 1))
    sample.putdata(pixels)
    quantized = sample.quantize(
        colors=min(QUANTIZE_COLORS, max(len(set(pixels)), 1)),
        method=Image.Quantize.MEDIANCUT,
    )
    palette = quantized.getpalette() or []
    counts = quantized.getcolors() or []
    ranked = []
    total = 0
    for count, index in counts:
        offset = index * RGB_CHANNELS
        rgb = tuple(palette[offset : offset + RGB_CHANNELS])
        if len(rgb) < RGB_CHANNELS:
            continue
        ranked.append((count, rgb))
        total += count
    ranked.sort(key=lambda item: item[0], reverse=True)
    return ranked, total


def _pick_color(ranked, total, fallback_ranked=None):
    """Return a hex color, skipping thin letterbox fills when possible."""
    if not ranked or total == 0:
        if fallback_ranked:
            return _pick_color(*fallback_ranked)
        return FALLBACK_COLOR
    top_count, top_rgb = ranked[0]
    if _is_letterbox(top_rgb) and (top_count / total) < LETTERBOX_SHARE:
        for _count, rgb in ranked[1:]:
            if not _is_letterbox(rgb):
                return _hex_color(rgb)
        if fallback_ranked:
            return _pick_color(*fallback_ranked)
    return _hex_color(top_rgb)


def _edge_pixels(rgb_image):
    """Return the outer-ring pixels of a resized image."""
    width, height = rgb_image.size
    pixels = []
    for x in range(width):
        pixels.append(rgb_image.getpixel((x, 0)))
        if height > 1:
            pixels.append(rgb_image.getpixel((x, height - 1)))
    for y in range(1, height - 1):
        pixels.append(rgb_image.getpixel((0, y)))
        if width > 1:
            pixels.append(rgb_image.getpixel((width - 1, y)))
    return pixels


def color_from_image(image):
    """Return the poster-frame hex color, preferring the image edge."""
    rgb_image = image.convert("RGB").resize((EDGE_SAMPLE, EDGE_SAMPLE))
    ranked, total = _rank_colors(_edge_pixels(rgb_image))
    interior = list(rgb_image.getdata())
    fallback = _rank_colors(interior)
    return _pick_color(ranked, total, fallback)


def _local_path(url):
    """Return a readable local file path for ``url``, if one exists."""
    parsed = urlparse(url)
    candidates = []
    if parsed.scheme in {"", "file"}:
        raw = unquote(parsed.path or url)
        if raw:
            candidates.append(Path(raw))
            candidates.append(Path(settings.BASE_DIR) / raw.lstrip("/"))
    path_text = unquote(parsed.path or "")
    if "/media/" in path_text or "custom-posters" in path_text:
        relative = path_text.lstrip("/")
        candidates.append(Path(settings.BASE_DIR) / relative)
        media_root = getattr(settings, "MEDIA_ROOT", None)
        if media_root:
            stripped = relative.split("media/", 1)[-1]
            candidates.append(Path(media_root) / stripped)
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _running_tests():
    """Return True when Django's test runner is executing."""
    return len(sys.argv) > 1 and sys.argv[1] == "test"


def _load_image_bytes(url):
    """Return image bytes for a remote or local URL, or ``None``."""
    local = _local_path(url)
    if local is not None:
        return local.read_bytes()

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return None
    if _running_tests():
        return None

    deadline = time.monotonic() + FETCH_TIMEOUT
    with requests.get(
        url,
        timeout=FETCH_TIMEOUT,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        },
        stream=True,
    ) as response:
        response.raise_for_status()
        chunks = []
        for chunk in response.iter_content(chunk_size=65536):
            if time.monotonic() > deadline:
                return None
            if chunk:
                chunks.append(chunk)
        return b"".join(chunks)


def dominant_color(url):
    """Return a cached poster-frame hex color for ``url``."""
    if not url or url == settings.IMG_NONE:
        cache.set(cache_key(url or ""), FALLBACK_COLOR, SUCCESS_TTL)
        return FALLBACK_COLOR

    key = cache_key(url)
    cached = cache.get(key)
    if cached:
        return cached

    try:
        payload = _load_image_bytes(url)
        if not payload:
            cache.set(key, FALLBACK_COLOR, SUCCESS_TTL)
            return FALLBACK_COLOR
        with Image.open(BytesIO(payload)) as image:
            color = color_from_image(image)
    except (
        OSError,
        ValueError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        requests.RequestException,
    ):
        logger.debug("Could not extract a dominant color from %s", url)
        cache.set(key, FALLBACK_COLOR, FAILURE_TTL)
        return FALLBACK_COLOR

    cache.set(key, color, SUCCESS_TTL)
    return color


def prefetch_dominant_colors(urls, timeout=PREFETCH_TIMEOUT):
    """Warm the cache for uncached image URLs without blocking the page."""
    pending = []
    seen = set()
    for url in urls:
        if not url or url in seen:
            continue
        seen.add(url)
        if cache.get(cache_key(url)) is None:
            pending.append(url)
    if not pending:
        return

    pool = ThreadPoolExecutor(max_workers=PREFETCH_WORKERS)
    try:
        futures = {pool.submit(dominant_color, url): url for url in pending}
        _done, not_done = wait(futures, timeout=timeout)
        for future in not_done:
            future.cancel()
            url = futures[future]
            if cache.get(cache_key(url)) is None:
                cache.set(cache_key(url), FALLBACK_COLOR, FAILURE_TTL)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def attach_episode_colors(episodes):
    """Prefetch and attach ``dominant_color`` on each episode dict."""
    urls = [episode.get("image") for episode in episodes]
    prefetch_dominant_colors(urls)
    for episode in episodes:
        episode["dominant_color"] = dominant_color(episode.get("image"))
    return episodes


def attach_media_color(media):
    """Attach ``dominant_color`` on a media metadata dict."""
    if not isinstance(media, dict):
        return media
    if not media.get("dominant_color"):
        media["dominant_color"] = dominant_color(media.get("image"))
    return media

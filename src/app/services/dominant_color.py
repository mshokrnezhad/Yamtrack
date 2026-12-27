"""Extract and cache a dominant poster color from an image URL."""

import logging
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
USER_AGENT = "Yamtrack/1.0 (dominant-color)"
RGB_CHANNELS = 3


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


def color_from_image(image):
    """Return the dominant hex color of a Pillow image."""
    rgb_image = image.convert("RGB").resize((64, 64))
    quantized = rgb_image.quantize(
        colors=QUANTIZE_COLORS,
        method=Image.Quantize.MEDIANCUT,
    )
    palette = quantized.getpalette() or []
    counts = quantized.getcolors() or []
    if not counts:
        return FALLBACK_COLOR

    ranked = []
    total = 0
    for count, index in counts:
        offset = index * RGB_CHANNELS
        rgb = tuple(palette[offset : offset + RGB_CHANNELS])
        if len(rgb) < RGB_CHANNELS:
            continue
        ranked.append((count, rgb))
        total += count
    if not ranked or total == 0:
        return FALLBACK_COLOR

    ranked.sort(key=lambda item: item[0], reverse=True)
    top_count, top_rgb = ranked[0]
    if _is_letterbox(top_rgb) and (top_count / total) < LETTERBOX_SHARE:
        for _count, rgb in ranked[1:]:
            if not _is_letterbox(rgb):
                return _hex_color(rgb)
    return _hex_color(top_rgb)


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


def _load_image_bytes(url):
    """Return image bytes for a remote or local URL, or ``None``."""
    local = _local_path(url)
    if local is not None:
        return local.read_bytes()

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return None

    response = requests.get(
        url,
        timeout=FETCH_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    return response.content


def dominant_color(url):
    """Return a cached dominant hex color for ``url``."""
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

    with ThreadPoolExecutor(max_workers=PREFETCH_WORKERS) as pool:
        futures = {pool.submit(dominant_color, url): url for url in pending}
        _done, not_done = wait(futures, timeout=timeout)
        for future in not_done:
            future.cancel()
            url = futures[future]
            if cache.get(cache_key(url)) is None:
                cache.set(cache_key(url), FALLBACK_COLOR, FAILURE_TTL)


def attach_episode_colors(episodes):
    """Prefetch and attach ``dominant_color`` on each episode dict."""
    urls = [episode.get("image") for episode in episodes]
    prefetch_dominant_colors(urls)
    for episode in episodes:
        episode["dominant_color"] = dominant_color(episode.get("image"))
    return episodes

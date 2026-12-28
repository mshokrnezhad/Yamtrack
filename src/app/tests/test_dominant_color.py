"""Dominant color extraction, caching, and fallbacks."""

import threading
import time
from io import BytesIO
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase
from PIL import Image

from app.services.dominant_color import (
    FALLBACK_COLOR,
    cache_key,
    color_from_image,
    dominant_color,
    prefetch_dominant_colors,
)


def _png_bytes(color, size=(32, 32)):
    """Return PNG bytes filled with ``color``."""
    image = Image.new("RGB", size, color)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class DominantColorTests(SimpleTestCase):
    """Synthetic images, cache hits, and missing-image fallbacks."""

    def setUp(self):
        """Start each test with an empty cache."""
        cache.clear()

    def test_color_from_image_picks_the_fill(self):
        """A solid image reports that fill as the dominant color."""
        self.assertEqual(
            color_from_image(Image.new("RGB", (40, 40), (42, 59, 76))), "#2a3b4c"
        )
        self.assertEqual(
            color_from_image(Image.new("RGB", (40, 40), (200, 16, 16))), "#c81010"
        )

    def test_edge_color_wins_over_the_interior(self):
        """The poster frame uses the image edge, not a contrasting center."""
        image = Image.new("RGB", (64, 64), (20, 40, 90))
        for x in range(16, 48):
            for y in range(16, 48):
                image.putpixel((x, y), (220, 40, 40))
        self.assertEqual(color_from_image(image), "#14285a")

    def test_letterbox_edge_matches_the_border(self):
        """A black image edge is the frame color, even with different artwork."""
        image = Image.new("RGB", (64, 64), (0, 0, 0))
        for x in range(16, 48):
            for y in range(16, 48):
                image.putpixel((x, y), (30, 140, 70))
        self.assertEqual(color_from_image(image), "#000000")

    def test_dominant_color_caches_success(self):
        """A fetched image is cached under the URL key."""
        url = "https://example.com/poster.png"
        payload = _png_bytes((42, 59, 76))
        with patch(
            "app.services.dominant_color._load_image_bytes",
            return_value=payload,
        ) as loader:
            self.assertEqual(dominant_color(url), "#2a3b4c")
            self.assertEqual(dominant_color(url), "#2a3b4c")
        loader.assert_called_once_with(url)
        self.assertEqual(cache.get(cache_key(url)), "#2a3b4c")

    def test_missing_and_broken_images_use_fallback(self):
        """Missing and undecodable images cache the fallback color."""
        missing = "https://example.com/missing.png"
        broken = "https://example.com/broken.png"
        with patch(
            "app.services.dominant_color._load_image_bytes",
            return_value=None,
        ):
            self.assertEqual(dominant_color(missing), FALLBACK_COLOR)
        with patch(
            "app.services.dominant_color._load_image_bytes",
            return_value=b"not-an-image",
        ):
            self.assertEqual(dominant_color(broken), FALLBACK_COLOR)
        self.assertEqual(cache.get(cache_key(missing)), FALLBACK_COLOR)
        self.assertEqual(cache.get(cache_key(broken)), FALLBACK_COLOR)

    def test_decompression_bomb_uses_fallback(self):
        """A decompression-bomb image caches the fallback instead of raising."""
        url = "https://example.com/bomb.png"
        with (
            patch(
                "app.services.dominant_color._load_image_bytes",
                return_value=b"bomb",
            ),
            patch(
                "app.services.dominant_color.Image.open",
                side_effect=Image.DecompressionBombError,
            ),
        ):
            self.assertEqual(dominant_color(url), FALLBACK_COLOR)
        self.assertEqual(cache.get(cache_key(url)), FALLBACK_COLOR)

    def test_prefetch_timeout_does_not_wait_for_slow_downloads(self):
        """Prefetch returns after the timeout even if a download is unfinished."""
        release = threading.Event()

        def slow_download(_url):
            release.wait(timeout=2)
            return FALLBACK_COLOR

        started = time.monotonic()
        try:
            with patch(
                "app.services.dominant_color.dominant_color",
                side_effect=slow_download,
            ):
                prefetch_dominant_colors(
                    ["https://example.com/slow-poster.png"],
                    timeout=0.1,
                )
            self.assertLess(time.monotonic() - started, 0.8)
        finally:
            release.set()

"""Dominant color extraction, caching, and fallbacks."""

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

    def test_letterbox_yields_to_the_real_color(self):
        """A thin black border does not win over the artwork color."""
        image = Image.new("RGB", (64, 64), (0, 0, 0))
        for x in range(16, 48):
            for y in range(16, 48):
                image.putpixel((x, y), (30, 140, 70))
        self.assertEqual(color_from_image(image), "#1e8c46")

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

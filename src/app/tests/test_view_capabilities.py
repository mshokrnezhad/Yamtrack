from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from app.models import MediaTypes, Sources
from app.view_capabilities import (
    PODCAST_EPISODE,
    PODCAST_SEASON,
    VIEW_CAPABILITIES,
    get_capabilities,
)


class ViewCapabilityConfigTests(SimpleTestCase):
    """Central capability flags cover every media type."""

    def test_every_media_type_has_capabilities(self):
        """Each MediaTypes value maps to a view level and feature flags."""
        required = {
            "opens_as",
            "has_seasons",
            "has_episodes",
            "default_child_order",
            "has_episode_status_filter",
            "has_episode_stats",
            "episode_stats_kind",
            "has_rss_refresh",
            "has_castbox_links",
            "has_metadata_sync",
            "has_public_ratings",
            "has_personal_score",
            "has_letterboxd",
            "has_cast",
            "has_related",
            "has_repeats",
            "has_add_entry",
            "has_watch_providers",
            "has_obfuscate_unseen",
            "has_inline_tracking_form",
            "has_favorite_downloaded_flags",
            "has_year_filter",
            "has_progress",
            "has_last_watched",
            "has_episode_track_modal",
            "has_episode_complete",
            "has_episode_lists",
            "has_episode_history",
            "has_episode_settings",
            "poster_mode",
            "episode_tile_mode",
        }
        for media_type in MediaTypes.values:
            caps = get_capabilities(media_type)
            self.assertTrue(required.issubset(caps), media_type)
            self.assertIn(caps["opens_as"], {"work", "season", "item"})

        self.assertEqual(get_capabilities(MediaTypes.TV.value)["opens_as"], "work")
        self.assertEqual(
            get_capabilities(MediaTypes.PODCAST.value)["opens_as"],
            "work",
        )
        self.assertEqual(
            get_capabilities(MediaTypes.SEASON.value)["opens_as"],
            "season",
        )
        self.assertEqual(get_capabilities(MediaTypes.MOVIE.value)["opens_as"], "item")
        self.assertEqual(
            get_capabilities(MediaTypes.TV.value)["default_child_order"],
            "asc",
        )
        self.assertEqual(
            get_capabilities(MediaTypes.PODCAST.value)["default_child_order"],
            "desc",
        )
        self.assertEqual(
            get_capabilities(MediaTypes.TV.value)["episode_tile_mode"],
            "dominant_color_centered",
        )
        self.assertEqual(
            get_capabilities(MediaTypes.PODCAST.value)["episode_tile_mode"],
            "portrait_poster",
        )
        self.assertTrue(get_capabilities(PODCAST_SEASON)["has_episode_status_filter"])
        self.assertTrue(
            get_capabilities(MediaTypes.SEASON.value)["has_episode_status_filter"],
        )
        self.assertTrue(get_capabilities(MediaTypes.TV.value)["has_episode_stats"])
        self.assertEqual(
            get_capabilities(MediaTypes.TV.value)["episode_stats_kind"],
            "tv",
        )
        self.assertEqual(
            get_capabilities(MediaTypes.PODCAST.value)["episode_stats_kind"],
            "podcast",
        )
        self.assertTrue(get_capabilities(PODCAST_EPISODE)["has_inline_tracking_form"])
        self.assertEqual(set(VIEW_CAPABILITIES) >= set(MediaTypes.values), True)

    def test_duplicate_page_templates_are_gone(self):
        """Podcast-only and TV-only page templates are no longer shipped."""
        template_root = Path(settings.BASE_DIR) / "templates" / "app"
        removed = [
            "podcast_details.html",
            "media_details.html",
            "media_list.html",
            "dashboard_row.html",
            "components/podcast_seasons.html",
            "components/podcast_episodes.html",
            "components/podcast_episode_settings.html",
            "components/podcast_view_toggle.html",
            "components/tv_seasons.html",
            "components/tv_episodes.html",
        ]
        for name in removed:
            self.assertFalse((template_root / name).exists(), name)
        for name in (
            "views/section_list.html",
            "views/work_detail.html",
            "views/season_detail.html",
            "views/item_detail.html",
            "components/shared_seasons.html",
            "components/shared_episodes.html",
            "components/episode_actions.html",
            "components/detail_poster.html",
            "components/detail_sections.html",
            "components/media_card_actions.html",
            "components/score_strip.html",
        ):
            self.assertTrue((template_root / name).exists(), name)


class SharedItemViewTests(TestCase):
    """Movies, books, and games open the shared item page."""

    def setUp(self):
        """Log in a viewer."""
        self.user = get_user_model().objects.create_user(
            username="viewer",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="viewer", password="test-pass")  # noqa: S106

    def _details(self, media_type, source, media_id, title):
        return self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": source,
                    "media_type": media_type,
                    "media_id": media_id,
                    "title": title,
                },
            ),
        )

    @patch("app.providers.services.get_media_metadata")
    def test_movie_uses_item_detail(self, mock_get_metadata):
        """Movies open the shared final item view."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/movie.jpg",
            "synopsis": "A movie",
        }
        movie = self._details(
            MediaTypes.MOVIE.value,
            Sources.TMDB.value,
            "238",
            "test-movie",
        )
        self.assertEqual(movie.status_code, 200)
        self.assertTemplateUsed(movie, "app/views/item_detail.html")
        self.assertContains(movie, "aspect-2/3")

    @patch("app.providers.services.get_media_metadata")
    def test_book_and_game_use_item_detail(self, mock_get_metadata):
        """Book and game pages render the shared final item view."""
        mock_get_metadata.return_value = {
            "media_id": "1",
            "title": "Shared Item",
            "media_type": MediaTypes.BOOK.value,
            "source": Sources.HARDCOVER.value,
            "image": "http://example.com/book.jpg",
            "synopsis": "A book",
        }
        book = self._details(
            MediaTypes.BOOK.value,
            Sources.HARDCOVER.value,
            "1",
            "shared-item",
        )
        self.assertEqual(book.status_code, 200)
        self.assertTemplateUsed(book, "app/views/item_detail.html")
        self.assertContains(book, "aspect-2/3")
        self.assertContains(book, 'dir="ltr"')

        mock_get_metadata.return_value = {
            "media_id": "2",
            "title": "بازی",
            "media_type": MediaTypes.GAME.value,
            "source": Sources.IGDB.value,
            "image": "http://example.com/game.jpg",
            "synopsis": "توضیح فارسی",
        }
        game = self._details(
            MediaTypes.GAME.value,
            Sources.IGDB.value,
            "2",
            "bazi",
        )
        self.assertEqual(game.status_code, 200)
        self.assertTemplateUsed(game, "app/views/item_detail.html")
        self.assertContains(game, 'dir="rtl"')

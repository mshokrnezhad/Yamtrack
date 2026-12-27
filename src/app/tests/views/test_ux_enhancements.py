from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import (
    Item,
    MediaTypes,
    Podcast,
    PodcastEpisode,
    PodcastEpisodeStatus,
    PodcastMetadata,
    Sources,
    Status,
)


class UxEnhancementTests(TestCase):
    """Template coverage for the shared search, episode, and list UX."""

    def setUp(self):
        """Create a signed-in user plus a seasonal podcast and a movie list."""
        self.user = get_user_model().objects.create_user(
            username="ux-viewer",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="ux-viewer", password="test-pass")  # noqa: S106
        self.item = Item.objects.create(
            media_id="ux-cast",
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title="UX Show",
            image="http://example.com/ux.jpg",
        )
        PodcastMetadata.objects.create(
            item=self.item,
            rss_url="https://example.com/ux.xml",
        )
        Podcast.objects.create(
            item=self.item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        self.episode = PodcastEpisode.objects.create(
            item=self.item,
            title="First",
            guid="first",
            release_date=date(2024, 1, 1),
            season_number=1,
            episode_number=1,
        )
        self.second = PodcastEpisode.objects.create(
            item=self.item,
            title="Second",
            guid="second",
            release_date=date(2024, 2, 1),
            season_number=1,
            episode_number=2,
        )
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=self.second,
            status=Status.IN_PROGRESS.value,
            progress_percent=45,
        )
        self.detail_url = reverse(
            "media_details",
            args=[
                Sources.PODCAST.value,
                MediaTypes.PODCAST.value,
                self.item.media_id,
                "ux-show",
            ],
        )

    def test_search_hint_and_shortcut_script_are_in_base(self):
        """Desktop search exposes the / hint and the shared shortcut script."""
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, 'id="global-search"')
        self.assertContains(response, 'class="search-shortcut-hint"')
        self.assertContains(response, 'event.key !== "/"')
        self.assertContains(response, "searchInput.blur()")

    def test_podcast_season_page_has_filter_rail_and_progress(self):
        """Season episode pages keep a chip rail, status pills, and progress."""
        response = self.client.get(self.detail_url + "?season=1")
        self.assertContains(response, "episode-filter-rail")
        self.assertContains(response, "episode-status-pill")
        self.assertContains(response, "In progress · 45%")
        self.assertContains(response, 'class="episode-progress-bar"')
        self.assertContains(response, 'aria-valuenow="45"')

        home = self.client.get(self.detail_url)
        self.assertContains(home, "season-progress-bar")
        self.assertContains(home, "0 / 2")

        tiles = self.client.get(self.detail_url + "?view=tile")
        self.assertContains(tiles, "season-progress-bar")

    def test_empty_episode_filter_offers_show_all(self):
        """A filter with no matches keeps the rail and a reset link."""
        response = self.client.get(
            self.detail_url + "?season=1&episode_status=dropped",
        )
        self.assertContains(response, "No episodes match this filter.")
        self.assertContains(response, "Show all episodes")
        self.assertContains(response, "episode-filter-rail")
        self.assertContains(response, "season=1")

    def test_episode_page_has_progress_presets_and_bottom_nav(self):
        """Episode tracking keeps presets and a second prev/next bar."""
        response = self.client.get(
            self.detail_url + f"?season=1&episode={self.episode.id}",
        )
        self.assertContains(response, 'class="podcast-progress-presets"')
        self.assertContains(response, 'data-progress="25"')
        self.assertContains(response, 'data-progress="100"')
        self.assertContains(response, "episode-nav-bottom")
        self.assertContains(response, "← Prev")
        later = self.client.get(
            self.detail_url + f"?season=1&episode={self.second.id}",
        )
        self.assertContains(later, "Next →")
        self.assertContains(response, 'class="podcast-back detail-back" dir="ltr"')
        self.assertContains(response, "<bdi>")

    def test_refresh_rss_button_exposes_busy_label(self):
        """Refresh RSS can swap to a busy label without changing the POST."""
        response = self.client.get(self.detail_url)
        self.assertContains(response, "data-refresh-rss")
        self.assertContains(response, "Refreshing…")
        self.assertContains(response, "Refresh RSS")

    def test_filtered_library_empty_state_clears_filters(self):
        """A library filter with no matches offers a clear-filters link."""
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.COMIC.value])
            + "?status=Dropped",
        )
        self.assertContains(response, "Clear filters")
        self.assertContains(response, "status=All")

    @patch("app.services.dominant_color._load_image_bytes", return_value=None)
    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_tv_episode_page_has_bottom_prev_next(
        self,
        mock_process_episodes,
        mock_get_metadata,
        _mock_image,
    ):
        """TV episode pages keep top and bottom prev/next navigation."""
        mock_get_metadata.return_value = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "image": "http://example.com/image.jpg",
            "season/1": {
                "title": "Test TV Show",
                "season_title": "Season 1",
                "media_id": "1668",
                "media_type": MediaTypes.SEASON.value,
                "source": Sources.TMDB.value,
                "season_number": 1,
                "image": "http://example.com/season.jpg",
                "episodes": [],
            },
        }
        mock_process_episodes.return_value = [
            {
                "media_id": "1668",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.EPISODE.value,
                "season_number": 1,
                "episode_number": 1,
                "title": "Pilot",
                "air_date": "2023-01-01",
                "image": "http://example.com/e1.jpg",
                "overview": "First",
                "runtime": "22m",
                "history": [],
            },
            {
                "media_id": "1668",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.EPISODE.value,
                "season_number": 1,
                "episode_number": 2,
                "title": "Second",
                "air_date": "2023-01-08",
                "image": "http://example.com/e2.jpg",
                "overview": "Next",
                "runtime": "22m",
                "history": [],
            },
        ]
        response = self.client.get(
            reverse(
                "episode_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "title": "test-tv-show",
                    "season_number": 1,
                    "episode_number": 1,
                },
            ),
        )
        self.assertContains(response, "episode-nav-bottom")
        self.assertContains(response, "Next →")
        self.assertContains(response, "<bdi>Season 1</bdi>")

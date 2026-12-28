from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.episode_stats import (
    anime_counts,
    normalize_status_filter,
    podcast_counts_from_rows,
    tv_counts_from_episodes,
    tv_matches_filter,
)
from app.models import (
    TV,
    Episode,
    Item,
    MediaTypes,
    Podcast,
    PodcastEpisode,
    PodcastEpisodeStatus,
    PodcastMetadata,
    Season,
    Sources,
    Status,
)


class EpisodeStatsHelperTests(TestCase):
    """Counts include zeros and ignore unknown filter values."""

    def test_tv_counts_treat_history_as_watched(self):
        """A processed episode is watched only when it has history."""
        counts = tv_counts_from_episodes(
            [
                {"history": [object()]},
                {"history": []},
                {"history": []},
            ],
        )
        self.assertEqual(counts, {"watched": 1, "unwatched": 2, "total": 3})
        self.assertTrue(tv_matches_filter({"watched": True}, "watched"))
        self.assertTrue(tv_matches_filter({"history": []}, "unwatched"))
        self.assertEqual(normalize_status_filter("dropped", "tv"), "all")

    def test_podcast_row_counts_include_unstarted_zero(self):
        """Podcast season stats keep a zero unstarted count."""
        counts = podcast_counts_from_rows(
            [
                {"status": Status.COMPLETED.value},
                {"status": Status.IN_PROGRESS.value},
            ],
        )
        self.assertEqual(counts["completed"], 1)
        self.assertEqual(counts["in_progress"], 1)
        self.assertEqual(counts["unstarted"], 0)
        self.assertEqual(counts["total"], 2)

    def test_anime_counts_use_tracked_progress(self):
        """Anime uses the tracked episode progress against the catalog total."""
        counts = anime_counts({"max_progress": 12}, None)
        self.assertEqual(counts, {"watched": 0, "unwatched": 12, "total": 12})


class EpisodeStatsPageTests(TestCase):
    """TV and podcast detail pages share the compact stats strip and filter."""

    def setUp(self):
        """Log in a viewer and create a seasonal podcast."""
        self.user = get_user_model().objects.create_user(
            username="stats-viewer",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="stats-viewer", password="test-pass")  # noqa: S106
        self.podcast_item = Item.objects.create(
            media_id="stats-cast",
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title="Stats Show",
            image="http://example.com/stats.jpg",
        )
        PodcastMetadata.objects.create(item=self.podcast_item)
        Podcast.objects.create(
            item=self.podcast_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        self.podcast_episode = PodcastEpisode.objects.create(
            item=self.podcast_item,
            title="Pilot",
            guid="pilot",
            season_number=1,
            episode_number=1,
        )
        PodcastEpisode.objects.create(
            item=self.podcast_item,
            title="Second",
            guid="second",
            season_number=1,
            episode_number=2,
        )
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=self.podcast_episode,
            status=Status.COMPLETED.value,
            progress_percent=100,
        )
        self.podcast_url = reverse(
            "media_details",
            args=[
                Sources.PODCAST.value,
                MediaTypes.PODCAST.value,
                self.podcast_item.media_id,
                "stats-show",
            ],
        )

    def _tv_metadata(self):
        return {
            "media_id": "1668",
            "title": "Test TV Show",
            "media_type": MediaTypes.TV.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/show.jpg",
            "synopsis": "A show",
            "max_progress": 16,
            "details": {"seasons": 1, "episodes": 16},
            "related": {
                "seasons": [
                    {
                        "media_id": "1668",
                        "title": "Test TV Show",
                        "season_title": "Season 1",
                        "season_number": 1,
                        "media_type": MediaTypes.SEASON.value,
                        "source": Sources.TMDB.value,
                        "image": "http://example.com/s1.jpg",
                        "max_progress": 16,
                    },
                ],
            },
        }

    def _season_metadata(self):
        return {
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
                "max_progress": 2,
                "episodes": [],
            },
        }

    def _processed_episodes(self, *, watched_first=False):
        history = [object()] if watched_first else []
        return [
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
                "history": history,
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

    def test_podcast_stats_sit_under_score_strip_and_ignore_filters(self):
        """Podcast stats stay on the full episode set under the score strip."""
        home = self.client.get(self.podcast_url)
        html = home.content.decode()
        self.assertIn('id="episode-stats"', html)
        self.assertNotIn('class="podcast-stats', html)
        self.assertLess(
            html.index('id="score-strip"'),
            html.index('id="episode-stats"'),
        )
        self.assertContains(home, "Completed")
        self.assertContains(home, "Unstarted")
        self.assertEqual(home.context["episode_progress"]["completed"], 1)
        self.assertEqual(home.context["episode_progress"]["unstarted"], 1)
        self.assertEqual(home.context["episode_progress"]["total"], 2)
        self.assertNotContains(home, 'id="episode-status-filter"')

        season = self.client.get(
            self.podcast_url + "?season=1&episode_status=Completed&view=tile&order=asc",
        )
        self.assertContains(season, 'id="episode-status-filter"')
        self.assertEqual(season.context["episode_status"], Status.COMPLETED.value)
        self.assertContains(season, "Pilot")
        self.assertNotContains(season, "Second")
        self.assertEqual(season.context["episode_progress"]["total"], 2)
        self.assertEqual(season.context["episode_progress"]["completed"], 1)
        self.assertContains(season, "view=tile")
        self.assertContains(season, "order=asc")
        self.assertContains(season, "episode_status=Completed")

        tiles = self.client.get(self.podcast_url + "?season=1&view=tile")
        self.assertContains(tiles, "shared-episode-tiles")
        self.assertContains(tiles, 'id="episode-status-filter"')

    @patch("app.providers.services.get_media_metadata")
    def test_tv_work_stats_count_series_without_extra_episode_fetch(
        self,
        mock_metadata,
    ):
        """TV show pages use catalog totals and tracked episode rows."""
        metadata = self._tv_metadata()
        metadata["season/1"] = {
            "episodes": [{"episode_number": n} for n in range(1, 17)],
        }
        mock_metadata.return_value = metadata
        season_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Test TV Show",
            image="http://example.com/s1.jpg",
            season_number=1,
        )
        season = Season.objects.create(
            item=season_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        episode_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.EPISODE.value,
            title="Test TV Show",
            image="http://example.com/e1.jpg",
            season_number=1,
            episode_number=1,
        )
        Episode.objects.create(
            item=episode_item,
            related_season=season,
            end_date=datetime(2023, 6, 1, 0, 0, tzinfo=UTC),
        )
        TV.objects.get(user=self.user, item__media_id="1668")

        url = reverse(
            "media_details",
            kwargs={
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.TV.value,
                "media_id": "1668",
                "title": "test-tv-show",
            },
        )
        response = self.client.get(url)
        html = response.content.decode()
        self.assertIn('id="episode-stats"', html)
        self.assertLess(
            html.index('id="score-strip"'),
            html.index('id="episode-stats"'),
        )
        self.assertContains(response, "Watched")
        self.assertContains(response, "Unwatched")
        self.assertEqual(response.context["episode_progress"]["watched"], 1)
        self.assertEqual(response.context["episode_progress"]["unwatched"], 15)
        self.assertEqual(response.context["episode_progress"]["total"], 16)
        self.assertNotContains(response, 'id="episode-status-filter"')
        self.assertNotContains(response, 'class="personal-status-count"')
        self.assertNotContains(response, 'class="podcast-stats')
        mock_metadata.assert_called()

    @patch("app.services.dominant_color._load_image_bytes", return_value=None)
    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_tv_season_filter_and_stats(
        self,
        mock_process_episodes,
        mock_get_metadata,
        _mock_image,
    ):
        """TV seasons filter watched state and keep stats on the full list."""
        mock_get_metadata.return_value = self._season_metadata()
        mock_process_episodes.return_value = self._processed_episodes(
            watched_first=True,
        )
        url = reverse(
            "season_details",
            kwargs={
                "source": Sources.TMDB.value,
                "media_id": "1668",
                "title": "test-tv-show",
                "season_number": 1,
            },
        )

        default = self.client.get(url)
        self.assertContains(default, 'id="episode-stats"')
        self.assertContains(default, 'id="episode-status-filter"')
        self.assertContains(default, "Watched")
        self.assertContains(default, "Unwatched")
        self.assertEqual(default.context["episode_progress"]["watched"], 1)
        self.assertEqual(default.context["episode_progress"]["unwatched"], 1)
        self.assertEqual(default.context["episode_progress"]["total"], 2)
        self.assertNotContains(default, 'class="personal-status-count"')
        self.assertContains(default, "Pilot")
        self.assertContains(default, "Second")

        watched = self.client.get(
            url + "?episode_status=watched&episodes_view=tile&episodes_order=desc",
        )
        self.assertContains(watched, "Pilot")
        self.assertNotContains(watched, "Second")
        self.assertEqual(watched.context["episode_status"], "watched")
        self.assertContains(watched, "episodes_view=tile")
        self.assertContains(watched, "episodes_order=desc")
        self.assertContains(watched, "episode_status=watched")
        self.assertEqual(watched.context["episode_progress"]["total"], 2)
        self.assertContains(watched, "shared-episode-tiles")

        unwatched = self.client.get(url + "?episode_status=unwatched")
        self.assertContains(unwatched, "Second")
        self.assertNotContains(unwatched, ">Pilot<")

        mock_process_episodes.return_value = self._processed_episodes(
            watched_first=False,
        )
        empty = self.client.get(url + "?episode_status=watched")
        self.assertContains(empty, "No episodes match this filter.")
        self.assertContains(empty, "Show all episodes")
        self.assertEqual(empty.context["episode_progress"]["watched"], 0)
        self.assertEqual(empty.context["episode_progress"]["unwatched"], 2)

    @patch("app.services.dominant_color._load_image_bytes", return_value=None)
    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_watched_and_completed_pills_share_compact_status_style(
        self,
        mock_process_episodes,
        mock_get_metadata,
        _mock_image,
    ):
        """TV Watched pills use the same compact fill as podcast Completed pills."""
        css = (Path(settings.BASE_DIR) / "static" / "css" / "theme.css").read_text()
        shared_fill = (
            ".episode-status-completed,\n"
            ".episode-status-watched {\n"
            "  background: var(--signal);\n"
            "}"
        )
        self.assertIn(shared_fill, css)

        mock_get_metadata.return_value = self._season_metadata()
        mock_process_episodes.return_value = self._processed_episodes(
            watched_first=True,
        )
        tv_url = reverse(
            "season_details",
            kwargs={
                "source": Sources.TMDB.value,
                "media_id": "1668",
                "title": "test-tv-show",
                "season_number": 1,
            },
        )
        tv_list = self.client.get(tv_url)
        tv_tiles = self.client.get(tv_url + "?episodes_view=tile")
        self.assertContains(tv_list, "episode-status-watched")
        self.assertContains(tv_tiles, "episode-status-watched")
        self.assertContains(tv_list, "Watched")
        self.assertContains(tv_tiles, "Watched")

        podcast_list = self.client.get(self.podcast_url + "?season=1")
        podcast_tiles = self.client.get(self.podcast_url + "?season=1&view=tile")
        self.assertContains(podcast_list, "episode-status-completed")
        self.assertContains(podcast_tiles, "episode-status-completed")
        self.assertContains(podcast_list, "Completed")
        self.assertContains(podcast_tiles, "Completed")

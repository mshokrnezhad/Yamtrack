from datetime import date
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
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
from lists.models import CustomList


class PodcastViewTests(TestCase):
    """Podcast detail page, episode updates, RSS refresh, and manual create."""

    def setUp(self):
        """Create a podcast with metadata, an episode, and a Favorites list."""
        self.user = get_user_model().objects.create_user(
            username="viewer",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="viewer", password="test-pass")  # noqa: S106
        self.item = Item.objects.create(
            media_id="detail-1",
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title="Detail Show",
            image="http://example.com/a.jpg",
        )
        PodcastMetadata.objects.create(
            item=self.item,
            author="Host",
            language="en",
            description="About the show",
            rss_url="https://example.com/feed.xml",
            castbox_url="https://castbox.fm/channel/id1",
            castbox_channel_ids=[
                {"id": "1", "url": "https://castbox.fm/channel/id1"},
                {"id": "2", "url": "https://castbox.fm/channel/id2"},
            ],
        )
        self.podcast = Podcast.objects.create(
            item=self.item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
            notes="Show notes",
            score=7,
        )
        self.episode = PodcastEpisode.objects.create(
            item=self.item,
            title="Pilot",
            guid="pilot",
            release_date=date(2024, 1, 1),
            season_number=1,
            episode_number=1,
        )
        favorites = CustomList.objects.create(name="Favorites", owner=self.user)
        favorites.items.add(self.item)
        self.detail_url = reverse(
            "media_details",
            args=[
                Sources.PODCAST.value,
                MediaTypes.PODCAST.value,
                self.item.media_id,
                "detail-show",
            ],
        )

    def test_detail_page_shows_metadata_stats_and_season(self):
        """The podcast page shows local metadata, Castbox links, and seasons."""
        url = reverse(
            "media_details",
            args=[
                Sources.PODCAST.value,
                MediaTypes.PODCAST.value,
                self.item.media_id,
                "detail-show",
            ],
        )
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/views/work_detail.html")
        self.assertContains(response, "Detail Show")
        self.assertContains(response, "Host")
        self.assertContains(response, "https://example.com/feed.xml")
        self.assertContains(response, "https://castbox.fm/channel/id1")
        self.assertContains(response, "https://castbox.fm/channel/id2")
        self.assertContains(response, "Author")
        self.assertContains(response, "RSS")
        self.assertContains(response, "Castbox")
        self.assertContains(response, "detail-sidebar-url")
        self.assertContains(response, "Refresh RSS")
        self.assertContains(response, "podcast-title-refresh")
        self.assertContains(response, 'class="detail-status-menu')
        self.assertContains(response, 'data-status="Completed"')
        self.assertNotContains(response, 'class="podcast-refresh"')
        self.assertContains(response, "Season 1")
        self.assertNotContains(response, "Pilot")
        self.assertContains(response, "Favorites")
        self.assertContains(response, "detail-hero-card")
        self.assertContains(response, "detail-content-card")
        self.assertNotContains(response, "podcast-source-links")
        self.assertContains(response, "aspect-2/3")
        self.assertContains(response, "media-poster-contain")
        season = self.client.get(url + "?season=1")
        self.assertContains(season, "Pilot")
        self.assertContains(season, "Unstarted")
        self.assertContains(season, "episode-list-toolbar")
        self.assertContains(season, 'class="podcast-back detail-back" dir="ltr"')
        self.assertContains(season, "← Back to")
        self.assertContains(season, "<bdi>Detail Show</bdi>")
        self.assertTemplateUsed(season, "app/views/season_detail.html")
        season_html = season.content.decode()
        self.assertRegex(
            season_html,
            r'<h1 class="detail-title"[^>]*>\s*Season 1\s*</h1>',
        )
        self.assertContains(season, 'class="episode-list-heading"')
        self.assertContains(season, "Episodes")
        self.assertNotContains(season, "podcast-season-heading")

    def test_persian_header_marks_detail_block_rtl(self):
        """Persian titles keep the header, synopsis, and Read more in one RTL block."""
        self.item.title = "شب‌های روشن"
        self.item.save(update_fields=["title"])
        metadata = self.item.podcast_metadata
        metadata.description = "خلاصه‌ای از پادکست برای آزمون جهت متن."
        metadata.save(update_fields=["description"])

        response = self.client.get(self.detail_url)
        self.assertContains(response, 'class="detail-top detail-hero-card is-rtl"')
        self.assertContains(response, 'class="detail-hero-body is-rtl"')
        self.assertContains(response, 'class="detail-synopsis-wrap is-rtl"')
        self.assertContains(response, 'dir="rtl"')

        season = self.client.get(self.detail_url + "?season=1")
        self.assertContains(season, 'class="detail-top detail-hero-card is-rtl"')
        episode = self.client.get(
            self.detail_url + f"?season=1&episode={self.episode.id}",
        )
        self.assertContains(episode, 'class="detail-top detail-hero-card is-rtl"')

    def test_episode_update_changes_progress_without_completing(self):
        """Saving completed episodes updates progress and keeps In progress."""
        second = PodcastEpisode.objects.create(
            item=self.item,
            title="Second",
            guid="second",
        )
        for episode in (self.episode, second):
            response = self.client.post(
                reverse("podcast_episode_save", args=[episode.id]),
                {
                    "status": Status.COMPLETED.value,
                    "progress_percent": 100,
                    "score": 8,
                    "notes": "liked",
                    "is_favorite": "on",
                    "next": "/",
                },
            )
            self.assertEqual(response.status_code, 302)
        self.podcast.refresh_from_db()
        self.assertEqual(self.podcast.progress, 2)
        self.assertEqual(self.podcast.status, Status.IN_PROGRESS.value)
        tracking = PodcastEpisodeStatus.objects.get(episode=self.episode)
        self.assertEqual(tracking.score, 8)
        self.assertEqual(tracking.notes, "liked")
        self.assertTrue(tracking.is_favorite)

    def test_status_filter_unstarted(self):
        """The Unstarted filter hides episodes that already have a status."""
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=self.episode,
            status=Status.COMPLETED.value,
            progress_percent=100,
        )
        PodcastEpisode.objects.create(
            item=self.item,
            title="Later",
            guid="later",
            season_number=1,
        )
        url = reverse(
            "media_details",
            args=[
                Sources.PODCAST.value,
                MediaTypes.PODCAST.value,
                self.item.media_id,
                "detail-show",
            ],
        )
        response = self.client.get(url + "?season=1&episode_status=unstarted")
        self.assertContains(response, "Later")
        self.assertNotContains(response, "Pilot")

    def test_quick_status_change_keeps_podcast_fields(self):
        """The shared status dropdown updates a tracked podcast."""
        response = self.client.post(
            reverse(
                "update_media_status",
                args=[MediaTypes.PODCAST.value, self.podcast.id],
            ),
            {"status": Status.PAUSED.value, "next": self.detail_url},
        )
        self.assertEqual(response.status_code, 302)
        self.podcast.refresh_from_db()
        self.assertEqual(self.podcast.status, Status.PAUSED.value)
        self.assertEqual(self.podcast.score, 7)
        self.assertEqual(self.podcast.notes, "Show notes")

    @patch("app.views.refresh_podcast_rss")
    def test_rss_refresh_post(self, refresh):
        """POST Refresh RSS calls the refresh service."""
        refresh.return_value = {"created": 1, "updated": 0, "kept": 0}
        response = self.client.post(
            reverse(
                "podcast_rss_refresh",
                args=[Sources.PODCAST.value, self.item.media_id],
            ),
            {"next": "/"},
        )
        self.assertEqual(response.status_code, 302)
        refresh.assert_called_once()

    def test_manual_create_accepts_release_date(self):
        """Manual podcasts store an optional release date."""
        response = self.client.post(
            reverse("create_entry"),
            {
                "media_type": MediaTypes.PODCAST.value,
                "title": "Manual Cast",
                "image": "http://example.com/m.jpg",
                "release_date": "2020-05-06",
                "status": Status.PLANNING.value,
                "progress": 0,
                "source": Sources.PODCAST.value,
                "media_id": "unused",
            },
        )
        self.assertEqual(response.status_code, 302)
        item = Item.objects.get(title="Manual Cast")
        self.assertEqual(item.media_type, MediaTypes.PODCAST.value)
        self.assertEqual(item.source, Sources.PODCAST.value)
        self.assertEqual(str(item.release_date), "2020-05-06")
        self.assertTrue(Podcast.objects.filter(item=item, user=self.user).exists())
        self.assertTrue(PodcastMetadata.objects.filter(item=item).exists())

    def test_local_search_does_not_need_network(self):
        """Podcast search reads local items."""
        response = self.client.get(
            reverse("search"),
            {"media_type": MediaTypes.PODCAST.value, "q": "Detail"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Detail Show")

    def test_seasons_and_episodes_are_newest_first(self):
        """Seasons and episodes list newest first, with undated episodes last."""
        PodcastEpisode.objects.create(
            item=self.item,
            title="Old season",
            guid="old",
            release_date=date(2023, 1, 1),
            season_number=1,
            episode_number=2,
        )
        PodcastEpisode.objects.create(
            item=self.item,
            title="New season",
            guid="new",
            release_date=date(2025, 1, 1),
            season_number=3,
            episode_number=1,
        )
        PodcastEpisode.objects.create(
            item=self.item,
            title="Loose",
            guid="loose",
            release_date=date(2024, 6, 1),
        )
        PodcastEpisode.objects.create(
            item=self.item,
            title="Undated",
            guid="undated",
            season_number=3,
            episode_number=9,
        )
        seasons = self.client.get(self.detail_url)
        content = seasons.content.decode()
        self.assertLess(content.index("Season 3"), content.index("Season 1"))
        self.assertLess(content.index("Season 1"), content.index("Other episodes"))
        season = self.client.get(self.detail_url + "?season=3")
        season_html = season.content.decode()
        self.assertLess(season_html.index("New season"), season_html.index("Undated"))
        self.assertNotContains(season, "Old season")

    def test_season_episode_settings_navigation(self):
        """Seasonal podcasts go seasons, then episodes, then settings."""
        loose = PodcastEpisode.objects.create(
            item=self.item,
            title="Bonus",
            guid="bonus",
            duration_seconds=90,
            link="https://example.com/bonus",
            description="Extra episode",
        )
        home = self.client.get(self.detail_url)
        self.assertContains(home, "Season 1")
        self.assertContains(home, "Other episodes")
        self.assertNotContains(home, "Save episode")
        other = self.client.get(self.detail_url + "?season=other")
        self.assertContains(other, "Bonus")
        self.assertContains(other, 'dir="ltr"')
        self.assertContains(other, "<bdi>Detail Show</bdi>")
        self.assertTemplateUsed(other, "app/views/season_detail.html")
        self.assertRegex(
            other.content.decode(),
            r'<h1 class="detail-title"[^>]*>\s*Other episodes\s*</h1>',
        )
        self.assertNotContains(other, "podcast-season-heading")
        settings = self.client.get(
            self.detail_url + f"?season=other&episode={loose.id}",
        )
        self.assertContains(settings, "Bonus")
        self.assertContains(settings, "1m 30s")
        self.assertContains(settings, "https://example.com/bonus")
        self.assertContains(settings, "Extra episode")
        self.assertContains(settings, "Save episode")
        self.assertContains(settings, "Episode links")
        self.assertContains(settings, 'class="podcast-back detail-back" dir="ltr"')
        self.assertContains(settings, "<bdi>Other episodes</bdi>")
        settings_html = settings.content.decode()
        self.assertEqual(settings_html.count("1m 30s"), 1)
        self.assertLess(
            settings_html.index("Save episode"),
            settings_html.index("Episode links"),
        )
        self.assertTemplateUsed(settings, "app/views/item_detail.html")
        self.assertContains(settings, 'name="progress_percent"')
        self.assertContains(settings, 'name="score"')
        self.assertContains(settings, 'name="notes"')
        self.assertContains(settings, 'name="is_favorite"')
        self.assertContains(settings, 'name="is_downloaded"')

    def test_flat_podcast_opens_episodes_without_seasons(self):
        """Podcasts without seasons show episodes directly."""
        item = Item.objects.create(
            media_id="flat-1",
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title="Flat Show",
            image="http://example.com/f.jpg",
        )
        Podcast.objects.create(
            item=item,
            user=self.user,
            status=Status.PLANNING.value,
        )
        episode = PodcastEpisode.objects.create(
            item=item,
            title="Only episode",
            guid="only",
            release_date=date(2024, 2, 2),
        )
        url = reverse(
            "media_details",
            args=[
                Sources.PODCAST.value,
                MediaTypes.PODCAST.value,
                item.media_id,
                "flat-show",
            ],
        )
        response = self.client.get(url)
        self.assertContains(response, "Only episode")
        self.assertNotContains(response, "Season ")
        self.assertNotContains(response, "All seasons")
        settings = self.client.get(url + f"?episode={episode.id}")
        self.assertContains(settings, "Save episode")
        self.assertContains(settings, "<bdi>Episodes</bdi>")
        self.assertTemplateUsed(settings, "app/views/item_detail.html")

    def test_list_and_tile_views_for_seasons_and_episodes(self):
        """List is the default, and Tile keeps portrait posters."""
        home = self.client.get(self.detail_url)
        self.assertContains(home, "shared-season-list")
        self.assertContains(home, "view=tile")
        self.assertContains(home, 'aria-label="Oldest first"')
        self.assertContains(home, 'title="Newest first"')
        self.assertContains(home, ">Old</a>")
        self.assertContains(home, ">New</a>")
        self.assertNotContains(home, ">Oldest first</a>")
        css = (Path(settings.BASE_DIR) / "static" / "css" / "theme.css").read_text()
        self.assertIn(".podcast-view-toggle .podcast-filter {", css)
        self.assertIn("aspect-ratio: 1 / 1;", css)
        self.assertIn("flex: 0 0 44px;", css)
        tiles = self.client.get(self.detail_url + "?view=tile")
        self.assertContains(tiles, "shared-season-tiles")
        self.assertContains(tiles, "season-tile")
        self.assertContains(tiles, "h-full")
        self.assertContains(tiles, "episode-tile-status")
        self.assertContains(tiles, "aspect-2/3")
        episodes = self.client.get(self.detail_url + "?season=1&view=list")
        self.assertContains(episodes, "episode-row")
        self.assertContains(episodes, "view=tile")
        episode_tiles = self.client.get(self.detail_url + "?season=1&view=tile")
        self.assertContains(episode_tiles, "episode-tile")
        self.assertContains(episode_tiles, "h-full")
        self.assertContains(episode_tiles, "episode-tile-status")
        self.assertContains(episode_tiles, "aspect-2/3")
        self.assertContains(episode_tiles, "media-poster-contain")
        self.assertContains(episode_tiles, "podcast-episode-complete")
        self.assertContains(episode_tiles, "icon-action")
        self.assertContains(episode_tiles, "episode-actions")
        self.assertContains(episode_tiles, 'aria-label="Mark completed"')
        self.assertNotContains(episode_tiles, ">Mark completed<")
        self.assertContains(episode_tiles, 'aria-label="Settings"')
        self.assertNotContains(episode_tiles, 'class="podcast-filter">Settings')
        self.assertContains(episodes, "icon-action")
        self.assertContains(episodes, 'aria-label="Settings"')

    def test_episode_and_season_tiles_share_meta_slot_and_clip_titles(self):
        """Tile titles stay clipped and metadata slots match."""
        css = (Path(settings.BASE_DIR) / "static" / "css" / "theme.css").read_text()
        self.assertIn("max-height: 2.5rem;", css)
        self.assertIn(".episode-tile-title a {", css)
        self.assertIn(".episode-tile-body > .episode-meta {", css)
        shared_meta = (
            ".season-tile .episode-meta,\n.episode-tile-body > .episode-meta {"
        )
        self.assertIn(shared_meta, css)
        self.assertIn("min-height: 3.375rem;", css)
        self.assertNotIn(".episode-tile .episode-meta {", css)
        self.assertNotIn("margin-right: 4px;", css)
        refresh_form = (
            ".detail-title-refresh-form {\n  flex: 0 0 auto;\n  margin: 0;\n}"
        )
        self.assertIn(refresh_form, css)
        self.assertNotIn("podcast-season-heading", css)

        episode_tiles = self.client.get(self.detail_url + "?season=1&view=tile")
        self.assertContains(episode_tiles, "episode-meta-item")
        self.assertContains(episode_tiles, "episode-tile-status")

    def test_quick_complete_preserves_existing_tracking(self):
        """Mark completed keeps notes, score, dates, favorite, and downloaded."""
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=self.episode,
            status=Status.IN_PROGRESS.value,
            progress_percent=40,
            start_date=date(2024, 1, 2),
            end_date=date(2024, 1, 3),
            score=9,
            notes="keep me",
            is_favorite=True,
            is_downloaded=True,
        )
        response = self.client.post(
            reverse("podcast_episode_save", args=[self.episode.id]),
            {"action": "complete", "next": self.detail_url},
        )
        self.assertEqual(response.status_code, 302)
        tracking = PodcastEpisodeStatus.objects.get(episode=self.episode)
        self.assertEqual(tracking.status, Status.COMPLETED.value)
        self.assertEqual(tracking.progress_percent, 100)
        self.assertEqual(tracking.notes, "keep me")
        self.assertEqual(tracking.score, 9)
        self.assertEqual(tracking.start_date, date(2024, 1, 2))
        self.assertEqual(tracking.end_date, date(2024, 1, 3))
        self.assertTrue(tracking.is_favorite)
        self.assertTrue(tracking.is_downloaded)

    def test_full_episode_form_saves_all_fields(self):
        """The settings form stores every tracking field."""
        response = self.client.post(
            reverse("podcast_episode_save", args=[self.episode.id]),
            {
                "status": Status.IN_PROGRESS.value,
                "progress_percent": 55,
                "start_date": "2024-03-01",
                "end_date": "2024-03-02",
                "score": 6,
                "notes": "halfway",
                "is_favorite": "on",
                "is_downloaded": "on",
                "next": self.detail_url,
            },
        )
        self.assertEqual(response.status_code, 302)
        tracking = PodcastEpisodeStatus.objects.get(episode=self.episode)
        self.assertEqual(tracking.status, Status.IN_PROGRESS.value)
        self.assertEqual(tracking.progress_percent, 55)
        self.assertEqual(str(tracking.start_date), "2024-03-01")
        self.assertEqual(str(tracking.end_date), "2024-03-02")
        self.assertEqual(tracking.score, 6)
        self.assertEqual(tracking.notes, "halfway")
        self.assertTrue(tracking.is_favorite)
        self.assertTrue(tracking.is_downloaded)

    def test_favorite_and_downloaded_checkboxes_sit_beside_labels(self):
        """Favorite and Downloaded keep the checkbox on the same line as the label."""
        response = self.client.get(self.detail_url + f"?episode={self.episode.id}")
        self.assertContains(response, 'class="podcast-flag"')
        self.assertContains(response, 'name="is_favorite"')
        self.assertContains(response, 'name="is_downloaded"')
        self.assertContains(response, "Favorite")
        self.assertContains(response, "Downloaded")

    def test_episode_page_uses_episode_progress_not_show_progress(self):
        """Episode pages use that episode's tracking, not the show count."""
        second = PodcastEpisode.objects.create(
            item=self.item,
            title="Second",
            guid="second-progress",
            season_number=1,
            episode_number=2,
        )
        third = PodcastEpisode.objects.create(
            item=self.item,
            title="Third",
            guid="third-progress",
            season_number=1,
            episode_number=3,
        )
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=self.episode,
            status=Status.COMPLETED.value,
            progress_percent=100,
        )
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=second,
            status=Status.COMPLETED.value,
            progress_percent=100,
        )
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=third,
            status=Status.IN_PROGRESS.value,
            progress_percent=40,
        )
        other_season = PodcastEpisode.objects.create(
            item=self.item,
            title="Season two",
            guid="season-two-progress",
            season_number=2,
            episode_number=1,
        )
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=other_season,
            status=Status.COMPLETED.value,
            progress_percent=100,
        )
        self.podcast.progress = 3
        self.podcast.save(update_fields=["progress"])

        show = self.client.get(self.detail_url)
        self.assertContains(show, "Your History")
        self.assertContains(show, "3")
        self.assertContains(show, "/ 4")

        season = self.client.get(self.detail_url + "?season=1")
        self.assertContains(season, "Your History")
        self.assertContains(season, 'id="episode-stats"')
        self.assertEqual(season.context["episode_progress"]["completed"], 2)
        self.assertEqual(season.context["episode_progress"]["total"], 3)
        self.assertNotContains(season, "3 / 4")

        episode = self.client.get(
            self.detail_url + f"?season=1&episode={third.id}",
        )
        html = episode.content.decode()
        self.assertEqual(episode.status_code, 200)
        self.assertContains(episode, "Save episode")
        self.assertContains(episode, 'name="progress_percent"')
        self.assertContains(episode, 'value="40"')
        self.assertNotContains(episode, "Your History")
        self.assertNotContains(episode, "/ 3")
        self.assertNotContains(episode, "3 / 4")
        self.assertLess(html.index("Save episode"), html.index("Actions"))
        self.assertLess(html.index("Save episode"), html.rindex("episode-nav-bottom"))
        self.assertContains(episode, "Episode tracking")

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
        self.assertTemplateUsed(response, "app/podcast_details.html")
        self.assertContains(response, "Detail Show")
        self.assertContains(response, "Host")
        self.assertContains(response, "https://example.com/feed.xml")
        self.assertContains(response, "https://castbox.fm/channel/id1")
        self.assertContains(response, "https://castbox.fm/channel/id2")
        self.assertContains(response, "Refresh RSS")
        self.assertContains(response, "Season 1")
        self.assertContains(response, "Pilot")
        self.assertContains(response, "Favorites")
        self.assertContains(response, "Unstarted")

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
        PodcastEpisode.objects.create(item=self.item, title="Later", guid="later")
        url = reverse(
            "media_details",
            args=[
                Sources.PODCAST.value,
                MediaTypes.PODCAST.value,
                self.item.media_id,
                "detail-show",
            ],
        )
        response = self.client.get(url + "?episode_status=unstarted")
        self.assertContains(response, "Later")
        self.assertNotContains(response, "Pilot")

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

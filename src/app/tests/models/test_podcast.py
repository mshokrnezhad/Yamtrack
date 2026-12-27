from datetime import date

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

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
from app.podcasts import (
    episode_match,
    format_duration,
    ordered_episodes,
    sync_podcast_progress,
)


class PodcastModelTests(TestCase):
    """Podcast tracking, metadata, and non-auto-completion."""

    def setUp(self):
        """Create a tracked podcast."""
        self.user = get_user_model().objects.create_user(
            username="listener",
            password="test-pass",  # noqa: S106
        )
        self.item = Item.objects.create(
            media_id="show-1",
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title="Ongoing Show",
            image="http://example.com/p.jpg",
        )
        self.podcast = Podcast.objects.create(
            item=self.item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        PodcastMetadata.objects.create(
            item=self.item,
            author="Host",
            rss_url="https://example.com/feed.xml",
        )

    def test_metadata_and_episode_defaults(self):
        """Metadata and episodes attach to the podcast item."""
        metadata = self.item.podcast_metadata
        self.assertEqual(metadata.author, "Host")
        self.assertTrue(metadata.is_ongoing)
        self.assertEqual(metadata.castbox_channel_ids, [])
        episode = PodcastEpisode.objects.create(
            item=self.item,
            title="Pilot",
            guid="g1",
            release_date=date(2024, 1, 2),
        )
        self.assertEqual(list(self.item.podcast_episodes.all()), [episode])

    def test_progress_to_known_episode_count_does_not_complete(self):
        """Finishing every known episode leaves an ongoing podcast in progress."""
        first = PodcastEpisode.objects.create(item=self.item, title="One", guid="a")
        second = PodcastEpisode.objects.create(item=self.item, title="Two", guid="b")
        for episode in (first, second):
            PodcastEpisodeStatus.objects.create(
                user=self.user,
                episode=episode,
                status=Status.COMPLETED.value,
                progress_percent=100,
            )
        sync_podcast_progress(self.user, self.item)
        self.podcast.refresh_from_db()
        self.assertEqual(self.podcast.progress, 2)
        self.assertEqual(self.podcast.status, Status.IN_PROGRESS.value)

        self.podcast.progress = 2
        self.podcast.save()
        self.podcast.refresh_from_db()
        self.assertEqual(self.podcast.status, Status.IN_PROGRESS.value)

    def test_episode_status_unique_per_user(self):
        """A user has one status row per episode."""
        episode = PodcastEpisode.objects.create(item=self.item, title="One")
        PodcastEpisodeStatus.objects.create(user=self.user, episode=episode)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PodcastEpisodeStatus.objects.create(user=self.user, episode=episode)

    def test_episode_match_prefers_guid_then_enclosure_then_title_date(self):
        """Incoming episodes match guid, then enclosure, then title and date."""
        saved = PodcastEpisode.objects.create(
            item=self.item,
            title="Hello World",
            guid="abc",
            enclosure_url="https://cdn.example.com/a.mp3",
            release_date=date(2024, 5, 1),
        )
        existing = [saved]
        self.assertEqual(
            episode_match(existing, {"guid": "abc", "title": "Other"}),
            saved,
        )
        self.assertEqual(
            episode_match(
                existing,
                {"enclosure_url": "https://cdn.example.com/a.mp3", "title": "Nope"},
            ),
            saved,
        )
        self.assertEqual(
            episode_match(
                existing,
                {"title": "Hello World", "release_date": date(2024, 5, 1)},
            ),
            saved,
        )

    def test_ordered_episodes_newest_first_null_dates_last(self):
        """Episodes sort by release date descending, with undated last."""
        older = PodcastEpisode.objects.create(
            item=self.item,
            title="Older",
            release_date=date(2023, 1, 1),
            episode_number=1,
        )
        newer = PodcastEpisode.objects.create(
            item=self.item,
            title="Newer",
            release_date=date(2024, 6, 1),
            episode_number=2,
        )
        undated = PodcastEpisode.objects.create(
            item=self.item,
            title="Undated",
            episode_number=3,
        )
        self.assertEqual(
            list(ordered_episodes(self.item)),
            [newer, older, undated],
        )
        self.assertEqual(format_duration(3723), "1h 2m")

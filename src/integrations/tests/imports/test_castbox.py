import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from app.models import (
    Item,
    MediaTypes,
    Podcast,
    PodcastEpisode,
    PodcastEpisodeStatus,
    Sources,
    Status,
)
from integrations.imports.castbox import import_castbox, merge_podcasts

PAYLOAD = [
    {
        "canonical_id": "show-a",
        "title": "Same Show",
        "author": "Host",
        "rss_url": "https://example.com/same.xml",
        "castbox_url": "https://castbox.fm/channel/id111",
        "castbox_channel_ids": ["111"],
        "subscribed": True,
        "is_ongoing": True,
        "episodes": [
            {
                "guid": "ep-1",
                "title": "One",
                "release_date": "2024-01-01",
                "enclosure_url": "https://cdn.example.com/1.mp3",
                "status": "completed",
                "progress_percent": 100,
            },
            {
                "guid": "ep-2",
                "title": "Two",
                "release_date": "2024-01-02",
                "status": "",
                "progress_percent": 35,
            },
            {
                "guid": "ep-3",
                "title": "Three",
                "release_date": "2024-01-03",
                "status": "",
                "progress_percent": 0,
            },
        ],
    },
    {
        "canonical_id": "show-a",
        "title": "Same Show",
        "rss_url": "https://example.com/same.xml",
        "castbox_url": "https://castbox.fm/channel/id222",
        "castbox_channel_ids": ["222"],
        "subscribed": True,
        "episodes": [
            {
                "guid": "ep-1",
                "title": "One",
                "release_date": "2024-01-01",
                "enclosure_url": "https://cdn.example.com/1.mp3",
                "status": "in progress",
                "progress_percent": 10,
            },
            {
                "guid": "ep-4",
                "title": "Four",
                "release_date": "2024-01-04",
            },
        ],
    },
    {
        "canonical_id": "show-b",
        "title": "Quiet Show",
        "subscribed": True,
        "episodes": [
            {"guid": "q-1", "title": "Hello", "release_date": "2024-02-01"},
        ],
    },
]


class CastboxImportTests(TestCase):
    """Castbox merge, status rules, idempotency, and dry-run."""

    def setUp(self):
        """Create the importing user."""
        self.user = get_user_model().objects.create_user(
            username="castbox",
            password="test-pass",  # noqa: S106
        )

    def test_merge_duplicate_channels_and_keep_highest_progress(self):
        """Duplicate channels merge, keeping the highest episode progress."""
        merged, stats = merge_podcasts(PAYLOAD)
        self.assertEqual(len(merged), 2)
        self.assertEqual(stats["channels"], 1)
        show = next(item for item in merged if item["canonical_id"] == "show-a")
        ids = {entry["id"] for entry in show["castbox_channel_ids"]}
        self.assertEqual(ids, {"111", "222"})
        first = next(ep for ep in show["episodes"] if ep["guid"] == "ep-1")
        self.assertEqual(first["status"], Status.COMPLETED.value)
        self.assertEqual(len(show["episodes"]), 4)

    def test_import_status_rules(self):
        """Listening history becomes In progress; unmarked episodes stay unstarted."""
        import_castbox(self.user, PAYLOAD)
        playing = Podcast.objects.get(item__media_id="show-a")
        planned = Podcast.objects.get(item__media_id="show-b")
        self.assertEqual(playing.status, Status.IN_PROGRESS.value)
        self.assertEqual(planned.status, Status.PLANNING.value)
        completed = PodcastEpisodeStatus.objects.get(episode__guid="ep-1")
        partial = PodcastEpisodeStatus.objects.get(episode__guid="ep-2")
        unmarked = PodcastEpisodeStatus.objects.get(episode__guid="ep-3")
        self.assertEqual(completed.status, Status.COMPLETED.value)
        self.assertEqual(completed.progress_percent, 100)
        self.assertEqual(partial.status, Status.IN_PROGRESS.value)
        self.assertEqual(partial.progress_percent, 35)
        self.assertEqual(unmarked.status, "")
        self.assertIsNone(completed.start_date)
        self.assertIsNone(completed.end_date)
        self.assertIsNotNone(completed.imported_at)
        self.assertIsNone(completed.score)
        self.assertEqual(playing.progress, 1)
        self.assertEqual(playing.item.source, Sources.PODCAST.value)
        self.assertEqual(playing.item.media_type, MediaTypes.PODCAST.value)

    def test_reimport_is_idempotent_and_keeps_user_fields(self):
        """A second import keeps scores, notes, and manual status overrides."""
        import_castbox(self.user, PAYLOAD)
        status = PodcastEpisodeStatus.objects.get(episode__guid="ep-2")
        status.score = 9
        status.notes = "mine"
        status.status = Status.PAUSED.value
        status.save()
        episode_count = PodcastEpisode.objects.count()
        import_castbox(self.user, PAYLOAD)
        self.assertEqual(PodcastEpisode.objects.count(), episode_count)
        status.refresh_from_db()
        self.assertEqual(status.score, 9)
        self.assertEqual(status.notes, "mine")
        self.assertEqual(status.status, Status.PAUSED.value)
        podcast = Podcast.objects.get(item__media_id="show-a")
        podcast.status = Status.COMPLETED.value
        podcast.score = 8
        podcast.notes = "show notes"
        podcast.save()
        import_castbox(self.user, PAYLOAD)
        podcast.refresh_from_db()
        self.assertEqual(podcast.status, Status.COMPLETED.value)
        self.assertEqual(podcast.score, 8)
        self.assertEqual(podcast.notes, "show notes")

    def test_dry_run_writes_nothing_and_command_prints_summary(self):
        """Dry-run reports counts and leaves the database empty."""
        summary = import_castbox(self.user, PAYLOAD, dry_run=True)
        self.assertEqual(Item.objects.count(), 0)
        self.assertEqual(summary["podcasts"], 2)
        self.assertGreaterEqual(summary["merged_duplicate_channels"], 1)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "castbox.json"
            path.write_text(json.dumps(PAYLOAD), encoding="utf-8")
            out = StringIO()
            call_command(
                "import_castbox_podcasts",
                username="castbox",
                file=str(path),
                dry_run=True,
                stdout=out,
            )
        text = out.getvalue()
        self.assertIn("Dry run:", text)
        self.assertIn("Podcasts: 2", text)
        self.assertIn("Merged duplicate channels:", text)
        self.assertEqual(Podcast.objects.count(), 0)

    def test_channels_filter(self):
        """--channels limits the import to matching titles or IDs."""
        import_castbox(self.user, PAYLOAD, channels="Quiet Show")
        self.assertEqual(Podcast.objects.count(), 1)
        self.assertEqual(Podcast.objects.get().item.title, "Quiet Show")

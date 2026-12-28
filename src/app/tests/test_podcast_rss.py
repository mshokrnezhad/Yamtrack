from datetime import date
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from app.models import (
    Item,
    MediaTypes,
    PodcastEpisode,
    PodcastEpisodeStatus,
    PodcastMetadata,
    Sources,
    Status,
)
from app.services.podcast_rss import fetch_feed, parse_feed, refresh_item

FEED = """<?xml version="1.0"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>Night Show</title>
    <itunes:author>Ada</itunes:author>
    <language>en</language>
    <description>Talk &amp; more</description>
    <itunes:image href="https://example.com/cover.jpg"/>
    <item>
      <title>Episode A</title>
      <guid>guid-a</guid>
      <pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate>
      <itunes:duration>01:02:03</itunes:duration>
      <itunes:episode>1</itunes:episode>
      <enclosure url="https://cdn.example.com/a.mp3" type="audio/mpeg"/>
      <link>https://example.com/a</link>
      <description>First</description>
    </item>
    <item>
      <title>Episode B</title>
      <guid>guid-b</guid>
      <pubDate>Tue, 02 Jan 2024 00:00:00 GMT</pubDate>
      <itunes:duration>90</itunes:duration>
      <enclosure url="https://cdn.example.com/b.mp3" type="audio/mpeg"/>
    </item>
  </channel>
</rss>
"""

UNESCAPED = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <title>Ampersand</title>
  <item>
    <title>Rock & Roll</title>
    <guid>g-amp</guid>
    <pubDate>Wed, 03 Jan 2024 00:00:00 GMT</pubDate>
  </item>
</channel></rss>
"""


class PodcastRssTests(TestCase):
    """RSS parsing and refresh that never deletes or overwrites tracking."""

    def setUp(self):
        """Create a podcast with an RSS URL."""
        self.user = get_user_model().objects.create_user(
            username="rss",
            password="test-pass",  # noqa: S106
        )
        self.item = Item.objects.create(
            media_id="rss-1",
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title="Night Show",
            image="http://example.com/old.jpg",
        )
        PodcastMetadata.objects.create(
            item=self.item,
            rss_url="https://example.com/feed.xml",
        )

    def test_parse_itunes_fields_and_unescaped_ampersand(self):
        """RSS parsing reads iTunes fields and unescaped ampersands."""
        parsed = parse_feed(FEED)
        self.assertEqual(parsed["author"], "Ada")
        self.assertEqual(parsed["episodes"][0]["duration_seconds"], 3723)
        self.assertEqual(parsed["episodes"][0]["episode_number"], 1)
        self.assertEqual(parsed["episodes"][0]["release_date"], date(2024, 1, 1))
        amp = parse_feed(UNESCAPED)
        self.assertEqual(amp["episodes"][0]["title"], "Rock & Roll")

    def test_parse_feed_decodes_utf8_bytes_and_declared_encoding(self):
        """Bytes feeds keep Persian text and honor a declared XML encoding."""
        persian = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <title>شبکه</title>
  <item>
    <title>قسمت اول</title>
    <guid>fa-1</guid>
  </item>
</channel></rss>
"""
        parsed = parse_feed(persian.encode("utf-8"))
        self.assertEqual(parsed["title"], "شبکه")
        self.assertEqual(parsed["episodes"][0]["title"], "قسمت اول")

        latin1 = """<?xml version="1.0" encoding="ISO-8859-1"?>
<rss version="2.0"><channel>
  <title>Café</title>
  <item>
    <title>Naïve</title>
    <guid>lat-1</guid>
  </item>
</channel></rss>
"""
        parsed_latin1 = parse_feed(latin1.encode("iso-8859-1"))
        self.assertEqual(parsed_latin1["title"], "Café")
        self.assertEqual(parsed_latin1["episodes"][0]["title"], "Naïve")

    @patch("app.services.podcast_rss.requests.get")
    def test_fetch_feed_decodes_utf8_when_charset_is_missing(self, mock_get):
        """RSS without a charset header is decoded from bytes as UTF-8."""
        payload = (
            '<?xml version="1.0"?><rss version="2.0"><channel>'
            "<title>پادکست</title></channel></rss>"
        ).encode()
        response = Mock()
        response.content = payload
        response.text = payload.decode("latin-1")
        mock_get.return_value = response

        xml_text = fetch_feed("https://example.com/fa.xml")

        self.assertIn("پادکست", xml_text)
        self.assertEqual(parse_feed(xml_text)["title"], "پادکست")

    def test_refresh_creates_episodes_and_sets_release_date(self):
        """A refresh stores episodes and the earliest release date."""
        counts = refresh_item(self.item, xml_text=FEED)
        self.assertEqual(counts["created"], 2)
        self.item.refresh_from_db()
        self.assertEqual(self.item.release_date, date(2024, 1, 1))
        self.assertEqual(PodcastEpisode.objects.filter(item=self.item).count(), 2)

    def test_refresh_never_deletes_saved_episodes(self):
        """Episodes missing from a later feed stay in the database."""
        refresh_item(self.item, xml_text=FEED)
        leftover = PodcastEpisode.objects.create(
            item=self.item,
            title="Bonus",
            guid="guid-bonus",
        )
        refresh_item(self.item, xml_text=FEED)
        self.assertTrue(PodcastEpisode.objects.filter(pk=leftover.pk).exists())
        self.assertEqual(PodcastEpisode.objects.filter(item=self.item).count(), 3)

    def test_refresh_never_overwrites_user_episode_status(self):
        """Refreshing RSS leaves the user's episode tracking alone."""
        refresh_item(self.item, xml_text=FEED)
        episode = PodcastEpisode.objects.get(guid="guid-a")
        status = PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=episode,
            status=Status.IN_PROGRESS.value,
            progress_percent=40,
            score=8,
            notes="keep me",
            is_favorite=True,
            is_downloaded=True,
            start_date=date(2024, 2, 1),
        )
        refresh_item(self.item, xml_text=FEED)
        status.refresh_from_db()
        self.assertEqual(status.status, Status.IN_PROGRESS.value)
        self.assertEqual(status.progress_percent, 40)
        self.assertEqual(status.score, 8)
        self.assertEqual(status.notes, "keep me")
        self.assertTrue(status.is_favorite)
        self.assertTrue(status.is_downloaded)
        self.assertEqual(status.start_date, date(2024, 2, 1))

    def test_refresh_deduplicates_by_guid(self):
        """A matching guid updates the saved episode instead of duplicating it."""
        PodcastEpisode.objects.create(
            item=self.item,
            title="Old title",
            guid="guid-a",
        )
        counts = refresh_item(self.item, xml_text=FEED)
        self.assertEqual(PodcastEpisode.objects.filter(item=self.item).count(), 2)
        self.assertEqual(counts["created"], 1)

    @patch("app.services.podcast_rss.fetch_feed", return_value=FEED)
    def test_management_command_refreshes(self, _fetch):
        """The management command refreshes podcasts that have an RSS URL."""
        call_command("refresh_podcast_rss")
        self.assertEqual(PodcastEpisode.objects.filter(item=self.item).count(), 2)

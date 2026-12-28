import json
from copy import deepcopy
from unittest.mock import patch
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import config
from app.models import (
    TV,
    Item,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)


class MediaDetailsViewTests(TestCase):
    """Test the media details views."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.client.login(**self.credentials)

    @patch("app.providers.services.get_media_metadata")
    def test_media_details_view(self, mock_get_metadata):
        """Test the media details view."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/views/item_detail.html")

        self.assertIn("media", response.context)
        self.assertEqual(response.context["media"]["title"], "Test Movie")

        mock_get_metadata.assert_called_once_with(
            MediaTypes.MOVIE.value,
            "238",
            Sources.TMDB.value,
        )

    def test_anilist_media_details_view(self):
        """Test the media details view for an anime from AniList."""
        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.ANILIST.value,
                    "media_type": MediaTypes.ANIME.value,
                    "media_id": "1",
                    "title": "cowboy-bebop",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["media"]["title"], "Cowboy Bebop")
        self.assertContains(response, "https://anilist.co/anime/1")
        self.assertContains(response, "https://myanimelist.net/anime/1")
        self.assertContains(response, "Related Manga")

    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_season_details_view(self, mock_process_episodes, mock_get_metadata):
        """Test the season details view."""
        self.user.obfuscate_unseen_episodes = True
        self.user.save(update_fields=["obfuscate_unseen_episodes"])

        mock_get_metadata.return_value = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "image": "http://example.com/image.jpg",
            "season/1": {
                "title": "Season 1",
                "media_id": "1668",
                "media_type": MediaTypes.SEASON.value,
                "source": Sources.TMDB.value,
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
                "title": "Episode 1",
                "name": "Episode 1",
                "air_date": "2023-01-01",
                "watched": False,
            },
        ]

        response = self.client.get(
            reverse(
                "season_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "title": "test-tv-show",
                    "season_number": 1,
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "app/views/season_detail.html")

        self.assertIn("media", response.context)
        self.assertEqual(response.context["media"]["title"], "Season 1")
        self.assertEqual(len(response.context["media"]["episodes"]), 1)
        self.assertContains(response, "line-clamp-1 blur cursor-pointer")

        mock_get_metadata.assert_called_once_with(
            "tv_with_seasons",
            "1668",
            Sources.TMDB.value,
            [1],
        )

    @patch("app.providers.services.get_media_metadata")
    def test_media_details_refreshes_missing_item_image(self, mock_get_metadata):
        """Item.image is updated when missing and live metadata has one."""
        live_image = "http://example.com/fresh.jpg"
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": live_image,
            "max_progress": 1,
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }

        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image=settings.IMG_NONE,
        )
        Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.image, live_image)

    @patch("app.providers.services.get_media_metadata")
    def test_media_details_keeps_existing_item_image(self, mock_get_metadata):
        """Item.image is left alone when already set."""
        existing_image = "http://example.com/stored.jpg"
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/fresh.jpg",
            "max_progress": 1,
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }

        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image=existing_image,
        )
        Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.image, existing_image)

    def _get_tracked_movie_details(self, mock_get_metadata, status):
        """Return the details page of a movie tracked with the given status."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
            "max_progress": 1,
            "overview": "Test overview",
            "release_date": "2023-01-01",
        }
        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image="http://example.com/image.jpg",
        )
        Movie.objects.create(item=item, user=self.user, status=status)

        return self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

    @patch("app.providers.services.get_media_metadata")
    def test_track_button_uses_status_color(self, mock_get_metadata):
        """The track button is filled with the status color of the tracked media."""
        response = self._get_tracked_movie_details(
            mock_get_metadata,
            Status.PAUSED.value,
        )

        # main button and "more tracking options" button
        self.assertContains(
            response,
            config.get_status_button_color(Status.PAUSED.value),
            count=2,
        )
        self.assertNotContains(
            response,
            config.get_status_button_color(Status.IN_PROGRESS.value),
        )

    @patch("app.providers.services.get_media_metadata")
    def test_track_button_color_ignores_progress_bar_setting(self, mock_get_metadata):
        """The track button uses the status color with the progress bar off."""
        self.user.progress_bar = False
        self.user.save(update_fields=["progress_bar"])

        response = self._get_tracked_movie_details(
            mock_get_metadata,
            Status.PAUSED.value,
        )

        self.assertContains(
            response,
            config.get_status_button_color(Status.PAUSED.value),
            count=2,
        )

    @patch("app.providers.services.get_media_metadata")
    def test_track_button_has_no_progress_bar(self, mock_get_metadata):
        """The track button does not render a progress bar."""
        response = self._get_tracked_movie_details(
            mock_get_metadata,
            Status.IN_PROGRESS.value,
        )

        self.assertNotContains(response, "h-1.25")
        self.assertContains(response, 'class="detail-status-menu')
        self.assertContains(response, 'data-status="Completed"')
        self.assertContains(response, 'data-status="In progress"')
        self.assertContains(response, "Add new entry")

    @patch("app.providers.services.get_media_metadata")
    def test_detail_poster_and_related_cards_use_portrait_ratio(
        self, mock_get_metadata
    ):
        """Detail posters and related cards use the shared 2:3 portrait frame."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
            "synopsis": "Test overview",
            "related": {
                "recommendations": [
                    {
                        "media_id": "238",
                        "title": "Test Movie",
                        "media_type": MediaTypes.MOVIE.value,
                        "source": Sources.TMDB.value,
                        "image": "http://example.com/image.jpg",
                    },
                    {
                        "media_id": "550",
                        "title": "Fight Club",
                        "media_type": MediaTypes.MOVIE.value,
                        "source": Sources.TMDB.value,
                        "image": "http://example.com/fc.jpg",
                    },
                ],
            },
        }

        response = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            ),
        )

        self.assertContains(response, "object-contain")
        self.assertContains(response, "media-poster-contain")
        self.assertContains(response, "aspect-2/3")
        self.assertNotContains(response, "h-48")
        self.assertTemplateUsed(response, "app/components/detail_sections.html")
        self.assertTemplateUsed(response, "app/components/media_card_actions.html")
        self.assertContains(response, "ring-[1.5px] ring-slate-400")

    @patch("app.providers.services.get_media_metadata")
    def test_tv_seasons_default_to_tile_and_oldest_first(self, mock_get_metadata):
        """TV seasons default to tiles in chronological order."""
        metadata = {
            "media_id": "1668",
            "title": "Test TV Show",
            "media_type": MediaTypes.TV.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/show.jpg",
            "synopsis": "A show",
            "related": {
                "seasons": [
                    {
                        "media_id": "1668",
                        "title": "Test TV Show",
                        "season_title": "Season 2",
                        "season_number": 2,
                        "media_type": MediaTypes.SEASON.value,
                        "source": Sources.TMDB.value,
                        "image": "http://example.com/s2.jpg",
                        "max_progress": 10,
                        "first_air_date": "2002-01-01",
                    },
                    {
                        "media_id": "1668",
                        "title": "Test TV Show",
                        "season_title": "Season 1",
                        "season_number": 1,
                        "media_type": MediaTypes.SEASON.value,
                        "source": Sources.TMDB.value,
                        "image": "http://example.com/s1.jpg",
                        "max_progress": 12,
                        "first_air_date": "2001-01-01",
                    },
                ],
            },
        }
        mock_get_metadata.side_effect = lambda *_args, **_kwargs: deepcopy(metadata)
        url = reverse(
            "media_details",
            kwargs={
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.TV.value,
                "media_id": "1668",
                "title": "test-tv-show",
            },
        )

        TV.objects.create(
            item=Item.objects.create(
                media_id="1668",
                source=Sources.TMDB.value,
                media_type=MediaTypes.TV.value,
                title="Test TV Show",
                image="http://example.com/show.jpg",
            ),
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        default = self.client.get(url)
        self.assertTemplateUsed(default, "app/views/work_detail.html")
        self.assertContains(default, 'class="detail-status-menu')
        self.assertContains(default, 'data-status="Dropped"')
        self.assertNotContains(default, "Add new entry")
        self.assertContains(default, "seasons_view=list")
        self.assertContains(default, "shared-season-tiles")
        self.assertNotContains(default, 'class="text-xl font-bold">Seasons')
        self.assertContains(default, "aspect-2/3")
        self.assertContains(default, "h-full")
        self.assertContains(default, "episode-tile-status")
        self.assertContains(default, "episode-list-toolbar")
        self.assertContains(default, 'aria-label="Oldest first"')
        self.assertContains(default, 'title="Oldest first"')
        self.assertContains(default, 'aria-label="Newest first"')
        self.assertContains(default, ">Old</a>")
        self.assertContains(default, ">New</a>")
        self.assertNotContains(default, ">Oldest first</a>")
        self.assertNotContains(default, ">Newest first</a>")
        default_html = default.content.decode()
        self.assertLess(
            default_html.index('class="detail-title"'),
            default_html.index('class="detail-score-strip"'),
        )
        season_titles = [
            row["item"]["season_title"]
            for row in default.context["media"]["related"]["seasons"]
        ]
        self.assertEqual(season_titles, ["Season 1", "Season 2"])

        listed = self.client.get(url + "?seasons_view=list")
        self.assertContains(listed, "shared-season-list")
        self.assertContains(listed, "Season 1")
        self.assertNotContains(listed, "tv-season-thumb")
        self.assertNotContains(default, "detail-tabs-host")
        self.assertNotContains(default, "detail-section-tabs")
        self.assertContains(default, 'class="detail-score-strip" dir="ltr"')
        self.assertContains(default, 'x-teleport="body"')

        newest = self.client.get(url + "?seasons_order=desc&seasons_view=tile")
        newest_titles = [
            row["item"]["season_title"]
            for row in newest.context["media"]["related"]["seasons"]
        ]
        self.assertEqual(newest_titles, ["Season 2", "Season 1"])
        self.assertContains(newest, "seasons_view=tile")
        self.assertContains(newest, "seasons_order=desc")

    @patch("app.services.dominant_color._load_image_bytes", return_value=None)
    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_tv_episodes_list_tile_and_order_toggles(
        self,
        mock_process_episodes,
        mock_get_metadata,
        _mock_image,
    ):
        """Season pages default to a compact list and chronological episodes."""
        mock_get_metadata.return_value = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "image": "http://example.com/image.jpg",
            "season/1": {
                "title": "Season 1",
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
        self.assertContains(default, "shared-episode-list")
        self.assertContains(default, "episode-row")
        self.assertContains(default, "icon-action")
        self.assertContains(default, "episode-actions")
        self.assertNotContains(default, "tv-episode-thumb")
        self.assertContains(default, "episodes_view=tile")
        self.assertNotContains(default, "detail-section-tabs")
        self.assertEqual(
            [episode["title"] for episode in default.context["media"]["episodes"]],
            ["Pilot", "Second"],
        )
        self.assertContains(default, "Track Episode")
        self.assertContains(default, 'id="episode-stats"')
        self.assertNotContains(default, 'class="episode-status"')

        newest = self.client.get(url + "?episodes_order=desc")
        self.assertEqual(
            [episode["title"] for episode in newest.context["media"]["episodes"]],
            ["Second", "Pilot"],
        )
        self.assertContains(newest, "episodes_view=list")

        tiles = self.client.get(url + "?episodes_view=tile")
        self.assertContains(tiles, "shared-episode-tiles")
        self.assertContains(tiles, "episode-tile")
        self.assertContains(tiles, "icon-action")
        self.assertContains(tiles, "episode-tile-poster")
        self.assertContains(tiles, "aspect-2/3")
        self.assertContains(tiles, "episode-tile-still")
        self.assertContains(tiles, "object-contain")
        self.assertContains(tiles, "background-color:")
        self.assertContains(tiles, "Track Episode")
        self.assertContains(tiles, "episodes_order=asc")
        self.assertContains(tiles, "episode-date")
        self.assertContains(tiles, "media-grid")

        episode = self.client.get(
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
        self.assertEqual(episode.status_code, 200)
        self.assertTemplateUsed(episode, "app/views/item_detail.html")
        self.assertContains(episode, "Pilot")
        self.assertContains(episode, 'class="podcast-back detail-back" dir="ltr"')
        self.assertContains(episode, "<bdi>Season 1</bdi>")
        self.assertContains(episode, "Track Episode")

        short = self.client.get(
            reverse(
                "episode_details_short",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "season_number": 1,
                    "episode_number": 1,
                },
            ),
        )
        self.assertEqual(short.status_code, 200)
        self.assertTemplateUsed(short, "app/views/item_detail.html")
        self.assertContains(short, "Pilot")
        self.assertNotContains(short, "Your History")
        self.assertContains(episode, "Track Episode")
        self.assertContains(episode, "episode-tile-still")
        self.assertContains(episode, "object-contain")
        self.assertContains(episode, "Add to lists")
        self.assertContains(episode, "History")
        self.assertLess(
            episode.content.decode().index("Track Episode"),
            episode.content.decode().index("Actions"),
        )

    @patch("app.services.dominant_color._load_image_bytes", return_value=None)
    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_tv_episode_page_hides_season_progress(
        self,
        mock_process_episodes,
        mock_get_metadata,
        _mock_image,
    ):
        """TV episode pages hide the season watched count."""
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
        item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Test TV Show",
            image="http://example.com/season.jpg",
            season_number=1,
        )
        Season.objects.create(
            item=item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        response = self.client.get(
            reverse(
                "episode_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "title": "test-tv-show",
                    "season_number": 1,
                    "episode_number": 2,
                },
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Second")
        self.assertContains(response, "Track Episode")
        self.assertNotContains(response, "Your History")
        self.assertNotContains(response, "/ 2")

    @patch("app.models.Item.fetch_releases")
    @patch("app.providers.services.get_media_metadata")
    def test_sync_metadata_redirect_keeps_query_string(
        self,
        mock_get_metadata,
        _fetch_releases,
    ):
        """Sync metadata returns to the current page, including query params."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/image.jpg",
        }
        detail_path = (
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.MOVIE.value,
                    "media_id": "238",
                    "title": "test-movie",
                },
            )
            + "?view=tile"
        )
        page = self.client.get(detail_path)
        self.assertContains(page, f'"next": "{detail_path}"')
        self.assertNotContains(page, quote(detail_path, safe=""))

        sync_url = reverse(
            "sync_metadata",
            kwargs={
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.MOVIE.value,
                "media_id": "238",
            },
        )
        response = self.client.post(
            sync_url,
            {"next": detail_path},
            headers={"hx-request": "true"},
        )
        self.assertEqual(response.status_code, 204)
        location = json.loads(response["HX-Location"])
        self.assertIn("view=tile", location["path"])
        self.assertNotIn("%3F", location["path"])

        encoded = self.client.post(
            sync_url,
            {"next": quote(detail_path, safe="")},
            headers={"hx-request": "true"},
        )
        encoded_location = json.loads(encoded["HX-Location"])
        self.assertIn("view=tile", encoded_location["path"])
        self.assertNotIn("%3F", encoded_location["path"])

        unsafe = self.client.post(
            sync_url,
            {"next": "https://evil.example/phish"},
            headers={"hx-request": "true"},
        )
        unsafe_location = json.loads(unsafe["HX-Location"])
        self.assertNotIn("evil.example", unsafe_location["path"])

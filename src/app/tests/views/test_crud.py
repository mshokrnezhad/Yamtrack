import datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from app.models import (
    TV,
    Anime,
    Book,
    Episode,
    Game,
    Item,
    MediaTypes,
    Movie,
    Podcast,
    Season,
    Sources,
    Status,
)


class CreateMedia(TestCase):
    """Test the creation of media objects through views."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.external_credentials = {"username": "test2", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.external_user = get_user_model().objects.create_user(
            **self.external_credentials
        )
        self.client.login(**self.credentials)

    @override_settings(MEDIA_ROOT=("create_media"))
    def test_create_anime(self):
        """Test the creation of a TV object."""
        Item.objects.create(
            media_id="1",
            source=Sources.MAL.value,
            media_type=MediaTypes.ANIME.value,
            title="Test Anime",
            image="http://example.com/image.jpg",
        )
        self.client.post(
            reverse("media_save"),
            {
                "media_id": "1",
                "source": Sources.MAL.value,
                "media_type": MediaTypes.ANIME.value,
                "status": Status.PLANNING.value,
                "progress": 0,
                "repeats": 0,
            },
        )
        self.assertEqual(
            Anime.objects.filter(item__media_id="1", user=self.user).exists(),
            True,
        )

    @override_settings(MEDIA_ROOT=("create_media"))
    def test_create_tv(self):
        """Test the creation of a TV object through views."""
        Item.objects.create(
            media_id="5895",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Friends",
            image="http://example.com/image.jpg",
        )
        self.client.post(
            reverse("media_save"),
            {
                "media_id": "5895",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.TV.value,
                "status": Status.PLANNING.value,
            },
        )
        self.assertEqual(
            TV.objects.filter(item__media_id="5895", user=self.user).exists(),
            True,
        )

    def test_create_season(self):
        """Test the creation of a Season through views."""
        Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Friends",
            image="http://example.com/image.jpg",
            season_number=1,
        )
        self.client.post(
            reverse("media_save"),
            {
                "media_id": "1668",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.SEASON.value,
                "season_number": 1,
                "status": Status.PLANNING.value,
            },
        )
        self.assertEqual(
            Season.objects.filter(item__media_id="1668", user=self.user).exists(),
            True,
        )

    def test_create_episodes(self):
        """Test the creation of Episode through views."""
        self.client.post(
            reverse("episode_save"),
            {
                "media_id": "1668",
                "season_number": 1,
                "episode_number": 1,
                "source": Sources.TMDB.value,
                "date": "2023-06-01T00:00",
            },
        )
        self.assertEqual(
            Episode.objects.filter(
                item__media_id="1668",
                related_season__user=self.user,
                item__episode_number=1,
            ).exists(),
            True,
        )

    def test_create_episode_with_notes(self):
        """Test that episode notes are saved through views."""
        self.client.post(
            reverse("episode_save"),
            {
                "media_id": "1668",
                "season_number": 1,
                "episode_number": 1,
                "source": Sources.TMDB.value,
                "end_date": "2023-06-01",
                "notes": "Great episode",
            },
        )
        episode = Episode.objects.get(
            item__media_id="1668",
            related_season__user=self.user,
            item__episode_number=1,
        )
        self.assertEqual(episode.notes, "Great episode")


class EditMedia(TestCase):
    """Test the editing of media objects through views."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.external_credentials = {"username": "test2", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.external_user = get_user_model().objects.create_user(
            **self.external_credentials
        )
        self.client.login(**self.credentials)

    def test_edit_movie_score(self):
        """Test the editing of a movie score."""
        item = Item.objects.create(
            media_id="10494",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Perfect Blue",
            image="http://example.com/image.jpg",
        )
        movie = Movie.objects.create(
            item=item,
            user=self.user,
            score=9,
            progress=1,
            status=Status.COMPLETED.value,
            notes="Nice",
            start_date=datetime.datetime(2023, 6, 1, 0, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2023, 6, 1, 0, 0, tzinfo=datetime.UTC),
        )

        self.client.post(
            reverse("media_save"),
            {
                "instance_id": movie.id,
                "media_id": "10494",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.MOVIE.value,
                "score": 10,
                "progress": 1,
                "status": Status.COMPLETED.value,
                "notes": "Nice",
            },
        )
        self.assertEqual(Movie.objects.get(item__media_id="10494").score, 10)

    def test_cannot_edit_another_users_media(self):
        """Test users cannot edit another user's media by instance ID."""
        item = Item.objects.create(
            media_id="10494",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Perfect Blue",
            image="http://example.com/image.jpg",
        )
        movie = Movie.objects.create(
            item=item,
            user=self.external_user,
            score=9,
            progress=0,
            status=Status.PLANNING.value,
            notes="Nice",
        )

        response = self.client.post(
            reverse("media_save"),
            {
                "instance_id": movie.id,
                "media_id": "10494",
                "source": Sources.TMDB.value,
                "media_type": MediaTypes.MOVIE.value,
                "score": 10,
                "progress": 0,
                "status": Status.PLANNING.value,
                "notes": "Changed",
            },
        )

        self.assertEqual(response.status_code, 404)
        movie.refresh_from_db()
        self.assertEqual(movie.score, 9)
        self.assertEqual(movie.notes, "Nice")

    def test_cannot_update_another_users_media_score(self):
        """Test users cannot update another user's score by instance ID."""
        item = Item.objects.create(
            media_id="10494",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Perfect Blue",
            image="http://example.com/image.jpg",
        )
        movie = Movie.objects.create(
            item=item,
            user=self.external_user,
            score=9,
            progress=0,
            status=Status.PLANNING.value,
        )

        response = self.client.post(
            reverse(
                "update_media_score",
                kwargs={
                    "media_type": MediaTypes.MOVIE.value,
                    "instance_id": movie.id,
                },
            ),
            {"score": 10},
        )

        self.assertEqual(response.status_code, 404)
        movie.refresh_from_db()
        self.assertEqual(movie.score, 9)


class UpdateMediaStatus(TestCase):
    """Quick status changes from the detail-page dropdown."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.external_credentials = {"username": "test2", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.external_user = get_user_model().objects.create_user(
            **self.external_credentials
        )
        self.client.login(**self.credentials)

    def _movie(self, user=None, **fields):
        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image="http://example.com/image.jpg",
        )
        defaults = {
            "item": item,
            "user": user or self.user,
            "status": Status.PLANNING.value,
            "score": 8,
            "progress": 0,
            "notes": "Keep me",
        }
        defaults.update(fields)
        return Movie.objects.create(**defaults)

    def test_updates_status_without_clearing_score_notes_or_progress(self):
        """A valid status change keeps score, notes, and progress."""
        movie = self._movie()
        response = self.client.post(
            reverse(
                "update_media_status",
                kwargs={
                    "media_type": MediaTypes.MOVIE.value,
                    "instance_id": movie.id,
                },
            ),
            {"status": Status.IN_PROGRESS.value, "next": "/"},
        )

        self.assertEqual(response.status_code, 302)
        movie.refresh_from_db()
        self.assertEqual(movie.status, Status.IN_PROGRESS.value)
        self.assertEqual(movie.score, 8)
        self.assertEqual(movie.notes, "Keep me")
        self.assertEqual(movie.progress, 0)
        self.assertIsNotNone(movie.start_date)

    def test_rejects_invalid_status(self):
        """Unknown status values are rejected."""
        movie = self._movie()
        response = self.client.post(
            reverse(
                "update_media_status",
                kwargs={
                    "media_type": MediaTypes.MOVIE.value,
                    "instance_id": movie.id,
                },
            ),
            {"status": "Watching", "next": "/"},
        )

        self.assertEqual(response.status_code, 400)
        movie.refresh_from_db()
        self.assertEqual(movie.status, Status.PLANNING.value)

    def test_cannot_update_another_users_status(self):
        """Users cannot change another user's tracked status."""
        movie = self._movie(user=self.external_user)
        response = self.client.post(
            reverse(
                "update_media_status",
                kwargs={
                    "media_type": MediaTypes.MOVIE.value,
                    "instance_id": movie.id,
                },
            ),
            {"status": Status.COMPLETED.value, "next": "/"},
        )

        self.assertEqual(response.status_code, 404)
        movie.refresh_from_db()
        self.assertEqual(movie.status, Status.PLANNING.value)

    def test_requires_login(self):
        """Anonymous users cannot change a tracked status."""
        movie = self._movie()
        self.client.logout()
        response = self.client.post(
            reverse(
                "update_media_status",
                kwargs={
                    "media_type": MediaTypes.MOVIE.value,
                    "instance_id": movie.id,
                },
            ),
            {"status": Status.PAUSED.value, "next": "/"},
        )

        self.assertEqual(response.status_code, 302)
        movie.refresh_from_db()
        self.assertEqual(movie.status, Status.PLANNING.value)

    def test_requires_csrf(self):
        """Status updates are rejected without a CSRF token."""
        movie = self._movie()
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.login(**self.credentials)
        response = csrf_client.post(
            reverse(
                "update_media_status",
                kwargs={
                    "media_type": MediaTypes.MOVIE.value,
                    "instance_id": movie.id,
                },
            ),
            {"status": Status.PAUSED.value, "next": "/"},
        )

        self.assertEqual(response.status_code, 403)
        movie.refresh_from_db()
        self.assertEqual(movie.status, Status.PLANNING.value)

    def test_redirects_to_safe_next_url(self):
        """A same-host next URL is used after a status change."""
        movie = self._movie()
        response = self.client.post(
            reverse(
                "update_media_status",
                kwargs={
                    "media_type": MediaTypes.MOVIE.value,
                    "instance_id": movie.id,
                },
            ),
            {"status": Status.PAUSED.value, "next": "/details/movie"},
        )

        self.assertRedirects(
            response,
            "/details/movie",
            fetch_redirect_response=False,
        )

    def test_rejects_unsafe_next_url(self):
        """Open redirects and missing next values fall back to home."""
        movie = self._movie()
        status_url = reverse(
            "update_media_status",
            kwargs={
                "media_type": MediaTypes.MOVIE.value,
                "instance_id": movie.id,
            },
        )
        unsafe_next_values = (
            "https://evil.example/phish",
            "//evil.example/phish",
            "",
        )
        for next_url in unsafe_next_values:
            with self.subTest(next_url=next_url):
                movie.status = Status.PLANNING.value
                movie.save(update_fields=["status"])
                response = self.client.post(
                    status_url,
                    {"status": Status.PAUSED.value, "next": next_url},
                )
                self.assertRedirects(
                    response,
                    "/",
                    fetch_redirect_response=False,
                )

    def _status_metadata(self, *_args, **_kwargs):
        """Keep TV/Season completion from fetching remote catalogs."""
        return {
            "max_progress": 0,
            "episodes": [],
            "image": "http://example.com/image.jpg",
            "title": "Test Title",
            "related": {"seasons": []},
            "details": {"seasons": 1},
        }

    def _tracked_item(self, media_type, source, media_id, title, **item_fields):
        return Item.objects.create(
            media_id=media_id,
            source=source,
            media_type=media_type,
            title=title,
            image="http://example.com/image.jpg",
            **item_fields,
        )

    def _assert_status_cycle(self, media, media_type, *, writable_dates):
        """Switch one tracked item through every status with no server error."""
        status_url = reverse(
            "update_media_status",
            kwargs={"media_type": media_type, "instance_id": media.id},
        )
        for status in Status.values:
            with self.subTest(media_type=media_type, status=status):
                media.status = Status.PLANNING.value
                media.save(update_fields=["status"])
                response = self.client.post(
                    status_url,
                    {"status": status, "next": "/"},
                )
                self.assertEqual(response.status_code, 302)
                media.refresh_from_db()
                self.assertEqual(media.status, status)
                if writable_dates:
                    if status == Status.IN_PROGRESS.value:
                        self.assertIsNotNone(media.start_date)
                    elif status == Status.COMPLETED.value:
                        self.assertIsNotNone(media.end_date)
                else:
                    self.assertIsNone(media.start_date)
                    self.assertIsNone(media.end_date)

    @patch("app.models.providers.services.get_media_metadata")
    def test_switches_tv_season_movie_book_game_podcast_across_all_statuses(
        self,
        mock_get_metadata,
    ):
        """Status changes succeed for every media type, including TV and Season."""
        mock_get_metadata.side_effect = self._status_metadata

        movie = self._movie(start_date=None, end_date=None)
        book = Book.objects.create(
            item=self._tracked_item(
                MediaTypes.BOOK.value,
                Sources.HARDCOVER.value,
                "book-1",
                "Test Book",
            ),
            user=self.user,
            status=Status.PLANNING.value,
        )
        game = Game.objects.create(
            item=self._tracked_item(
                MediaTypes.GAME.value,
                Sources.IGDB.value,
                "game-1",
                "Test Game",
            ),
            user=self.user,
            status=Status.PLANNING.value,
        )
        podcast = Podcast.objects.create(
            item=self._tracked_item(
                MediaTypes.PODCAST.value,
                Sources.PODCAST.value,
                "pod-1",
                "Test Podcast",
            ),
            user=self.user,
            status=Status.PLANNING.value,
        )
        tv_item = self._tracked_item(
            MediaTypes.TV.value,
            Sources.TMDB.value,
            "1668",
            "Friends",
        )
        tv = TV.objects.create(
            item=tv_item,
            user=self.user,
            status=Status.PLANNING.value,
        )
        season = Season.objects.create(
            item=self._tracked_item(
                MediaTypes.SEASON.value,
                Sources.TMDB.value,
                "1668",
                "Friends",
                season_number=1,
            ),
            user=self.user,
            related_tv=tv,
            status=Status.PLANNING.value,
        )

        self._assert_status_cycle(movie, MediaTypes.MOVIE.value, writable_dates=True)
        self._assert_status_cycle(book, MediaTypes.BOOK.value, writable_dates=True)
        self._assert_status_cycle(game, MediaTypes.GAME.value, writable_dates=True)
        self._assert_status_cycle(
            podcast,
            MediaTypes.PODCAST.value,
            writable_dates=True,
        )
        self._assert_status_cycle(tv, MediaTypes.TV.value, writable_dates=False)
        self._assert_status_cycle(season, MediaTypes.SEASON.value, writable_dates=False)


class DeleteMedia(TestCase):
    """Test the deletion of media objects through views."""

    def setUp(self):
        """Create a user and log in."""
        self.credentials = {"username": "test", "password": "12345"}
        self.external_credentials = {"username": "test2", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.external_user = get_user_model().objects.create_user(
            **self.external_credentials
        )
        self.client.login(**self.credentials)

        self.item_season = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Friends",
            image="http://example.com/image.jpg",
            season_number=1,
        )
        self.season = Season.objects.create(
            item=self.item_season,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )

        self.item_ep = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.EPISODE.value,
            title="Friends",
            image="http://example.com/image.jpg",
            season_number=1,
            episode_number=1,
        )
        self.episode = Episode.objects.create(
            item=self.item_ep,
            related_season=self.season,
            end_date=datetime.datetime(2023, 6, 1, 0, 0, tzinfo=datetime.UTC),
        )

    def test_delete_tv(self):
        """Test the deletion of a tv through views."""
        self.assertEqual(TV.objects.filter(user=self.user).count(), 1)
        tv_obj = TV.objects.get(user=self.user)

        self.client.post(
            reverse("media_delete"),
            data={
                "instance_id": tv_obj.id,
                "media_type": MediaTypes.TV.value,
            },
        )

        self.assertEqual(Movie.objects.filter(user=self.user).count(), 0)

    def test_delete_season(self):
        """Test the deletion of a season through views."""
        self.client.post(
            reverse(
                "media_delete",
            ),
            data={"instance_id": self.season.id, "media_type": MediaTypes.SEASON.value},
        )

        self.assertEqual(Season.objects.filter(user=self.user).count(), 0)
        self.assertEqual(
            Episode.objects.filter(related_season__user=self.user).count(),
            0,
        )

    def test_cannot_delete_another_users_media(self):
        """Test users cannot delete another user's media by instance ID."""
        item = Item.objects.create(
            media_id="10494",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Perfect Blue",
            image="http://example.com/image.jpg",
        )
        movie = Movie.objects.create(
            item=item,
            user=self.external_user,
            progress=0,
            status=Status.PLANNING.value,
        )

        response = self.client.post(
            reverse("media_delete"),
            data={
                "instance_id": movie.id,
                "media_type": MediaTypes.MOVIE.value,
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Movie.objects.filter(id=movie.id).exists())

    def test_unwatch_episode(self):
        """Test unwatching of an episode through views."""
        self.client.post(
            reverse("media_delete"),
            data={
                "instance_id": self.episode.id,
                "media_type": MediaTypes.EPISODE.value,
            },
        )

        self.assertEqual(
            Episode.objects.filter(related_season__user=self.user).count(),
            0,
        )

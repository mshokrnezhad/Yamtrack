from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app.models import (
    TV,
    Item,
    ItemRating,
    MediaTypes,
    Movie,
    Podcast,
    PodcastEpisode,
    Season,
    Sources,
    Status,
)
from app.score_strip import has_external_score, has_score


class ScoreStripHelperTests(TestCase):
    """Zero is a score. Blanks and dashes are not."""

    def test_zero_is_present_and_placeholders_are_missing(self):
        """Keep a real zero and hide empty public-score placeholders."""
        self.assertTrue(has_score(0))
        self.assertTrue(has_score(Decimal("0.0")))
        self.assertFalse(has_score(None))
        self.assertFalse(has_score(""))
        self.assertFalse(has_score("\u2013"))
        self.assertFalse(has_score("N/A"))
        self.assertTrue(has_external_score(8.1, 12))
        self.assertFalse(has_external_score(0, 0))
        self.assertFalse(has_external_score(0.0, 4))
        self.assertFalse(has_external_score(8.1, 0))
        self.assertFalse(has_external_score(None, 10))
        self.assertTrue(has_score(0))


class ScoreStripPageTests(TestCase):
    """The shared strip sits under the title on every detail view."""

    def setUp(self):
        """Log in a viewer."""
        self.user = get_user_model().objects.create_user(
            username="strip",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="strip", password="test-pass")  # noqa: S106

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

    def _assert_strip_under_title(self, response):
        html = response.content.decode()
        self.assertIn('class="detail-score-strip"', html)
        self.assertIn('dir="ltr"', html)
        self.assertLess(
            html.index('class="detail-title"'),
            html.index("detail-score-strip"),
        )
        if 'class="detail-genres"' in html:
            self.assertLess(
                html.index("detail-score-strip"),
                html.index('class="detail-genres"'),
            )
        self.assertNotIn("YOUR SCORE", html)
        self.assertNotIn("PUBLIC SCORE", html)
        self.assertNotIn("TMDB SCORE", html)

    @patch("app.providers.services.get_media_metadata")
    def test_movie_strip_shows_personal_and_present_public_scores(self, mock_metadata):
        """Movies use the compact strip and hide missing sources."""
        mock_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/movie.jpg",
            "synopsis": "A movie",
            "score": 8.1,
            "score_count": 12,
            "max_progress": 1,
            "genres": ["Drama"],
        }
        item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image="http://example.com/movie.jpg",
        )
        Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.COMPLETED.value,
            score=0,
        )
        ItemRating.objects.create(
            item=item,
            imdb_value=Decimal("8.3"),
            imdb_normalized=Decimal("83.0"),
            tmdb_value=Decimal("8.1"),
            tmdb_normalized=Decimal("81.0"),
            ratings_updated_at=timezone.now(),
        )

        response = self._details(
            MediaTypes.MOVIE.value,
            Sources.TMDB.value,
            "238",
            "test-movie",
        )
        html = response.content.decode()
        self._assert_strip_under_title(response)
        self.assertIn("score-pill-personal", html)
        self.assertIn(">0/10</span>", html)
        self.assertIn("IMDb", html)
        self.assertIn("8.3/10", html)
        self.assertEqual(html.count("score-pill-tmdb"), 1)
        self.assertNotIn("score-pill-letterboxd", html)
        self.assertNotIn("Rotten Tomatoes", html)
        self.assertIn("letterboxd-action", html)

    @patch("app.providers.services.get_media_metadata")
    def test_tv_season_and_episode_pages_share_the_strip(self, mock_metadata):
        """TV, season, and episode pages all render the same strip component."""
        mock_metadata.side_effect = lambda media_type, *_args, **_kwargs: {
            "tv": {
                "media_id": "1668",
                "title": "Test Show",
                "media_type": MediaTypes.TV.value,
                "source": Sources.TMDB.value,
                "image": "http://example.com/tv.jpg",
                "synopsis": "A show",
                "score": 8.0,
                "score_count": 20,
                "related": {"seasons": []},
            },
            "tv_with_seasons": {
                "season/1": {
                    "title": "Test Show",
                    "season_title": "Season 1",
                    "media_id": "1668",
                    "media_type": MediaTypes.SEASON.value,
                    "source": Sources.TMDB.value,
                    "season_number": 1,
                    "image": "http://example.com/season.jpg",
                    "synopsis": "Season",
                    "score": 7.4,
                    "score_count": 9,
                    "episodes": [
                        {
                            "episode_number": 1,
                            "name": "Pilot",
                            "air_date": "2001-01-01",
                            "overview": "Start",
                            "still_path": None,
                            "runtime": 22,
                            "vote_average": 8.2,
                            "vote_count": 3,
                        },
                    ],
                    "related": {},
                },
            },
        }[media_type]

        show = self._details(
            MediaTypes.TV.value,
            Sources.TMDB.value,
            "1668",
            "test-show",
        )
        self._assert_strip_under_title(show)
        self.assertContains(show, "Your score")
        self.assertContains(show, "TMDB")

        season = self.client.get(
            reverse(
                "season_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "title": "test-show",
                    "season_number": 1,
                },
            ),
        )
        self._assert_strip_under_title(season)
        self.assertContains(season, "7.4/10")

        episode = self.client.get(
            reverse(
                "episode_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "1668",
                    "title": "test-show",
                    "season_number": 1,
                    "episode_number": 1,
                },
            ),
        )
        self.assertEqual(episode.status_code, 200)
        self._assert_strip_under_title(episode)
        self.assertContains(episode, "TMDB")
        self.assertContains(episode, "8.2/10")
        self.assertNotContains(episode, "score-pill-personal")

    @patch("app.providers.services.get_media_metadata")
    def test_book_game_and_manual_pages_use_the_same_strip(self, mock_metadata):
        """Books, games, and manual items keep one compact strip."""
        mock_metadata.return_value = {
            "media_id": "1",
            "title": "Shared Item",
            "media_type": MediaTypes.BOOK.value,
            "source": Sources.HARDCOVER.value,
            "image": "http://example.com/book.jpg",
            "synopsis": "A book",
            "score": 8.2,
            "score_count": 40,
        }
        book = self._details(
            MediaTypes.BOOK.value,
            Sources.HARDCOVER.value,
            "1",
            "shared-item",
        )
        self._assert_strip_under_title(book)
        self.assertContains(book, "Hardcover")
        self.assertContains(book, "8.2/10")
        self.assertContains(book, "Your score")

        mock_metadata.return_value = {
            "media_id": "2",
            "title": "بازی",
            "media_type": MediaTypes.GAME.value,
            "source": Sources.IGDB.value,
            "image": "http://example.com/game.jpg",
            "synopsis": "توضیح فارسی",
            "score": 9.1,
            "score_count": 80,
        }
        game_item = Item.objects.create(
            media_id="2",
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title="بازی",
            image="http://example.com/game.jpg",
        )
        ItemRating.objects.create(
            item=game_item,
            metacritic_value=Decimal(88),
            metacritic_normalized=Decimal(88),
            ratings_updated_at=timezone.now(),
        )
        game = self._details(
            MediaTypes.GAME.value,
            Sources.IGDB.value,
            "2",
            "bazi",
        )
        self._assert_strip_under_title(game)
        self.assertContains(game, "IGDB")
        self.assertContains(game, "Metacritic")
        self.assertContains(game, 'dir="rtl"')
        html = game.content.decode()
        self.assertIn('class="detail-score-strip"', html)
        self.assertRegex(html, r'class="detail-score-strip"[^>]*dir="ltr"')

        mock_metadata.return_value = {
            "media_id": "manual-1",
            "title": "Manual Film",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.MANUAL.value,
            "image": "http://example.com/manual.jpg",
            "synopsis": "Handmade",
            "score": None,
            "score_count": None,
        }
        manual = self._details(
            MediaTypes.MOVIE.value,
            Sources.MANUAL.value,
            "manual-1",
            "manual-film",
        )
        self._assert_strip_under_title(manual)
        self.assertContains(manual, "Your score")
        self.assertNotContains(manual, "score-pill-tmdb")

    def test_podcast_and_episode_pages_show_personal_scores(self):
        """Podcast works and episodes keep a personal score pill."""
        item = Item.objects.create(
            media_id="pod-1",
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title="Strip Show",
            image="http://example.com/pod.jpg",
        )
        Podcast.objects.create(
            item=item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
            score=8,
        )
        episode = PodcastEpisode.objects.create(
            item=item,
            title="Episode One",
            guid="one",
        )
        work = self._details(
            MediaTypes.PODCAST.value,
            Sources.PODCAST.value,
            "pod-1",
            "strip-show",
        )
        self._assert_strip_under_title(work)
        self.assertContains(work, "score-pill-personal")
        self.assertContains(work, ">8/10</span>")

        detail = self.client.get(
            reverse(
                "media_details",
                args=[
                    Sources.PODCAST.value,
                    MediaTypes.PODCAST.value,
                    "pod-1",
                    "strip-show",
                ],
            )
            + f"?episode={episode.id}",
        )
        self.assertContains(detail, "score-pill-personal")
        self.assertContains(detail, "Your score")
        self.assertContains(detail, 'name="score"')

    @patch("app.providers.services.get_media_metadata")
    def test_untracked_personal_pill_opens_the_track_modal(self, mock_metadata):
        """An untracked item still offers a clickable Your score pill."""
        mock_metadata.return_value = {
            "media_id": "99",
            "title": "Untracked",
            "media_type": MediaTypes.ANIME.value,
            "source": Sources.MAL.value,
            "image": "http://example.com/anime.jpg",
            "synopsis": "Anime",
            "score": 8.7,
            "score_count": 100,
        }
        response = self._details(
            MediaTypes.ANIME.value,
            Sources.MAL.value,
            "99",
            "untracked",
        )
        self._assert_strip_under_title(response)
        self.assertContains(response, "Your score")
        self.assertContains(response, "score-track-modal")
        self.assertContains(response, "MAL")
        self.assertContains(response, "8.7/10")

    @patch("app.providers.services.get_media_metadata")
    def test_zero_provider_score_without_votes_is_hidden(self, mock_metadata):
        """TMDB's 0 placeholder stays hidden, while a personal 0 still shows."""
        mock_metadata.return_value = {
            "season/3": {
                "title": "Fallout",
                "season_title": "Season 3",
                "media_id": "106379",
                "media_type": MediaTypes.SEASON.value,
                "source": Sources.TMDB.value,
                "season_number": 3,
                "image": "http://example.com/season.jpg",
                "synopsis": "Season",
                "score": 0,
                "score_count": 0,
                "episodes": [],
                "related": {},
            },
        }
        item = Item.objects.create(
            media_id="106379",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Fallout",
            image="http://example.com/season.jpg",
            season_number=3,
        )
        tv_item = Item.objects.create(
            media_id="106379",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Fallout",
            image="http://example.com/tv.jpg",
        )
        tv = TV.objects.create(
            item=tv_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        Season.objects.create(
            item=item,
            user=self.user,
            related_tv=tv,
            status=Status.IN_PROGRESS.value,
            score=0,
        )
        response = self.client.get(
            reverse(
                "season_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_id": "106379",
                    "title": "fallout",
                    "season_number": 3,
                },
            ),
        )
        html = response.content.decode()
        self._assert_strip_under_title(response)
        self.assertIn(">0/10</span>", html)
        self.assertNotIn("score-pill-tmdb", html)
        self.assertNotIn("TMDB 0", html)

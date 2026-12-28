from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import (
    TV,
    Book,
    Game,
    Item,
    MediaTypes,
    Movie,
    Podcast,
    PodcastEpisode,
    PodcastEpisodeStatus,
    PodcastMetadata,
    Season,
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

    def test_podcast_season_page_has_filter_dropdown_and_progress(self):
        """Season episode pages keep a status dropdown, pills, and progress."""
        response = self.client.get(self.detail_url + "?season=1")
        self.assertContains(response, 'id="episode-status-filter"')
        self.assertContains(response, 'id="episode-stats"')
        self.assertNotContains(response, "episode-filter-rail")
        self.assertContains(response, "episode-status-pill")
        self.assertContains(response, "In progress")
        self.assertContains(response, 'class="episode-progress-bar"')
        self.assertContains(response, 'aria-valuenow="45"')

        home = self.client.get(self.detail_url)
        self.assertContains(home, "season-progress-bar")
        self.assertContains(home, "0 / 2")
        self.assertContains(home, 'id="episode-stats"')
        self.assertNotContains(home, 'class="podcast-stats')

        tiles = self.client.get(self.detail_url + "?view=tile")
        self.assertContains(tiles, "episode-tile-status")
        self.assertNotContains(tiles, "season-progress-bar")

    def test_empty_episode_filter_offers_show_all(self):
        """A filter with no matches keeps the dropdown and a reset link."""
        response = self.client.get(
            self.detail_url + "?season=1&episode_status=Dropped",
        )
        self.assertContains(response, "No episodes match this filter.")
        self.assertContains(response, "Show all episodes")
        self.assertContains(response, 'id="episode-status-filter"')
        self.assertContains(response, "season=1")
        self.assertEqual(response.context["episode_status"], "Dropped")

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
        self.assertContains(response, "podcast-title-refresh")
        self.assertContains(response, "Refresh RSS")
        self.assertNotContains(response, "Refreshing…")
        html = response.content.decode()
        self.assertLess(
            html.index("podcast-title-refresh"),
            html.index('class="detail-title"'),
        )
        self.assertLess(
            html.index('class="detail-title"'),
            html.index('id="score-strip"'),
        )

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
        """TV episode pages keep the top prev/next bar only."""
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
        self.assertNotContains(response, "episode-nav-bottom")
        self.assertContains(response, "Next →")
        self.assertContains(response, "<bdi>Season 1</bdi>")
        self.assertContains(response, 'class="personal-status"')
        self.assertContains(response, "personal-status-pill")
        html = response.content.decode()
        self.assertLess(html.index("Next →"), html.index("Track Episode"))
        self.assertLess(html.index("Track Episode"), html.index("Actions"))

    def test_mobile_section_nav_renders_for_authenticated_users(self):
        """Authenticated pages expose the one-tap mobile section bar."""
        urls = [
            reverse("dashboard"),
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value]),
            reverse("medialist", args=[self.user.username, MediaTypes.TV.value]),
            reverse("medialist", args=[self.user.username, MediaTypes.BOOK.value]),
            reverse("medialist", args=[self.user.username, MediaTypes.GAME.value]),
            reverse("medialist", args=[self.user.username, MediaTypes.PODCAST.value]),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="mobile-section-nav"')
                self.assertContains(response, 'dir="ltr"')
                self.assertContains(response, "mobile-section-nav-link")
                self.assertContains(response, reverse("dashboard_movies"))
                self.assertContains(response, reverse("dashboard_series"))
                self.assertContains(response, reverse("dashboard_books"))
                self.assertContains(response, reverse("dashboard_games"))
                self.assertContains(response, reverse("dashboard_podcasts"))

    def test_desktop_sidebar_collapses_inactive_sections(self):
        """The active library section stays expanded and others start collapsed."""
        response = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.MOVIE.value]),
        )
        self.assertContains(response, "sidebar-section-toggle")
        self.assertContains(response, 'aria-label="Toggle section lists"')
        html = response.content.decode()
        self.assertEqual(html.count("sidebar-section-rows is-collapsed"), 4)
        self.assertIn('sidebar-section-rows"', html)
        self.assertContains(response, "sidebar-movie")

        series = self.client.get(reverse("dashboard_series"))
        series_html = series.content.decode()
        self.assertEqual(series_html.count("sidebar-section-rows is-collapsed"), 4)

    def test_section_lists_render_applied_filters_and_url_sync(self):
        """Library lists keep filter chips and HTMX URL replacement."""
        media_types = (
            MediaTypes.MOVIE.value,
            MediaTypes.TV.value,
            MediaTypes.BOOK.value,
            MediaTypes.GAME.value,
            MediaTypes.PODCAST.value,
        )
        for media_type in media_types:
            with self.subTest(media_type=media_type):
                response = self.client.get(
                    reverse("medialist", args=[self.user.username, media_type])
                    + "?status=In progress&search=batman",
                )
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "app/views/section_list.html")
                self.assertContains(response, 'class="applied-filters"')
                self.assertContains(response, "Applied Filters")
                self.assertContains(response, "Clear all")
                self.assertContains(response, 'hx-replace-url="true"')
                self.assertContains(response, "yamtrack-scroll:")
                self.assertContains(response, "Status:")
                self.assertContains(response, "Search:")

    @patch("app.providers.services.get_media_metadata")
    def test_personal_status_renders_on_shared_detail_views(self, mock_get_metadata):
        """Detail pages keep interactive status controls and compact progress."""
        mock_get_metadata.return_value = {
            "title": "Test TV Show",
            "media_id": "1668",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "image": "http://example.com/image.jpg",
            "synopsis": "A show",
            "related": {"seasons": []},
            "details": {},
        }
        tv_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Test TV Show",
            image="http://example.com/image.jpg",
        )
        TV.objects.create(
            item=tv_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
        work = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.TMDB.value,
                    "media_type": MediaTypes.TV.value,
                    "media_id": "1668",
                    "title": "test-tv-show",
                },
            ),
        )
        self.assertTemplateUsed(work, "app/views/work_detail.html")
        self.assertContains(work, "In Progress")
        self.assertContains(work, 'id="detail-track"')
        self.assertNotContains(work, "personal-status-pill")

        podcast_work = self.client.get(self.detail_url)
        self.assertTemplateUsed(podcast_work, "app/views/work_detail.html")
        self.assertContains(podcast_work, "In Progress")
        self.assertContains(podcast_work, 'id="detail-track"')
        self.assertNotContains(podcast_work, "personal-status-pill")

        podcast_season = self.client.get(self.detail_url + "?season=1")
        self.assertTemplateUsed(podcast_season, "app/views/season_detail.html")
        self.assertContains(podcast_season, 'id="episode-stats"')
        self.assertContains(podcast_season, "Unstarted")
        self.assertNotContains(
            podcast_season,
            'class="personal-status personal-status-count"',
        )
        self.assertNotContains(podcast_season, "personal-status-pill")

        movie_item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image="http://example.com/movie.jpg",
        )
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/movie.jpg",
            "synopsis": "A movie",
            "max_progress": 1,
        }
        Movie.objects.create(
            item=movie_item,
            user=self.user,
            status=Status.COMPLETED.value,
            progress=1,
        )
        movie = self.client.get(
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
        self.assertTemplateUsed(movie, "app/views/item_detail.html")
        self.assertContains(movie, "Completed")
        self.assertContains(movie, 'id="detail-track"')
        self.assertNotContains(movie, "personal-status-pill")

        book_item = Item.objects.create(
            media_id="book-1",
            source=Sources.HARDCOVER.value,
            media_type=MediaTypes.BOOK.value,
            title="Test Book",
            image="http://example.com/book.jpg",
        )
        mock_get_metadata.return_value = {
            "media_id": "book-1",
            "title": "Test Book",
            "media_type": MediaTypes.BOOK.value,
            "source": Sources.HARDCOVER.value,
            "image": "http://example.com/book.jpg",
            "synopsis": "A book",
            "max_progress": 60,
        }
        Book.objects.create(
            item=book_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
            progress=53,
        )
        book = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.HARDCOVER.value,
                    "media_type": MediaTypes.BOOK.value,
                    "media_id": "book-1",
                    "title": "test-book",
                },
            ),
        )
        self.assertContains(
            book,
            'class="personal-status personal-status-count"',
        )
        self.assertContains(book, "53")
        self.assertContains(book, "In Progress")
        self.assertNotContains(book, "personal-status-pill")

        game_item = Item.objects.create(
            media_id="game-1",
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title="Test Game",
            image="http://example.com/game.jpg",
        )
        Game.objects.create(
            item=game_item,
            user=self.user,
            status=Status.PLANNING.value,
        )
        mock_get_metadata.return_value = {
            "media_id": "game-1",
            "title": "Test Game",
            "media_type": MediaTypes.GAME.value,
            "source": Sources.IGDB.value,
            "image": "http://example.com/game.jpg",
            "synopsis": "A game",
        }
        game = self.client.get(
            reverse(
                "media_details",
                kwargs={
                    "source": Sources.IGDB.value,
                    "media_type": MediaTypes.GAME.value,
                    "media_id": "game-1",
                    "title": "test-game",
                },
            ),
        )
        self.assertContains(game, "Planning")
        self.assertContains(game, 'id="detail-track"')
        self.assertNotContains(game, "personal-status-pill")

    @patch("app.services.dominant_color._load_image_bytes", return_value=None)
    @patch("app.providers.services.get_media_metadata")
    @patch("app.providers.tmdb.process_episodes")
    def test_tv_season_detail_shows_personal_status(
        self,
        mock_process_episodes,
        mock_get_metadata,
        _mock_image,
    ):
        """TV season pages show compact watched stats near the title."""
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
            "related": {
                "seasons": [
                    {
                        "media_id": "1668",
                        "title": "Test TV Show",
                        "season_title": "Season 1",
                        "season_number": 1,
                        "media_type": MediaTypes.SEASON.value,
                        "source": Sources.TMDB.value,
                        "image": "http://example.com/season.jpg",
                    },
                ],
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
        ]
        season_item = Item.objects.create(
            media_id="1668",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            title="Test TV Show",
            image="http://example.com/season.jpg",
            season_number=1,
        )
        Season.objects.create(
            item=season_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )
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
        self.assertTemplateUsed(response, "app/views/season_detail.html")
        self.assertContains(response, 'id="episode-stats"')
        self.assertContains(response, "Watched")
        self.assertContains(response, "Unwatched")
        self.assertNotContains(
            response,
            'class="personal-status personal-status-count"',
        )
        self.assertContains(response, "In Progress")
        self.assertContains(response, 'class="detail-status-menu')
        self.assertContains(response, 'data-status="Completed"')
        self.assertNotContains(response, "Add new entry")
        self.assertNotContains(response, "personal-status-pill")
        html = response.content.decode()
        self.assertIn('class="detail-title-row"', html)
        self.assertLess(
            html.index('class="detail-title"'),
            html.index("detail-season-picker"),
        )
        self.assertLess(
            html.index("detail-season-picker"),
            html.index('id="score-strip"'),
        )
        self.assertRegex(
            html,
            r'<h1 class="detail-title"[^>]*>\s*Season 1\s*</h1>',
        )
        self.assertContains(response, 'class="episode-list-heading"')
        self.assertContains(response, "Episodes")
        self.assertNotContains(response, "podcast-season-heading")
        self.assertNotContains(response, "detail-tabs-host")
        self.assertNotContains(response, "detail-section-tabs")
        self.assertContains(response, "episode-toolbar-sort")
        self.assertContains(response, "episode-toolbar-secondary")

    @patch("app.providers.services.get_media_metadata")
    def test_item_detail_shows_sections_as_cards(self, mock_get_metadata):
        """Movie pages show cast and related sections as separate cards."""
        mock_get_metadata.return_value = {
            "media_id": "238",
            "title": "Test Movie",
            "media_type": MediaTypes.MOVIE.value,
            "source": Sources.TMDB.value,
            "image": "http://example.com/movie.jpg",
            "synopsis": "A movie",
            "max_progress": 1,
            "cast": [
                {"name": "Actor", "role": "Lead", "image": "http://example.com/a.jpg"}
            ],
            "related": {
                "recommendations": [
                    {
                        "media_id": "239",
                        "title": "Other Movie",
                        "media_type": MediaTypes.MOVIE.value,
                        "source": Sources.TMDB.value,
                        "image": "http://example.com/other.jpg",
                    },
                ],
            },
            "details": {"release_date": "2024-04-10"},
            "external_links": {
                "IMDb": "https://www.imdb.com/title/tt0111161/",
                "TVDB": "https://thetvdb.com/movies/test",
            },
        }
        movie_item = Item.objects.create(
            media_id="238",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Test Movie",
            image="http://example.com/movie.jpg",
        )
        Movie.objects.create(
            item=movie_item,
            user=self.user,
            status=Status.COMPLETED.value,
            progress=1,
        )
        movie = self.client.get(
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
        self.assertNotContains(movie, "detail-tabs-host")
        self.assertNotContains(movie, "detail-section-tabs")
        self.assertContains(movie, "Cast")
        self.assertContains(movie, "Recommendations")
        self.assertContains(movie, "detail-sidebar-date")
        self.assertContains(movie, "detail-sidebar-links")
        self.assertContains(movie, "IMDb")
        self.assertContains(movie, "TVDB")
        self.assertNotContains(
            movie,
            'class="block text-sm text-gray-200 hover:text-indigo-400',
        )

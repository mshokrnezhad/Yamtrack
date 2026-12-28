from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import Item, MediaTypes, Podcast, Sources, Status
from lists.models import CustomList

METADATA = {
    "title": "Test",
    "image": "http://example.com/a.jpg",
    "max_progress": None,
}


class DashboardPodcastTests(TestCase):
    """Podcast dashboard rows, sidebar, home chooser, and existing dashboards."""

    def setUp(self):
        """Log in and keep podcast saves off the network."""
        self.user = get_user_model().objects.create_user(
            username="pods",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="pods", password="test-pass")  # noqa: S106
        self.metadata = patch(
            "app.providers.services.get_media_metadata",
            return_value=METADATA,
        )
        self.releases = patch("app.models.Item.fetch_releases")
        self.metadata.start()
        self.releases.start()
        self.addCleanup(self.metadata.stop)
        self.addCleanup(self.releases.stop)

    def test_rows_follow_status_and_hide_empty(self):
        """Status rows appear only when they have podcasts."""
        self._podcast("now", "Listening", Status.IN_PROGRESS.value)
        self._podcast("plan", "Planned", Status.PLANNING.value)
        self._podcast("done", "Done", Status.COMPLETED.value)
        response = self.client.get(reverse("dashboard_podcasts"))
        self.assertEqual(response.status_code, 200)
        titles = [str(row["title"]) for row in response.context["rows"]]
        self.assertEqual(titles, ["Listening now", "Planning", "Completed"])
        self.assertNotIn("Paused", titles)
        page = self.client.get(reverse("dashboard_row", args=["listening-now"]))
        self.assertEqual(page.context["back_url"], reverse("dashboard_podcasts"))
        self.assertEqual(
            [entry.item.title for entry in page.context["entries"]],
            ["Listening"],
        )

    def test_favorites_row(self):
        """Favorites lists podcasts on the Favorites custom list."""
        podcast = self._podcast("fav", "Starred", Status.PLANNING.value)
        shelf = CustomList.objects.create(name="Favorites", owner=self.user)
        shelf.items.add(podcast.item)
        response = self.client.get(reverse("dashboard_podcasts"))
        titles = [str(row["title"]) for row in response.context["rows"]]
        self.assertIn("Favorites", titles)
        self.assertIn("Planning", titles)

    def test_dashboard_uses_portrait_podcast_posters(self):
        """Podcast dashboard cards use the same 2:3 poster crop as other media."""
        self._podcast("art", "Portrait Cast", Status.PLANNING.value)
        response = self.client.get(reverse("dashboard_podcasts"))
        self.assertContains(response, "aspect-2/3")
        self.assertContains(response, "podcast-poster-contain")
        listing = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.PODCAST.value]),
        )
        self.assertContains(listing, "aspect-2/3")
        self.assertContains(listing, "podcast-poster-contain")

    def test_chooser_sidebar_and_existing_dashboards(self):
        """Home links to Podcasts, and the other dashboards still render."""
        home = self.client.get(reverse("dashboard"))
        self.assertContains(home, f'href="{reverse("dashboard_podcasts")}"')
        self.assertContains(home, "Podcasts")
        movies = self.client.get(reverse("dashboard_movies"))
        series = self.client.get(reverse("dashboard_series"))
        games = self.client.get(reverse("dashboard_games"))
        books = self.client.get(reverse("dashboard_books"))
        self.assertEqual(movies.status_code, 200)
        self.assertEqual(series.status_code, 200)
        self.assertEqual(games.status_code, 200)
        self.assertEqual(books.status_code, 200)
        self.assertContains(movies, "Movies")
        self.assertContains(series, "Series")
        self.assertContains(games, "Games")
        self.assertContains(books, "Books")

    def _podcast(self, media_id, title, status):
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title=title,
            image="http://example.com/a.jpg",
        )
        return Podcast.objects.create(item=item, user=self.user, status=status)

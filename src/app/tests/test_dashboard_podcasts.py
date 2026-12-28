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
    Sources,
    Status,
)
from lists.models import CustomList

METADATA = {
    "title": "Test",
    "image": "http://example.com/a.jpg",
    "max_progress": None,
}
ROW_KEYS = (
    "favorite-podcasts",
    "subscribed-listened",
    "subscribed-unlistened",
)
LEGACY_KEYS = (
    "listening-now",
    "planning-podcasts",
    "completed-podcasts",
    "paused-podcasts",
    "dropped-podcasts",
)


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
        self.favorites = CustomList.objects.create(name="Favorites", owner=self.user)

    def test_dashboard_shows_only_the_three_exclusive_rows(self):
        """Podcasts opens on Favorites, Listened, then Unlistened."""
        favorite = self._podcast("fav", "Starred", Status.PLANNING.value)
        self.favorites.items.add(favorite.item)
        self._podcast("now", "Listening", Status.IN_PROGRESS.value)
        self._podcast("plan", "Planned", Status.PLANNING.value)
        self._podcast("done", "FC360", Status.COMPLETED.value)
        self._podcast("foot", "Football360", Status.COMPLETED.value)
        self._podcast("pause", "Paused Show", Status.PAUSED.value)
        self._podcast("drop", "Dropped Show", Status.DROPPED.value)

        response = self.client.get(reverse("dashboard_podcasts"))
        self.assertEqual(response.status_code, 200)
        titles = [str(row["title"]) for row in response.context["rows"]]
        self.assertEqual(
            titles,
            ["Favorites", "Subscribed & Listened", "Subscribed · Unlistened"],
        )
        self.assertEqual(self._row_titles(response, "Favorites"), ["Starred"])
        self.assertEqual(
            self._row_titles(response, "Subscribed & Listened"),
            ["Listening"],
        )
        self.assertEqual(
            self._row_titles(response, "Subscribed · Unlistened"),
            ["Planned"],
        )
        html = response.content.decode()
        for hidden in ("FC360", "Football360", "Paused Show", "Dropped Show"):
            self.assertNotIn(hidden, html)
        for old in ("Listening now", "Completed", "Paused", "Dropped"):
            self.assertNotIn(old, titles)

    def test_rows_are_mutually_exclusive(self):
        """A podcast appears in at most one of the three dashboard rows."""
        favorite_now = self._podcast("fn", "Fav Now", Status.IN_PROGRESS.value)
        favorite_plan = self._podcast("fp", "Fav Plan", Status.PLANNING.value)
        favorite_done = self._podcast("fd", "Fav Done", Status.COMPLETED.value)
        self.favorites.items.add(
            favorite_now.item,
            favorite_plan.item,
            favorite_done.item,
        )
        self._podcast("ln", "Listened", Status.IN_PROGRESS.value)
        started = self._podcast("st", "Started Plan", Status.PLANNING.value)
        self._listen(started, Status.COMPLETED.value)
        self._podcast("ul", "Unlistened", Status.PLANNING.value)
        self._podcast("done", "Done", Status.COMPLETED.value)
        self._podcast("pause", "Paused", Status.PAUSED.value)
        self._listen(
            self._podcast("pd", "Paused Heard", Status.PAUSED.value),
            Status.IN_PROGRESS.value,
        )

        rows = {
            str(row["title"]): [media.item.title for media in row["media"]]
            for row in self.client.get(reverse("dashboard_podcasts")).context["rows"]
        }
        self.assertEqual(
            rows["Favorites"],
            ["Fav Done", "Fav Now", "Fav Plan"],
        )
        self.assertEqual(rows["Subscribed & Listened"], ["Started Plan", "Listened"])
        self.assertEqual(rows["Subscribed · Unlistened"], ["Unlistened"])
        seen = [title for titles in rows.values() for title in titles]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertNotIn("Done", seen)
        self.assertNotIn("Paused", seen)
        self.assertNotIn("Paused Heard", seen)

    def test_rows_sort_by_latest_episode_then_title(self):
        """Each row sorts by newest episode date, undated last, then title."""
        older = self._podcast("old", "Older", Status.IN_PROGRESS.value)
        newer = self._podcast("new", "Newer", Status.IN_PROGRESS.value)
        tied_b = self._podcast("tb", "Beta", Status.IN_PROGRESS.value)
        tied_a = self._podcast("ta", "Alpha", Status.IN_PROGRESS.value)
        undated = self._podcast("nd", "No Date", Status.IN_PROGRESS.value)
        self._episode(older, date(2024, 1, 1))
        self._episode(newer, date(2025, 6, 1))
        self._episode(tied_a, date(2025, 1, 1))
        self._episode(tied_b, date(2025, 1, 1))
        self._episode(undated, None)

        fav_old = self._podcast("fo", "Fav Old", Status.PLANNING.value)
        fav_new = self._podcast("fn", "Fav New", Status.COMPLETED.value)
        self.favorites.items.add(fav_old.item, fav_new.item)
        self._episode(fav_old, date(2023, 1, 1))
        self._episode(fav_new, date(2026, 1, 1))

        plan_old = self._podcast("po", "Plan Old", Status.PLANNING.value)
        plan_new = self._podcast("pn", "Plan New", Status.PLANNING.value)
        self._episode(plan_old, date(2022, 1, 1))
        self._episode(plan_new, date(2024, 12, 1))

        response = self.client.get(reverse("dashboard_podcasts"))
        self.assertEqual(
            self._row_titles(response, "Favorites"),
            ["Fav New", "Fav Old"],
        )
        self.assertEqual(
            self._row_titles(response, "Subscribed & Listened"),
            ["Newer", "Alpha", "Beta", "Older", "No Date"],
        )
        self.assertEqual(
            self._row_titles(response, "Subscribed · Unlistened"),
            ["Plan New", "Plan Old"],
        )

    def test_favorites_membership_moves_a_podcast_to_row_one(self):
        """Adding or removing Favorites moves the podcast without duplicating it."""
        podcast = self._podcast("mv", "Movable", Status.IN_PROGRESS.value)
        self._episode(podcast, date(2025, 3, 1))

        before = self.client.get(reverse("dashboard_podcasts"))
        self.assertEqual(
            self._row_titles(before, "Subscribed & Listened"),
            ["Movable"],
        )
        self.assertNotIn(
            "Favorites",
            [str(row["title"]) for row in before.context["rows"]],
        )

        self.favorites.items.add(podcast.item)
        starred = self.client.get(reverse("dashboard_podcasts"))
        self.assertEqual(self._row_titles(starred, "Favorites"), ["Movable"])
        titles = [str(row["title"]) for row in starred.context["rows"]]
        self.assertEqual(titles, ["Favorites"])
        self.assertEqual(
            self._see_all_titles("favorite-podcasts"),
            ["Movable"],
        )
        self.assertEqual(self._see_all_titles("subscribed-listened"), [])

        self.favorites.items.remove(podcast.item)
        restored = self.client.get(reverse("dashboard_podcasts"))
        self.assertEqual(
            [str(row["title"]) for row in restored.context["rows"]],
            ["Subscribed & Listened"],
        )
        self.assertEqual(
            self._row_titles(restored, "Subscribed & Listened"),
            ["Movable"],
        )

    def test_completed_podcasts_stay_out_of_listened_and_unlistened(self):
        """Completed, paused, and dropped shows stay off rows 2 and 3."""
        done = self._podcast("fc", "FC360", Status.COMPLETED.value)
        self._listen(done, Status.COMPLETED.value)
        self._podcast("fb", "Football360", Status.COMPLETED.value)
        paused = self._podcast("pz", "On Hold", Status.PAUSED.value)
        self._listen(paused, Status.COMPLETED.value)
        dropped = self._podcast("dr", "Abandoned", Status.DROPPED.value)
        self._listen(dropped, Status.IN_PROGRESS.value)
        self._podcast("ok", "Still Going", Status.IN_PROGRESS.value)

        response = self.client.get(reverse("dashboard_podcasts"))
        self.assertEqual(
            self._row_titles(response, "Subscribed & Listened"),
            ["Still Going"],
        )
        self.assertNotIn(
            "Subscribed · Unlistened",
            [str(row["title"]) for row in response.context["rows"]],
        )
        html = response.content.decode()
        for hidden in ("FC360", "Football360", "On Hold", "Abandoned"):
            self.assertNotIn(hidden, html)

        listing = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.PODCAST.value]),
            {"status": Status.COMPLETED.value},
        )
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "FC360")
        self.assertContains(listing, "Football360")
        self.assertNotContains(listing, "Still Going")

    def test_see_all_pages_match_dashboard_rows(self):
        """Each See all page uses the same queryset and latest-episode order."""
        favorite = self._podcast("fv", "Starred", Status.IN_PROGRESS.value)
        self.favorites.items.add(favorite.item)
        self._episode(favorite, date(2024, 5, 1))
        newer = self._podcast("nw", "Newer", Status.IN_PROGRESS.value)
        older = self._podcast("od", "Older", Status.IN_PROGRESS.value)
        self._episode(newer, date(2025, 8, 1))
        self._episode(older, date(2024, 2, 1))
        planned = self._podcast("pl", "Queued", Status.PLANNING.value)
        self._episode(planned, date(2025, 1, 1))
        self._podcast("dn", "Finished", Status.COMPLETED.value)

        dashboard = self.client.get(reverse("dashboard_podcasts"))
        expected = {
            "favorite-podcasts": ["Starred"],
            "subscribed-listened": ["Newer", "Older"],
            "subscribed-unlistened": ["Queued"],
        }
        row_titles = {
            "favorite-podcasts": "Favorites",
            "subscribed-listened": "Subscribed & Listened",
            "subscribed-unlistened": "Subscribed · Unlistened",
        }
        for key in ROW_KEYS:
            page = self.client.get(reverse("dashboard_row", args=[key]))
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.context["back_url"], reverse("dashboard_podcasts"))
            self.assertEqual(
                [entry.item.title for entry in page.context["entries"]],
                expected[key],
            )
            self.assertEqual(
                self._row_titles(dashboard, row_titles[key]),
                expected[key],
            )
            self.assertContains(
                dashboard,
                f'href="{reverse("dashboard_row", args=[key])}"',
            )

        for key in LEGACY_KEYS:
            legacy = self.client.get(reverse("dashboard_row", args=[key]))
            self.assertEqual(legacy.status_code, 200)
            self.assertEqual(legacy.context["back_url"], reverse("dashboard_podcasts"))

        completed = self.client.get(
            reverse("dashboard_row", args=["completed-podcasts"]),
        )
        self.assertEqual(
            [entry.item.title for entry in completed.context["entries"]],
            ["Finished"],
        )

    def test_dashboard_uses_portrait_podcast_posters(self):
        """Podcast dashboard cards use the same 2:3 poster crop as other media."""
        self._podcast("art", "Portrait Cast", Status.PLANNING.value)
        response = self.client.get(reverse("dashboard_podcasts"))
        self.assertContains(response, "aspect-2/3")
        self.assertContains(response, "media-poster-contain")
        listing = self.client.get(
            reverse("medialist", args=[self.user.username, MediaTypes.PODCAST.value]),
        )
        self.assertContains(listing, "aspect-2/3")
        self.assertContains(listing, "media-poster-contain")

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
        podcasts = self.client.get(reverse("dashboard_podcasts"))
        self.assertContains(
            podcasts,
            f'href="{reverse("dashboard_row", args=["favorite-podcasts"])}"',
        )
        self.assertContains(
            podcasts,
            f'href="{reverse("dashboard_row", args=["subscribed-listened"])}"',
        )
        self.assertContains(
            podcasts,
            f'href="{reverse("dashboard_row", args=["subscribed-unlistened"])}"',
        )

    def _podcast(self, media_id, title, status):
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title=title,
            image="http://example.com/a.jpg",
        )
        return Podcast.objects.create(item=item, user=self.user, status=status)

    def _episode(self, podcast, release_date):
        return PodcastEpisode.objects.create(
            item=podcast.item,
            title=f"{podcast.item.title} episode",
            guid=f"{podcast.item.media_id}-ep",
            release_date=release_date,
        )

    def _listen(self, podcast, status):
        episode = self._episode(podcast, date(2024, 1, 1))
        PodcastEpisodeStatus.objects.create(
            user=self.user,
            episode=episode,
            status=status,
            progress_percent=100 if status == Status.COMPLETED.value else 40,
        )
        return episode

    def _row_titles(self, response, title):
        for row in response.context["rows"]:
            if str(row["title"]) == title:
                return [media.item.title for media in row["media"]]
        return []

    def _see_all_titles(self, key):
        page = self.client.get(reverse("dashboard_row", args=[key]))
        return [entry.item.title for entry in page.context["entries"]]

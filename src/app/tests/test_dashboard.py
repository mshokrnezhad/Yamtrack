from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import formats, timezone

from app.dashboard import (
    PAGE_SIZE,
    ROW_LIMIT,
    _continue_row,
    _list_row,
    _new_episodes_row,
    _planning_row,
    build_movie_rows,
    build_series_rows,
    complete_finished_shows,
    refresh_for_user,
)
from app.models import (
    TV,
    Episode,
    Item,
    ItemRating,
    MediaTypes,
    Movie,
    Season,
    Sources,
    Status,
)
from app.providers.services import ProviderAPIError
from app.templatetags.app_tags import compact_date
from events.models import Event
from lists.models import CustomList

METADATA = {
    "title": "Test",
    "image": "http://example.com/a.jpg",
    "max_progress": 1,
    "related": {"seasons": []},
}


class DashboardRowTests(TestCase):
    """Selection and ordering for each dashboard row."""

    def setUp(self):
        """Create two users and keep TV saves off the network."""
        self.user = get_user_model().objects.create_user(
            username="dash",
            password="test-pass",  # noqa: S106
        )
        self.other = get_user_model().objects.create_user(
            username="other",
            password="test-pass",  # noqa: S106
        )
        self.metadata = patch(
            "app.providers.services.get_media_metadata",
            return_value=METADATA,
        )
        self.releases = patch("app.models.Item.fetch_releases")
        self.metadata.start()
        self.releases.start()
        self.addCleanup(self.metadata.stop)
        self.addCleanup(self.releases.stop)

    def test_downloaded_movies_follow_public_score_and_ignore_other_lists(self):
        """The user's Downloaded movies sort by public score, nulls last."""
        own = self._list(self.user, "Downloaded")
        theirs = self._list(self.other, "Downloaded")
        high = self._movie_item("1", "High")
        low = self._movie_item("2", "Low")
        missing = self._movie_item("3", "Missing")
        untracked = self._movie_item("4", "Untracked")
        show = self._tv("5", "Show", Status.PLANNING.value)
        foreign = self._movie_item("6", "Foreign")
        self._score(high, 90, votes=5000)
        self._score(low, 40, votes=5000)
        self._score(untracked, 70, votes=5000)
        own.items.add(high, low, missing, untracked, show.item)
        theirs.items.add(foreign)
        Movie.objects.create(
            item=low,
            user=self.user,
            status=Status.COMPLETED.value,
        )

        media = _list_row(
            self.user,
            own,
            MediaTypes.MOVIE.value,
            "Top Downloaded movies",
        )["media"]

        self.assertEqual(
            [entry.item.title for entry in media],
            ["High", "Untracked", "Low", "Missing"],
        )
        self.assertIsNone(media[-1].public_rating)
        untracked_card = next(entry for entry in media if entry.item.id == untracked.id)
        self.assertIsNone(untracked_card.status)

    def test_downloaded_movies_are_one_query_for_the_items_and_one_for_tracking(self):
        """A Downloaded movie row does not look up each title on its own."""
        own = self._list(self.user, "Downloaded")
        item = self._movie_item("7", "Once")
        own.items.add(item)

        with self.assertNumQueries(2):
            _list_row(self.user, own, MediaTypes.MOVIE.value, "Top Downloaded movies")

    def test_planning_movies_sort_by_public_score_and_cap_at_ten(self):
        """Only Planning movies are included, highest score first, ten at most."""
        kept = []
        for number in range(1, ROW_LIMIT + 1):
            item = self._movie_item(str(number), f"Movie {number:02d}")
            self._score(item, number * 5, votes=5000)
            Movie.objects.create(
                item=item,
                user=self.user,
                status=Status.PLANNING.value,
            )
            kept.append(item.title)
        dropped = self._movie_item("99", "Dropped")
        self._score(dropped, 1, votes=5000)
        Movie.objects.create(
            item=dropped,
            user=self.user,
            status=Status.PLANNING.value,
        )
        completed = self._movie_item("100", "Done")
        self._score(completed, 100, votes=5000)
        Movie.objects.create(
            item=completed,
            user=self.user,
            status=Status.COMPLETED.value,
        )
        Movie.objects.create(
            item=self._movie_item("101", "Theirs"),
            user=self.other,
            status=Status.PLANNING.value,
        )

        titles = self._titles(
            _planning_row(self.user, MediaTypes.MOVIE.value, "Top Planning movies"),
        )

        self.assertEqual(titles, list(reversed(kept)))
        self.assertNotIn("Dropped", titles)
        self.assertNotIn("Done", titles)
        self.assertNotIn("Theirs", titles)

    def test_low_vote_public_score_sorts_last(self):
        """A score under the vote minimum is treated as missing."""
        popular = self._movie_item("110", "Popular")
        thin = self._movie_item("111", "Thin")
        self._score(popular, 40, votes=1000)
        self._score(thin, 90, votes=10)
        for item in (popular, thin):
            Movie.objects.create(
                item=item,
                user=self.user,
                status=Status.PLANNING.value,
            )

        titles = self._titles(
            _planning_row(self.user, MediaTypes.MOVIE.value, "Top Planning movies"),
        )

        self.assertEqual(titles, ["Popular", "Thin"])

    def test_planning_movies_use_one_query(self):
        """The Planning movie row is a single sorted query."""
        item = self._movie_item("120", "Solo")
        Movie.objects.create(item=item, user=self.user, status=Status.PLANNING.value)

        with self.assertNumQueries(1):
            _planning_row(self.user, MediaTypes.MOVIE.value, "Top Planning movies")

    def test_downloaded_tv_is_separate_from_movies(self):
        """Downloaded TV uses the same list and the same score order."""
        own = self._list(self.user, "Downloaded")
        high = self._tv("201", "High Show", Status.IN_PROGRESS.value)
        low = self._tv("202", "Low Show", Status.PLANNING.value)
        movie = self._movie_item("203", "A Movie")
        self._score(high.item, 80, votes=2000)
        self._score(low.item, 20, votes=2000)
        self._score(movie, 99, votes=2000)
        own.items.add(high.item, low.item, movie)

        titles = self._titles(
            _list_row(self.user, own, MediaTypes.TV.value, "Top Downloaded TV"),
        )

        self.assertEqual(titles, ["High Show", "Low Show"])

    def test_planning_tv_excludes_other_statuses(self):
        """Only TV the user has marked Planning is in that row."""
        planning = self._tv("210", "Plan", Status.PLANNING.value)
        started = self._tv("211", "Started", Status.IN_PROGRESS.value)
        self._score(started.item, 90, votes=2000)
        self._score(planning.item, 30, votes=2000)

        titles = self._titles(
            _planning_row(self.user, MediaTypes.TV.value, "Top Planning TV"),
        )

        self.assertEqual(titles, ["Plan"])

    def test_continue_watching_lists_half_watched_shows_by_last_watch(self):
        """Include a half-watched show, drop a finished one, and sort by last watch."""
        now = timezone.now()
        recent = self._half_watched("301", "Recent", now - timedelta(days=1))
        self._half_watched("302", "Older", now - timedelta(days=8))
        self._show_with_episode("303", "Finished", now)
        waiting = self._tv("304", "Waiting", Status.IN_PROGRESS.value)
        future = self._season(waiting, 1)
        self._air(future, 1, now + timedelta(days=3))

        row = _continue_row(self.user)

        self.assertEqual(self._titles(row), ["Recent", "Older"])
        self.assertEqual(row["media"][0].next_episode, "S1E2")
        self.assertEqual(row["media"][0].episodes_remaining, 2)
        self.assertEqual(
            row["see_all"],
            reverse("dashboard_row", args=["continue-watching"]),
        )
        recent.refresh_from_db()
        self.assertEqual(recent.status, Status.IN_PROGRESS.value)

    def test_continue_counts_aired_episodes_beyond_stored_seasons(self):
        """An unstored aired season supplies the next episode and the full count."""
        now = timezone.now()
        show = self._show_with_episode("360", "Partial", now)
        season = show.seasons.get(item__season_number=1)
        self._air(season, 2, now - timedelta(days=1))
        self._watch(season, 2, now)
        later = Item.objects.create(
            media_id=show.item.media_id,
            source=show.item.source,
            media_type=MediaTypes.SEASON.value,
            title=show.item.title,
            image=show.item.image,
            season_number=2,
        )
        for number in (1, 2, 3):
            Event.objects.create(
                item=later,
                content_number=number,
                datetime=now - timedelta(days=1),
            )
        self._show_with_episode("361", "Finished", now)

        row = _continue_row(self.user)

        self.assertEqual(self._titles(row), ["Partial"])
        self.assertEqual(row["media"][0].next_episode, "S2E1")
        self.assertEqual(row["media"][0].episodes_remaining, 3)

    def test_continue_cards_include_the_public_score(self):
        """Each continue card carries the annotated public score."""
        show = self._half_watched("311", "Scored", timezone.now())
        self._score(show.item, 80, votes=2000)

        row = _continue_row(self.user)

        self.assertEqual(len(row["media"]), 1)
        self.assertEqual(row["media"][0].public_rating, Decimal("80.0"))

    def test_finished_shows_move_to_completed_when_caught_up(self):
        """Ended or canceled shows with every aired episode watched are completed."""
        for tmdb_status in ("Ended", "Canceled"):
            with self.subTest(tmdb_status=tmdb_status):
                show = self._show_with_episode(
                    tmdb_status,
                    tmdb_status,
                    timezone.now(),
                )
                with self._tmdb_status(tmdb_status):
                    complete_finished_shows(self.user)
                show.refresh_from_db()
                self.assertEqual(show.status, Status.COMPLETED.value)

    def test_still_airing_show_stays_in_progress(self):
        """A fully watched show stays In progress and leaves Continue watching."""
        show = self._show_with_episode("340", "Airing", timezone.now())

        with self._tmdb_status("Returning Series"):
            complete_finished_shows(self.user)

        show.refresh_from_db()
        self.assertEqual(show.status, Status.IN_PROGRESS.value)
        self.assertEqual(_continue_row(self.user)["media"], [])

    def test_ended_show_with_an_unwatched_episode_stays_in_progress(self):
        """One aired episode left unwatched keeps the show In progress."""
        show = self._tv("341", "Behind", Status.IN_PROGRESS.value)
        season = self._season(show, 1)
        self._air(season, 1, timezone.now() - timedelta(days=1))

        with self._tmdb_status("Ended"):
            complete_finished_shows(self.user)

        show.refresh_from_db()
        self.assertEqual(show.status, Status.IN_PROGRESS.value)

    def test_unwatched_special_does_not_block_completion(self):
        """Season 0 does not keep an otherwise finished show In progress."""
        show = self._show_with_episode("342", "Specials", timezone.now())
        special = self._season(show, 0)
        self._air(special, 1, timezone.now() - timedelta(days=1))

        with self._tmdb_status("Ended"):
            complete_finished_shows(self.user)

        show.refresh_from_db()
        self.assertEqual(show.status, Status.COMPLETED.value)

    def test_ended_show_with_no_aired_episodes_stays_in_progress(self):
        """A show with no aired episodes is not treated as finished."""
        show = self._tv("343", "Empty", Status.IN_PROGRESS.value)

        with self._tmdb_status("Ended"):
            complete_finished_shows(self.user)

        show.refresh_from_db()
        self.assertEqual(show.status, Status.IN_PROGRESS.value)

    def test_missing_tmdb_status_leaves_the_show_in_progress(self):
        """A failed TMDB lookup does not complete the show."""
        show = self._show_with_episode("345", "Unknown", timezone.now())

        with patch(
            "app.providers.services.get_media_metadata",
            side_effect=ProviderAPIError(Sources.TMDB.value, Exception("down")),
        ):
            complete_finished_shows(self.user)

        show.refresh_from_db()
        self.assertEqual(show.status, Status.IN_PROGRESS.value)

    def test_refresh_reloads_the_calendar_before_the_status_check(self):
        """Release dates are loaded before a show can move to Completed."""
        show = self._show_with_episode("344", "Ordered", timezone.now())
        order = []

        def reload(_user):
            order.append("reload")

        def metadata(*_args, **_kwargs):
            order.append("status")
            return {**METADATA, "details": {"status": "Ended"}}

        with (
            patch("events.tasks.reload_calendar", side_effect=reload),
            patch(
                "app.providers.services.get_media_metadata",
                side_effect=metadata,
            ),
        ):
            refresh_for_user(self.user)

        self.assertEqual(order, ["reload", "status"])
        show.refresh_from_db()
        self.assertEqual(show.status, Status.COMPLETED.value)

    def _tmdb_status(self, status):
        return patch(
            "app.providers.services.get_media_metadata",
            return_value={**METADATA, "details": {"status": status}},
        )

    def test_show_without_an_aired_episode_is_not_listed(self):
        """In-progress TV with nothing aired yet stays off Continue watching."""
        show = self._tv("320", "No Dates", Status.IN_PROGRESS.value)

        self.assertEqual(_continue_row(self.user)["media"], [])

        season = self._season(show, 1)
        self._air(season, 1, timezone.now() - timedelta(days=1))

        self.assertEqual(self._titles(_continue_row(self.user)), ["No Dates"])

    def test_continue_loads_episodes_without_a_query_per_show(self):
        """Continue watching loads aired and watched episodes in bulk."""
        self._half_watched("310", "Ready", timezone.now())

        with self.assertNumQueries(3):
            _continue_row(self.user)

    def test_new_episodes_order_by_latest_air_date_not_last_watch(self):
        """A newer aired episode outranks a more recent watch. Continue does not."""
        now = timezone.now()
        older_air = self._tv("a", "Older air", Status.IN_PROGRESS.value)
        older_season = self._season(older_air, 1)
        self._air(older_season, 1, now - timedelta(days=40))
        self._watch(older_season, 1, now - timedelta(days=1))
        self._air(older_season, 2, now - timedelta(days=30))

        newer_air = self._tv("b", "Newer air", Status.IN_PROGRESS.value)
        newer_season = self._season(newer_air, 1)
        self._air(newer_season, 1, now - timedelta(days=50))
        self._watch(newer_season, 1, now - timedelta(days=20))
        self._air(newer_season, 2, now - timedelta(days=2))

        row = _new_episodes_row(self.user)

        self.assertEqual(self._titles(row), ["Newer air", "Older air"])
        self.assertGreater(
            row["media"][0].latest_aired_at,
            row["media"][1].latest_aired_at,
        )
        self.assertEqual(
            self._titles(_continue_row(self.user)),
            ["Older air", "Newer air"],
        )

    def test_new_episodes_break_air_date_ties_by_last_watch_then_title(self):
        """The same air date falls back to last watch, then title. Nulls go last."""
        now = timezone.now()
        aired = now - timedelta(days=4)
        recent = self._tv("1", "Recent watch", Status.IN_PROGRESS.value)
        recent_season = self._season(recent, 1)
        self._air(recent_season, 1, aired - timedelta(days=2))
        self._watch(recent_season, 1, now - timedelta(days=1))
        self._air(recent_season, 2, aired)
        earlier = self._tv("2", "Earlier watch", Status.IN_PROGRESS.value)
        earlier_season = self._season(earlier, 1)
        self._air(earlier_season, 1, aired - timedelta(days=3))
        self._watch(earlier_season, 1, now - timedelta(days=10))
        self._air(earlier_season, 2, aired)
        self._air(
            self._season(self._tv("3", "Zebra", Status.IN_PROGRESS.value), 1),
            1,
            aired,
        )
        self._air(
            self._season(self._tv("4", "Alpha", Status.IN_PROGRESS.value), 1),
            1,
            aired,
        )

        self.assertEqual(
            self._titles(_new_episodes_row(self.user)),
            ["Recent watch", "Earlier watch", "Alpha", "Zebra"],
        )

    def test_specials_do_not_qualify_or_affect_new_episodes(self):
        """Season 0 alone does not qualify a show or change its order or label."""
        now = timezone.now()
        specials_only = self._tv("s0", "Specials Only", Status.IN_PROGRESS.value)
        self._air(self._season(specials_only, 0), 1, now - timedelta(hours=1))
        older = self._tv("old", "Older Regular", Status.IN_PROGRESS.value)
        self._air(self._season(older, 1), 1, now - timedelta(days=5))
        real = self._tv("real", "With Special", Status.IN_PROGRESS.value)
        self._air(self._season(real, 1), 1, now - timedelta(days=10))
        self._air(self._season(real, 0), 1, now - timedelta(hours=1))

        row = _new_episodes_row(self.user)

        self.assertEqual(self._titles(row), ["Older Regular", "With Special"])
        self.assertEqual(row["media"][1].next_episode, "S1E1")
        self.assertEqual(row["media"][1].episodes_remaining, 1)

    def test_new_episodes_skip_caught_up_shows(self):
        """A show with every aired episode watched is left out."""
        now = timezone.now()
        self._show_with_episode("done", "Caught Up", now)
        kept = self._tv("kept", "Kept", Status.IN_PROGRESS.value)
        self._air(self._season(kept, 1), 1, now - timedelta(days=2))

        self.assertEqual(self._titles(_new_episodes_row(self.user)), ["Kept"])

    def test_new_episodes_skip_shows_that_are_not_in_progress(self):
        """Planning, paused, dropped, and completed shows stay off the row."""
        now = timezone.now()
        for status in (
            Status.COMPLETED.value,
            Status.PLANNING.value,
            Status.PAUSED.value,
            Status.DROPPED.value,
        ):
            show = self._tv(status, status, status)
            # A planning season does not pull the show back to In progress.
            self._air(
                self._season(show, 1, Status.PLANNING.value),
                1,
                now - timedelta(days=1),
            )
        kept = self._tv("kept", "Kept", Status.IN_PROGRESS.value)
        self._air(self._season(kept, 1), 1, now - timedelta(days=2))

        self.assertEqual(self._titles(_new_episodes_row(self.user)), ["Kept"])

    def test_future_events_do_not_select_or_order_new_episodes(self):
        """An unaired episode does not qualify a show or move it up the row."""
        now = timezone.now()
        future = self._tv("fut", "Future", Status.IN_PROGRESS.value)
        self._air(self._season(future, 1), 1, now + timedelta(days=3))
        recent = self._tv("rec", "Recent", Status.IN_PROGRESS.value)
        self._air(self._season(recent, 1), 1, now - timedelta(days=1))
        mixed = self._tv("mix", "Mixed", Status.IN_PROGRESS.value)
        season = self._season(mixed, 1)
        self._air(season, 1, now - timedelta(days=10))
        self._air(season, 2, now + timedelta(days=2))

        row = _new_episodes_row(self.user)

        self.assertEqual(self._titles(row), ["Recent", "Mixed"])
        self.assertEqual(row["media"][1].next_episode, "S1E1")
        self.assertEqual(row["media"][1].episodes_remaining, 1)
        self.assertEqual(row["media"][1].latest_aired_at, now - timedelta(days=10))

    def test_new_episode_cards_label_the_next_unwatched_aired_episode(self):
        """The card names the next aired episode, even from an unstored season."""
        now = timezone.now()
        show = self._tv("lbl", "Labeled", Status.IN_PROGRESS.value)
        season = self._season(show, 1)
        self._air(season, 1, now - timedelta(days=20))
        self._watch(season, 1, now - timedelta(days=19))
        later = Item.objects.create(
            media_id=show.item.media_id,
            source=show.item.source,
            media_type=MediaTypes.SEASON.value,
            title=show.item.title,
            image=show.item.image,
            season_number=3,
        )
        latest = now - timedelta(days=1)
        Event.objects.create(
            item=later,
            content_number=1,
            datetime=now - timedelta(days=2),
        )
        Event.objects.create(item=later, content_number=2, datetime=latest)
        Event.objects.create(
            item=later,
            content_number=3,
            datetime=now + timedelta(days=5),
        )

        row = _new_episodes_row(self.user)

        self.assertEqual(self._titles(row), ["Labeled"])
        self.assertEqual(row["media"][0].next_episode, "S3E1")
        self.assertEqual(row["media"][0].episodes_remaining, 2)
        self.assertEqual(row["media"][0].latest_aired_at, latest)
        self.assertEqual(
            row["see_all"],
            reverse("dashboard_row", args=["new-episodes"]),
        )

        self.client.login(username="dash", password="test-pass")  # noqa: S106
        page = self.client.get(reverse("dashboard_row", args=["new-episodes"]))
        dashboard = self.client.get(reverse("dashboard_series"))

        self.assertContains(page, "S3E1")
        self.assertContains(page, "2 left")
        self.assertContains(dashboard, "S3E1")
        self.assertContains(dashboard, "2 left")

    def test_new_episodes_see_all_matches_the_row(self):
        """See all keeps the row order and drops the ten-item cap."""
        self.client.login(username="dash", password="test-pass")  # noqa: S106
        now = timezone.now()
        total = ROW_LIMIT + 2
        for number in range(total):
            show = self._tv(
                f"ne{number}",
                f"Aired {number:02d}",
                Status.IN_PROGRESS.value,
            )
            self._air(self._season(show, 1), 1, now - timedelta(days=number))

        row = _new_episodes_row(self.user)
        page = self.client.get(reverse("dashboard_row", args=["new-episodes"]))
        shown = page.context["entries"]
        dashboard = self.client.get(reverse("dashboard_series"))
        expected = [f"Aired {number:02d}" for number in range(total)]

        self.assertEqual(page.status_code, 200)
        self.assertEqual(self._titles(row), expected[:ROW_LIMIT])
        self.assertEqual([entry.item.title for entry in shown], expected)
        self.assertEqual(
            [entry.item.id for entry in shown[:ROW_LIMIT]],
            [entry.item.id for entry in row["media"]],
        )
        self.assertEqual(
            [entry.next_episode for entry in shown[:ROW_LIMIT]],
            [entry.next_episode for entry in row["media"]],
        )
        self.assertEqual(
            [entry.episodes_remaining for entry in shown[:ROW_LIMIT]],
            [entry.episodes_remaining for entry in row["media"]],
        )
        self.assertEqual(shown[0].next_episode, "S1E1")
        self.assertEqual(shown[0].episodes_remaining, 1)
        self.assertContains(page, "Aired 00")
        self.assertContains(page, expected[-1])
        self.assertNotContains(dashboard, expected[ROW_LIMIT])

    def test_new_episodes_loads_in_bulk(self):
        """New episodes loads aired and watched episodes in bulk."""
        self._half_watched("ne", "Ready", timezone.now())

        with self.assertNumQueries(3):
            _new_episodes_row(self.user)

    def test_empty_rows_are_left_out(self):
        """A list row with nothing in it is omitted. Episode rows stay, in order."""
        item = self._movie_item("400", "Only")
        Movie.objects.create(item=item, user=self.user, status=Status.PLANNING.value)

        movie_titles = [row["title"] for row in build_movie_rows(self.user)]
        rows = build_series_rows(self.user)
        titles = [row["title"] for row in rows]

        self.assertEqual(movie_titles, ["Top Planning movies"])
        self.assertEqual(titles, ["Continue watching", "New episodes"])
        self.assertEqual(rows[-2]["media"], [])
        self.assertEqual(rows[-1]["media"], [])

    def test_see_all_page_matches_each_dashboard_row(self):
        """The full page starts with the same ten items, in the same order."""
        self.client.login(username="dash", password="test-pass")  # noqa: S106
        own = self._list(self.user, "Downloaded")
        extra = {}
        for number in range(ROW_LIMIT + 1):
            movie = self._movie_item(f"dm{number}", f"Downloaded movie {number:02d}")
            self._score(movie, 50 - number, votes=5000)
            own.items.add(movie)
            planned = self._movie_item(f"pm{number}", f"Planning movie {number:02d}")
            self._score(planned, 50 - number, votes=5000)
            Movie.objects.create(
                item=planned,
                user=self.user,
                status=Status.PLANNING.value,
            )
            downloaded_show = self._tv(
                f"dt{number}",
                f"Downloaded show {number:02d}",
                Status.COMPLETED.value,
            )
            self._score(downloaded_show.item, 50 - number, votes=5000)
            own.items.add(downloaded_show.item)
            planned_show = self._tv(
                f"pt{number}",
                f"Planning show {number:02d}",
                Status.PLANNING.value,
            )
            self._score(planned_show.item, 50 - number, votes=5000)
            show = self._half_watched(
                f"cw{number}",
                f"Continue show {number:02d}",
                timezone.now() - timedelta(days=number),
            )
            self._score(show.item, 80, votes=2000)
            if number == ROW_LIMIT:
                extra = {
                    "top-downloaded-movies": movie,
                    "top-planning-movies": planned,
                    "top-downloaded-tv": downloaded_show.item,
                    "top-planning-tv": planned_show.item,
                    "continue-watching": show.item,
                    "new-episodes": show.item,
                }

        pages = {
            MediaTypes.MOVIE.value: self.client.get(reverse("dashboard_movies")),
            MediaTypes.TV.value: self.client.get(reverse("dashboard_series")),
        }
        rows = {
            row["see_all"]: row["media"]
            for page in pages.values()
            for row in page.context["rows"]
        }
        for key, eleventh in extra.items():
            with self.subTest(key=key):
                dashboard = pages[eleventh.media_type]
                url = reverse("dashboard_row", args=[key])
                page = self.client.get(url)
                shown = page.context["entries"]
                row_media = rows[url]
                self.assertEqual(page.status_code, 200)
                self.assertEqual(
                    [entry.item.id for entry in shown[:ROW_LIMIT]],
                    [entry.item.id for entry in row_media],
                )
                self.assertEqual(
                    [entry.public_rating for entry in shown[:ROW_LIMIT]],
                    [entry.public_rating for entry in row_media],
                )
                self.assertEqual(len(row_media), ROW_LIMIT)
                self.assertEqual(shown[ROW_LIMIT].item.id, eleventh.id)
                self.assertContains(dashboard, f'href="{url}"')
                self.assertContains(page, eleventh.title)
                self.assertNotContains(dashboard, eleventh.title)
                if key in {"continue-watching", "new-episodes"}:
                    self.assertEqual(
                        [entry.next_episode for entry in shown[:ROW_LIMIT]],
                        [entry.next_episode for entry in row_media],
                    )
                    self.assertEqual(
                        [entry.episodes_remaining for entry in shown[:ROW_LIMIT]],
                        [entry.episodes_remaining for entry in row_media],
                    )
                    self.assertEqual(shown[ROW_LIMIT].next_episode, "S1E2")
                    self.assertContains(page, "S1E2")
                    self.assertContains(page, "2 left")
                    self.assertContains(page, "Public score")

    def test_see_all_page_loads_the_rest_in_the_same_order(self):
        """A long row keeps going on the next page, still in score order."""
        self.client.login(username="dash", password="test-pass")  # noqa: S106
        for number in range(PAGE_SIZE + 1):
            item = self._movie_item(f"p{number}", f"Plan {number:02d}")
            self._score(item, PAGE_SIZE + 1 - number, votes=5000)
            Movie.objects.create(
                item=item,
                user=self.user,
                status=Status.PLANNING.value,
            )

        row = _planning_row(self.user, MediaTypes.MOVIE.value, "Top Planning movies")
        page = self.client.get(reverse("dashboard_row", args=["top-planning-movies"]))
        titles = [entry.item.title for entry in page.context["entries"]]

        self.assertEqual(titles[:ROW_LIMIT], self._titles(row))
        self.assertEqual(titles[0], "Plan 00")
        self.assertEqual(titles[-1], f"Plan {PAGE_SIZE - 1:02d}")
        self.assertEqual(len(titles), PAGE_SIZE)

        nxt = self.client.get(
            reverse("dashboard_row", args=["top-planning-movies"]) + "?page=2",
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(
            [entry.item.title for entry in nxt.context["entries"]],
            [f"Plan {PAGE_SIZE:02d}"],
        )
        self.assertNotContains(nxt, "<h1")
        self.assertContains(nxt, f"Plan {PAGE_SIZE:02d}")

    def test_see_all_list_and_tile_toggle_keeps_year_and_pagination(self):
        """See all defaults to tiles and keeps year plus page on the other view."""
        self.client.login(username="dash", password="test-pass")  # noqa: S106
        for number in range(PAGE_SIZE + 1):
            item = self._movie_item(f"v{number}", f"View movie {number:02d}")
            item.release_date = timezone.now().date().replace(year=2020)
            item.save(update_fields=["release_date"])
            self._score(item, PAGE_SIZE + 1 - number, votes=5000)
            Movie.objects.create(
                item=item,
                user=self.user,
                status=Status.PLANNING.value,
            )

        url = reverse("dashboard_row", args=["top-planning-movies"])
        tile = self.client.get(url + "?year=2020")
        self.assertEqual(tile.status_code, 200)
        self.assertTemplateUsed(tile, "app/views/section_list.html")
        self.assertEqual(tile.context["view_mode"], "tile")
        self.assertContains(tile, "view=list")
        self.assertContains(tile, "media-grid")
        self.assertContains(tile, "year=2020")
        self.assertContains(tile, "page=2")
        self.assertContains(tile, "view=tile")
        self.assertContains(tile, 'class="podcast-filter dashboard-back"')
        self.assertContains(tile, ">Dashboard</a>")
        css = (Path(settings.BASE_DIR) / "static" / "css" / "theme.css").read_text()
        self.assertIn(
            ".dashboard-toolbar .year-filter {\n"
            "    order: 3;\n"
            "    flex: 1 1 100%;\n"
            "    width: 100%;\n"
            "  }",
            css,
        )
        self.assertIn(
            ".dashboard-toolbar h1 {\n"
            "  min-width: min-content;\n"
            "  overflow-wrap: normal;\n"
            "  word-break: normal;\n"
            "}",
            css,
        )
        self.assertIn(
            ".dashboard-toolbar {\n"
            "    flex-direction: row;\n"
            "    flex-wrap: wrap;\n"
            "    justify-content: space-between;\n"
            "    align-items: flex-start;\n"
            "  }",
            css,
        )
        self.assertIn(
            ".dashboard-toolbar h1 {\n"
            "    flex: 1 1 min-content;\n"
            "    min-width: min-content;\n"
            "  }",
            css,
        )
        self.assertIn("flex: 0 0 44px;", css)

        no_year = self.client.get(reverse("dashboard_row", args=["paused-podcasts"]))
        self.assertContains(no_year, 'class="podcast-filter dashboard-back"')
        self.assertContains(no_year, ">Dashboard</a>")
        self.assertNotContains(no_year, "year-filter")

        listing = self.client.get(url + "?year=2020&view=list")
        self.assertEqual(listing.context["view_mode"], "list")
        self.assertContains(listing, "dashboard-list")
        self.assertContains(listing, "year=2020")
        self.assertContains(listing, "view=list")

        nxt = self.client.get(
            url + "?page=2&view=list&year=2020",
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(nxt, "View movie")
        self.assertNotContains(nxt, "<h1")

    def _titles(self, row):
        return [entry.item.title for entry in row["media"]]

    def _list(self, user, name):
        return CustomList.objects.create(name=name, owner=user)

    def _movie_item(self, media_id, title):
        return Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title=title,
            image="http://example.com/a.jpg",
        )

    def _score(self, item, normalized, *, votes):
        ItemRating.objects.create(
            item=item,
            imdb_value=Decimal(normalized) / 10,
            imdb_normalized=Decimal(normalized),
            imdb_votes=votes,
        )

    def _tv(self, media_id, title, status):
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title=title,
            image="http://example.com/a.jpg",
        )
        return TV.objects.create(item=item, user=self.user, status=status)

    def _season(self, tv, number, status=Status.IN_PROGRESS.value):
        item = Item.objects.create(
            media_id=tv.item.media_id,
            source=tv.item.source,
            media_type=MediaTypes.SEASON.value,
            title=tv.item.title,
            image=tv.item.image,
            season_number=number,
        )
        return Season.objects.create(
            item=item,
            user=self.user,
            related_tv=tv,
            status=status,
        )

    def _air(self, season, episode_number, when):
        Event.objects.create(
            item=season.item,
            content_number=episode_number,
            datetime=when,
        )

    def _watch(self, season, episode_number, when):
        item = Item.objects.create(
            media_id=season.item.media_id,
            source=season.item.source,
            media_type=MediaTypes.EPISODE.value,
            title=season.item.title,
            image=season.item.image,
            season_number=season.item.season_number,
            episode_number=episode_number,
        )
        Episode.objects.bulk_create(
            [Episode(item=item, related_season=season, end_date=when)],
        )

    def _show_with_episode(self, media_id, title, watched_at):
        tv = self._tv(media_id, title, Status.IN_PROGRESS.value)
        season = self._season(tv, 1)
        self._air(season, 1, watched_at - timedelta(days=1))
        self._watch(season, 1, watched_at)
        return tv

    def _half_watched(self, media_id, title, watched_at):
        tv = self._show_with_episode(media_id, title, watched_at)
        season = tv.seasons.get(item__season_number=1)
        self._air(season, 2, watched_at)
        self._air(season, 3, watched_at)
        return tv


class DashboardViewTests(TestCase):
    """The dashboard page, its links, and the login redirect."""

    def setUp(self):
        """Log in a user with one Planning movie."""
        self.user = get_user_model().objects.create_user(
            username="dash-view",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="dash-view", password="test-pass")  # noqa: S106
        cache.delete(f"dashboard_refresh_{self.user.pk}")
        item = Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Visible",
            image="http://example.com/a.jpg",
        )
        Movie.objects.create(
            item=item,
            user=self.user,
            status=Status.PLANNING.value,
        )

    def test_page_shows_filled_rows_and_their_see_all_links(self):
        """Filled rows render, empty rows do not, and See all opens that row."""
        movies = self.client.get(reverse("dashboard_movies"))
        response = self.client.get(reverse("dashboard_series"))

        self.assertEqual(movies.status_code, 200)
        self.assertContains(movies, "Top Planning movies")
        self.assertContains(movies, "Visible")
        self.assertContains(movies, "See all")
        self.assertContains(movies, 'href="/dashboard/top-planning-movies"')
        self.assertNotContains(movies, "status=Planning")
        self.assertNotContains(movies, "sort=public_rating")
        self.assertNotContains(movies, "Top Downloaded movies")
        self.assertNotContains(movies, "No shows in progress.")
        self.assertNotContains(movies, "Refresh")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Visible")
        self.assertContains(response, 'href="/dashboard/continue-watching"')
        self.assertContains(response, "Continue watching")
        self.assertContains(response, "No shows in progress.")
        self.assertContains(response, "New episodes")
        self.assertContains(response, "No new episodes.")
        content = response.content.decode()
        self.assertLess(
            content.index(">Continue watching</h2>"),
            content.index(">New episodes</h2>"),
        )
        empty = self.client.get(reverse("dashboard_row", args=["new-episodes"]))
        self.assertContains(empty, "No new episodes.")
        self.assertContains(empty, "New episodes")
        self.assertNotContains(response, "status=In+progress")
        self.assertNotContains(response, "Caught up")
        self.assertContains(response, "dashboard-row")
        self.assertContains(response, 'href="/dashboard"')
        self.assertContains(response, "Refresh")

    def test_fully_watched_show_leaves_continue_watching_empty(self):
        """A show with every aired episode watched is not listed."""
        with (
            patch("app.providers.services.get_media_metadata", return_value=METADATA),
            patch("app.models.Item.fetch_releases"),
        ):
            item = Item.objects.create(
                media_id="363",
                source=Sources.TMDB.value,
                media_type=MediaTypes.TV.value,
                title="Archive",
                image="http://example.com/a.jpg",
            )
            show = TV.objects.create(
                item=item,
                user=self.user,
                status=Status.IN_PROGRESS.value,
                score=8,
            )
            season_item = Item.objects.create(
                media_id="363",
                source=Sources.TMDB.value,
                media_type=MediaTypes.SEASON.value,
                title="Archive",
                image="http://example.com/a.jpg",
                season_number=1,
            )
            season = Season.objects.create(
                item=season_item,
                user=self.user,
                related_tv=show,
                status=Status.IN_PROGRESS.value,
            )
            watched = timezone.now() - timedelta(days=90)
            Event.objects.create(
                item=season_item,
                content_number=1,
                datetime=watched - timedelta(days=1),
            )
            episode_item = Item.objects.create(
                media_id="363",
                source=Sources.TMDB.value,
                media_type=MediaTypes.EPISODE.value,
                title="Archive",
                image="http://example.com/a.jpg",
                season_number=1,
                episode_number=1,
            )
            Episode.objects.bulk_create(
                [Episode(item=episode_item, related_season=season, end_date=watched)],
            )

        response = self.client.get(reverse("dashboard_series"))

        self.assertContains(response, "No shows in progress.")
        self.assertNotContains(response, "Archive")
        self.assertNotContains(response, "Caught up")

    def test_dashboard_card_uses_a_short_date_beside_the_score(self):
        """The date badge is short enough to share the card with the score star."""
        watched = timezone.now() - timedelta(days=1)
        with (
            patch("app.providers.services.get_media_metadata", return_value=METADATA),
            patch("app.models.Item.fetch_releases"),
        ):
            item = Item.objects.create(
                media_id="364",
                source=Sources.TMDB.value,
                media_type=MediaTypes.TV.value,
                title="Recent",
                image="http://example.com/a.jpg",
            )
            show = TV.objects.create(
                item=item,
                user=self.user,
                status=Status.IN_PROGRESS.value,
                score=8,
            )
            season_item = Item.objects.create(
                media_id="364",
                source=Sources.TMDB.value,
                media_type=MediaTypes.SEASON.value,
                title="Recent",
                image="http://example.com/a.jpg",
                season_number=1,
            )
            season = Season.objects.create(
                item=season_item,
                user=self.user,
                related_tv=show,
                status=Status.IN_PROGRESS.value,
            )
            Event.objects.create(
                item=season_item,
                content_number=1,
                datetime=watched - timedelta(days=1),
            )
            episode_item = Item.objects.create(
                media_id="364",
                source=Sources.TMDB.value,
                media_type=MediaTypes.EPISODE.value,
                title="Recent",
                image="http://example.com/a.jpg",
                season_number=1,
                episode_number=1,
            )
            Episode.objects.bulk_create(
                [Episode(item=episode_item, related_season=season, end_date=watched)],
            )
            Event.objects.create(
                item=season_item,
                content_number=2,
                datetime=watched,
            )

        response = self.client.get(reverse("dashboard_series"))

        self.assertContains(response, "S1E2")
        self.assertContains(response, "1 left")
        self.assertContains(response, compact_date(watched))
        self.assertNotContains(
            response,
            timezone.localtime(watched).strftime("%Y-%m-%d"),
        )
        self.assertNotContains(response, "sm:right-2")
        self.assertContains(response, "My rating")

    def test_compact_date_drops_the_year_only_for_this_year(self):
        """This year is month and day. Another year keeps the year and drops the day."""
        today = timezone.localtime()
        older = today - timedelta(days=400)

        self.assertEqual(compact_date(today), formats.date_format(today, "M j"))
        self.assertNotIn(str(today.year), compact_date(today))
        self.assertEqual(compact_date(older), formats.date_format(older, "M Y"))
        self.assertIn(str(older.year), compact_date(older))

    @patch("app.tasks.refresh_dashboard.delay")
    def test_refresh_queues_the_job_and_says_it_is_refreshing(self, delay):
        """Refresh queues the user's job and shows that it is running."""
        delay.return_value.id = "task-1"

        response = self.client.post(reverse("dashboard_refresh"))

        self.assertContains(response, "Refreshing")
        delay.assert_called_once_with(self.user.pk)
        self.assertEqual(cache.get(f"dashboard_refresh_{self.user.pk}"), "task-1")

    @patch("app.tasks.refresh_dashboard.delay")
    def test_refresh_is_limited_to_once_a_minute(self, delay):
        """A second refresh in the same minute does not queue another job."""
        delay.return_value.id = "task-1"
        self.client.post(reverse("dashboard_refresh"))
        delay.return_value.id = "task-2"

        response = self.client.post(reverse("dashboard_refresh"))

        self.assertContains(response, "Refresh the page in a minute.")
        delay.assert_called_once_with(self.user.pk)

    @patch("app.views.AsyncResult")
    def test_refresh_reloads_the_page_when_the_job_finishes(self, result):
        """A finished job tells the page to reload."""
        cache.set(f"dashboard_refresh_{self.user.pk}", "task-1", timeout=60)
        result.return_value.ready.return_value = True

        response = self.client.get(
            reverse("dashboard_refresh_status", args=["task-1"]),
        )

        self.assertEqual(response["HX-Refresh"], "true")

    @patch("app.views.AsyncResult")
    def test_refresh_status_waits_while_the_job_is_running(self, result):
        """A running job keeps the Refreshing message in place."""
        cache.set(f"dashboard_refresh_{self.user.pk}", "task-1", timeout=60)
        result.return_value.ready.return_value = False

        response = self.client.get(
            reverse("dashboard_refresh_status", args=["task-1"]),
        )

        self.assertEqual(response.status_code, 204)

    def test_anonymous_visitors_are_sent_to_login(self):
        """The dashboard is the private landing page."""
        self.client.logout()

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_login"), response.url)

        response = self.client.get(
            reverse("dashboard_row", args=["continue-watching"]),
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_login"), response.url)

    def test_unknown_dashboard_row_is_not_found(self):
        """An unknown row key is a 404."""
        response = self.client.get(reverse("dashboard_row", args=["missing"]))

        self.assertEqual(response.status_code, 404)

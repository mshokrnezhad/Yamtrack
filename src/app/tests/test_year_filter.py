"""Release-year parsing, filtering, preference, and backfill."""

from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from app.dashboard import ROW_LIMIT
from app.models import TV, Item, ItemRating, MediaTypes, Movie, Sources, Status
from app.release_dates import date_from_metadata, remember_release_date
from app.year_filter import apply_year_filter, parse_year
from lists.models import CustomList

METADATA = {
    "title": "Test",
    "image": "http://example.com/a.jpg",
    "details": {"release_date": "2026-04-01"},
}


class ParseYearTests(SimpleTestCase):
    """The year parameter accepts All, one year, and inclusive ranges."""

    def test_all_and_blank_mean_no_filter(self):
        """All, blank, and a missing value do not filter."""
        self.assertIsNone(parse_year(None))
        self.assertIsNone(parse_year(""))
        self.assertIsNone(parse_year("all"))
        self.assertIsNone(parse_year(" All "))

    def test_single_year_and_ranges(self):
        """A year and both kinds of range parse to inclusive bounds."""
        self.assertEqual(parse_year("2026"), (2026, 2026))
        self.assertEqual(parse_year("2020-2026"), (2020, 2026))
        self.assertEqual(parse_year("2020-"), (2020, None))
        self.assertEqual(parse_year("-1999"), (None, 1999))

    def test_invalid_values_are_all(self):
        """Junk and a reversed range fall back to All."""
        self.assertIsNone(parse_year("nope"))
        self.assertIsNone(parse_year("20"))
        self.assertIsNone(parse_year("2026-2020"))
        self.assertIsNone(parse_year("-"))


class ReleaseDateTests(TestCase):
    """Metadata fills a blank date and never clears one."""

    def test_metadata_dates_and_null_does_not_overwrite(self):
        """Movie, show, and season dates are read. A blank never clears a date."""
        self.assertEqual(
            date_from_metadata({"details": {"release_date": "1999-03-31"}}),
            date(1999, 3, 31),
        )
        self.assertEqual(
            date_from_metadata({"details": {"first_air_date": "2008-01-20"}}),
            date(2008, 1, 20),
        )
        self.assertEqual(
            date_from_metadata({"first_air_date": "2026-05-01"}),
            date(2026, 5, 1),
        )
        self.assertIsNone(date_from_metadata({"details": {"release_date": ""}}))

        item = self._item(MediaTypes.MOVIE.value, "1", release_date=date(1999, 1, 1))
        remember_release_date(item, {"details": {}})
        item.refresh_from_db()
        self.assertEqual(item.release_date, date(1999, 1, 1))

        blank = self._item(MediaTypes.MOVIE.value, "2")
        remember_release_date(blank, {"details": {"release_date": "2026-02-02"}})
        blank.refresh_from_db()
        self.assertEqual(blank.release_date, date(2026, 2, 2))

    def _item(self, media_type, media_id, release_date=None):
        return Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=media_type,
            title=media_id,
            image="http://example.com/a.jpg",
            release_date=release_date,
        )


class QuerysetFilterTests(TestCase):
    """Null dates drop out, and a season can use its show's date."""

    def test_nulls_drop_out_and_seasons_fall_back_to_the_show(self):
        """A year keeps dated titles. A dateless season uses the parent show."""
        show = Item.objects.create(
            media_id="show",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Show",
            image="http://example.com/a.jpg",
            release_date=date(2026, 1, 1),
        )
        own = Item.objects.create(
            media_id="show",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            season_number=1,
            title="Own",
            image="http://example.com/a.jpg",
            release_date=date(2024, 6, 1),
        )
        fallback = Item.objects.create(
            media_id="show",
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            season_number=2,
            title="Fallback",
            image="http://example.com/a.jpg",
        )
        missing = Item.objects.create(
            media_id="movie",
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title="Undated",
            image="http://example.com/a.jpg",
        )
        book = Item.objects.create(
            media_id="book",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.BOOK.value,
            title="Book",
            image="http://example.com/a.jpg",
        )

        self.assertEqual(
            set(apply_year_filter(Item.objects.all(), (2026, 2026))),
            {show, fallback},
        )
        self.assertEqual(
            set(apply_year_filter(Item.objects.all(), (2024, 2024))),
            {own},
        )
        self.assertIn(missing, apply_year_filter(Item.objects.all(), None))
        kept = set(
            apply_year_filter(
                Item.objects.all(),
                (2026, 2026),
                keep_other_types=True,
            ),
        )
        self.assertIn(book, kept)
        self.assertIn(show, kept)
        self.assertNotIn(missing, kept)
        self.assertNotIn(own, kept)

        ranged = set(apply_year_filter(Item.objects.all(), (2020, None)))
        self.assertEqual(ranged, {show, own, fallback})
        self.assertEqual(
            set(apply_year_filter(Item.objects.all(), (None, 2024))),
            {own},
        )


class YearPreferenceTests(TestCase):
    """The year sticks for the owner and is not saved on someone else's page."""

    def setUp(self):
        """Two users, each with a movie."""
        self.owner = get_user_model().objects.create_user(
            username="owner",
            password="test-pass",  # noqa: S106
        )
        self.other = get_user_model().objects.create_user(
            username="other",
            password="test-pass",  # noqa: S106
            profile_private=False,
        )
        self.client.login(username="owner", password="test-pass")  # noqa: S106
        self._movie(self.owner, "1", "Mine", date(2026, 1, 1))
        self._movie(self.owner, "2", "Older", date(2020, 1, 1))
        self._movie(self.other, "3", "Theirs", date(1999, 1, 1))

    def test_param_saves_reads_and_clears(self):
        """?year= saves, a later visit reads it, and ?year=all clears it."""
        url = reverse("medialist", args=[self.owner.username, MediaTypes.MOVIE.value])
        saved = self.client.get(url + "?year=2026")
        self.owner.refresh_from_db()

        self.assertEqual(self.owner.release_year_filter, "2026")
        self.assertEqual(saved.context["media_list"].paginator.count, 1)
        self.assertContains(saved, "Year: 2026")
        self.assertContains(saved, 'class="year-filter-form"')
        self.assertContains(saved, 'name="from"')
        self.assertContains(saved, 'name="to"')
        self.assertContains(saved, "Apply")
        self.assertContains(saved, 'value="range"')
        self.assertNotContains(saved, "<summary>Range</summary>")

        again = self.client.get(url)
        self.assertEqual(again.context["media_list"].paginator.count, 1)

        cleared = self.client.get(url + "?year=all")
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.release_year_filter, "")
        self.assertEqual(cleared.context["media_list"].paginator.count, 2)

        ranged = self.client.get(url + "?year=range&from=2020&to=2026")
        self.assertEqual(ranged.context["media_list"].paginator.count, 2)

    def test_other_users_page_does_not_save(self):
        """A year on someone else's library is not stored for either user."""
        self.owner.release_year_filter = "2026"
        self.owner.save(update_fields=["release_year_filter"])
        url = reverse("medialist", args=[self.other.username, MediaTypes.MOVIE.value])
        response = self.client.get(url + "?year=1999")

        self.owner.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.owner.release_year_filter, "2026")
        self.assertEqual(self.other.release_year_filter, "")
        self.assertEqual(response.context["media_list"].paginator.count, 1)
        self.assertContains(response, "Theirs")

        plain = self.client.get(url)
        self.assertEqual(plain.context["media_list"].paginator.count, 1)
        self.assertNotContains(plain, "Year: 2026")

    def test_tv_list_count_follows_the_year(self):
        """The TV library count leaves out other years and undated shows."""
        self._show("10", "New", date(2026, 3, 1))
        self._show("11", "Old", date(2010, 1, 1))
        self._show("12", "Cafe Corner", None, source=Sources.MANUAL.value)
        url = reverse("medialist", args=[self.owner.username, MediaTypes.TV.value])

        response = self.client.get(url + "?year=2026")

        self.assertEqual(response.context["media_list"].paginator.count, 1)
        self.assertContains(response, "New")
        self.assertNotContains(response, "Cafe Corner")

        everything = self.client.get(url + "?year=all")
        self.assertEqual(everything.context["media_list"].paginator.count, 3)
        self.assertContains(everything, "Cafe Corner")

    def _movie(self, user, media_id, title, release_date):
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title=title,
            image="http://example.com/a.jpg",
            release_date=release_date,
        )
        Movie.objects.create(item=item, user=user, status=Status.PLANNING.value)
        return item

    def _show(self, media_id, title, release_date, source=Sources.TMDB.value):
        item = Item.objects.create(
            media_id=media_id,
            source=source,
            media_type=MediaTypes.TV.value,
            title=title,
            image="http://example.com/a.jpg",
            release_date=release_date,
        )
        with patch("app.models.Item.fetch_releases"):
            TV.objects.create(item=item, user=self.owner, status=Status.PLANNING.value)
        return item


class DashboardYearTests(TestCase):
    """Series Top Planning fills the row from the matching year only."""

    def setUp(self):
        """Keep TV saves off the network."""
        self.user = get_user_model().objects.create_user(
            username="dash",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="dash", password="test-pass")  # noqa: S106
        self.metadata = patch(
            "app.providers.services.get_media_metadata",
            return_value=METADATA,
        )
        self.releases = patch("app.models.Item.fetch_releases")
        self.metadata.start()
        self.releases.start()
        self.addCleanup(self.metadata.stop)
        self.addCleanup(self.releases.stop)

    def test_top_planning_fills_past_other_years(self):
        """A higher-scored show from another year does not take a slot."""
        self._planned("old", "Old", date(2020, 1, 1), 100)
        titles = []
        for number in range(ROW_LIMIT):
            title = f"New {number:02d}"
            self._planned(f"n{number}", title, date(2026, 1, 1), 90 - number)
            titles.append(title)
        self._planned("none", "Undated", None, 99)

        page = self.client.get(reverse("dashboard_series") + "?year=2026")
        row = next(row for row in page.context["rows"] if "Planning" in row["title"])
        shown = [entry.item.title for entry in row["media"]]

        self.assertEqual(shown, titles)
        self.assertEqual(len(shown), ROW_LIMIT)
        self.assertIn("year=2026", row["see_all"])

        see_all = self.client.get(row["see_all"])
        page_titles = [entry.item.title for entry in see_all.context["entries"]]
        self.assertEqual(page_titles[:ROW_LIMIT], shown)
        self.assertNotIn("Old", page_titles)
        self.assertNotIn("Undated", page_titles)

    def test_games_dashboard_has_no_year_control(self):
        """Games and books stay unfiltered."""
        games = self.client.get(reverse("dashboard_games"))
        books = self.client.get(reverse("dashboard_books"))
        self.assertNotContains(games, "year-filter")
        self.assertNotContains(books, "year-filter")

    def _planned(self, media_id, title, release_date, score):
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title=title,
            image="http://example.com/a.jpg",
            release_date=release_date,
        )
        ItemRating.objects.create(
            item=item,
            imdb_value=Decimal(score) / 10,
            imdb_normalized=Decimal(score),
            imdb_votes=5000,
        )
        TV.objects.create(item=item, user=self.user, status=Status.PLANNING.value)
        return item


class ListYearTests(TestCase):
    """Custom lists keep books and drop movies outside the year."""

    def test_list_keeps_other_media_types(self):
        """A year hides undated and out-of-range movies and leaves a book."""
        user = get_user_model().objects.create_user(
            username="lists",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="lists", password="test-pass")  # noqa: S106
        custom_list = CustomList.objects.create(name="Shelf", owner=user)
        movie = self._item(MediaTypes.MOVIE.value, "1", "Movie", date(2026, 1, 1))
        old = self._item(MediaTypes.MOVIE.value, "2", "Old", date(1990, 1, 1))
        blank = self._item(MediaTypes.MOVIE.value, "3", "Blank", None)
        book = self._item(
            MediaTypes.BOOK.value,
            "4",
            "Book",
            None,
            Sources.MANUAL.value,
        )
        custom_list.items.add(movie, old, blank, book)

        response = self.client.get(
            reverse("list_detail", args=[custom_list.id]) + "?year=2026",
        )
        titles = {item.title for item in response.context["items"]}

        self.assertEqual(titles, {"Movie", "Book"})
        self.assertEqual(response.context["items_count"], 2)
        self.user = user
        user.refresh_from_db()
        self.assertEqual(user.release_year_filter, "2026")

    def _item(
        self,
        media_type,
        media_id,
        title,
        release_date,
        source=Sources.TMDB.value,
    ):
        return Item.objects.create(
            media_id=media_id,
            source=source,
            media_type=media_type,
            title=title,
            image="http://example.com/a.jpg",
            release_date=release_date,
        )


class HomeYearTests(TestCase):
    """Home filters in-progress movies and leaves planning alone."""

    def test_in_progress_movies_follow_the_year(self):
        """Planning movies stay visible when the year is limited."""
        user = get_user_model().objects.create_user(
            username="home",
            password="test-pass",  # noqa: S106
        )
        self.client.login(username="home", password="test-pass")  # noqa: S106
        with patch(
            "app.models.providers.services.get_media_metadata",
            return_value={"max_progress": None},
        ):
            self._movie(
                user,
                "1",
                "Watching",
                Status.IN_PROGRESS.value,
                date(2026, 1, 1),
            )
            self._movie(user, "2", "Also", Status.IN_PROGRESS.value, date(2019, 1, 1))
            self._movie(user, "3", "Later", Status.PLANNING.value, date(2019, 1, 1))

        response = self.client.get(reverse("home") + "?year=2026")
        sections = {
            section["key"]: section["media_types"]
            for section in response.context["home_sections"]
        }
        watching = [
            media.item.title
            for media in sections[Status.IN_PROGRESS.value][MediaTypes.MOVIE.value][
                "items"
            ]
        ]
        planning_movies = sections[Status.PLANNING.value][MediaTypes.MOVIE.value]
        planning = [media.item.title for media in planning_movies["items"]]

        self.assertEqual(watching, ["Watching"])
        self.assertEqual(planning, ["Later"])

    def _movie(self, user, media_id, title, status, release_date):
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title=title,
            image="http://example.com/a.jpg",
            release_date=release_date,
        )
        Movie.objects.create(item=item, user=user, status=status)


class BackfillReleaseDateTests(TestCase):
    """The management command fills blanks and never writes null over a date."""

    def test_dry_run_writes_nothing_and_null_does_not_overwrite(self):
        """Dry-run counts a fill. A missing date leaves a stored date alone."""
        blank = self._item("1", None)
        kept = self._item("2", date(1999, 5, 5))
        manual = Item.objects.create(
            media_id="manual",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.TV.value,
            title="Cafe Corner",
            image="http://example.com/a.jpg",
        )

        def metadata(_media_type, media_id, _source, _seasons=None):
            if media_id == "2":
                return {"details": {}}
            if media_id == "bad":
                message = "down"
                raise RuntimeError(message)
            return {"details": {"release_date": "2026-07-01"}}

        out = StringIO()
        with (
            patch(
                "app.management.commands.backfill_release_dates.services.get_media_metadata",
                side_effect=metadata,
            ),
            patch("app.management.commands.backfill_release_dates.time.sleep"),
        ):
            call_command("backfill_release_dates", "--dry-run", stdout=out)

        blank.refresh_from_db()
        kept.refresh_from_db()
        manual.refresh_from_db()
        self.assertIsNone(blank.release_date)
        self.assertEqual(kept.release_date, date(1999, 5, 5))
        self.assertIsNone(manual.release_date)
        self.assertIn("movie: filled=1", out.getvalue())

        out = StringIO()
        with (
            patch(
                "app.management.commands.backfill_release_dates.services.get_media_metadata",
                side_effect=metadata,
            ),
            patch("app.management.commands.backfill_release_dates.time.sleep"),
        ):
            call_command(
                "backfill_release_dates",
                "--media-type",
                "movie",
                "--force",
                stdout=out,
            )

        blank.refresh_from_db()
        kept.refresh_from_db()
        self.assertEqual(blank.release_date, date(2026, 7, 1))
        self.assertEqual(kept.release_date, date(1999, 5, 5))
        self.assertIn("no_date=1", out.getvalue())

    def test_cached_metadata_is_used_and_errors_are_counted(self):
        """A cache hit skips the provider. A failed lookup is counted and skipped."""
        cached = self._item("cached", None)
        failed = self._item("bad", None)
        cache.set(
            f"{Sources.TMDB.value}_{MediaTypes.MOVIE.value}_cached",
            {"details": {"release_date": "2024-01-02"}},
        )
        out = StringIO()
        with (
            patch(
                "app.management.commands.backfill_release_dates.services.get_media_metadata",
                side_effect=RuntimeError("down"),
            ) as provider,
            patch("app.management.commands.backfill_release_dates.time.sleep"),
        ):
            call_command(
                "backfill_release_dates",
                "--media-type",
                "movie",
                stdout=out,
            )

        cached.refresh_from_db()
        failed.refresh_from_db()
        self.assertEqual(cached.release_date, date(2024, 1, 2))
        self.assertIsNone(failed.release_date)
        self.assertEqual(provider.call_count, 1)
        self.assertIn("errors=1", out.getvalue())
        self.assertIn("filled=1", out.getvalue())

    def _item(self, media_id, release_date):
        return Item.objects.create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.MOVIE.value,
            title=media_id,
            image="http://example.com/a.jpg",
            release_date=release_date,
        )

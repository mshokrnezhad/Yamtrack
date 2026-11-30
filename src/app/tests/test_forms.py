from datetime import UTC, date, datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import translation

from app import config
from app.forms import (
    AnimeForm,
    BoardgameForm,
    BookForm,
    ComicForm,
    EpisodeForm,
    GameForm,
    MangaForm,
    ManualItemForm,
    SeasonForm,
    TvForm,
)
from app.models import TV, Item, MediaTypes, Season, Sources, Status
from events.models import Event, SentinelDatetime


class BasicMediaForm(TestCase):
    """Test the standard media form."""

    def setUp(self):
        """Create a user."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

        Item.objects.create(
            media_id="1",
            source=Sources.MAL.value,
            media_type=MediaTypes.ANIME.value,
            title="Test Anime",
            image="http://example.com/image.jpg",
        )
        Item.objects.create(
            media_id="1",
            source=Sources.TMDB.value,
            media_type=MediaTypes.TV.value,
            title="Test tv",
            image="http://example.com/image.jpg",
        )

    def test_progress_unit_labels_are_translated(self):
        """Progress labels follow the active language, not the one at import."""
        form_media_types = {
            MangaForm: MediaTypes.MANGA.value,
            BookForm: MediaTypes.BOOK.value,
            ComicForm: MediaTypes.COMIC.value,
            BoardgameForm: MediaTypes.BOARDGAME.value,
        }

        for language, _name in settings.LANGUAGES:
            with translation.override(language):
                for form_class, media_type in form_media_types.items():
                    with self.subTest(language=language, form=form_class.__name__):
                        expected_label = translation.gettext(
                            "Progress ({unit})"
                        ).format(
                            unit=config.get_translated_unit(media_type, plural=True)
                        )
                        self.assertEqual(
                            form_class().fields["progress"].label,
                            expected_label,
                        )

    def test_valid_media_form(self):
        """Test the standard media form with valid data."""
        form_data = {
            "media_id": "1",
            "source": Sources.MAL.value,
            "media_type": MediaTypes.ANIME.value,
            "user": self.user.id,
            "score": 7.5,
            "progress": 25,
            "status": Status.PAUSED.value,
            "repeats": 0,
            "start_date": "2023-02-01",
            "end_date": "2023-06-30",
            "notes": "New notes",
        }
        form = AnimeForm(data=form_data)
        self.assertTrue(form.is_valid())

    def test_valid_tv_form(self):
        """Test the TV form with valid data."""
        form_data = {
            "media_id": "1",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.TV.value,
            "user": self.user.id,
            "score": 7.5,
            "status": Status.COMPLETED.value,
            "repeats": 0,
            "notes": "New notes",
        }
        form = TvForm(data=form_data)
        self.assertTrue(form.is_valid())

    def test_media_date_fields_are_optional(self):
        """Start and end dates should remain optional in tracking forms."""
        form = AnimeForm()

        self.assertFalse(form.fields["start_date"].required)
        self.assertFalse(form.fields["end_date"].required)

    def test_valid_season_form(self):
        """Test the season form with valid data."""
        form_data = {
            "media_id": "1",
            "source": Sources.TMDB.value,
            "media_type": MediaTypes.SEASON.value,
            "user": self.user.id,
            "score": 7.5,
            "status": Status.COMPLETED.value,
            "repeats": 0,
            "season_number": 1,
            "notes": "New notes",
        }
        form = SeasonForm(data=form_data)
        self.assertTrue(form.is_valid())

    def test_valid_episode_form(self):
        """Test the episode form with valid data."""
        form_data = {
            "end_date": "2023-06-01",
        }
        form = EpisodeForm(data=form_data)
        self.assertTrue(form.is_valid())

    def test_valid_episode_datetime_form(self):
        """Test the episode form with valid data."""
        form_data = {
            "end_date": "2023-06-01T12:00:00Z",
        }
        form = EpisodeForm(data=form_data)
        self.assertTrue(form.is_valid())


class BasicGameForm(TestCase):
    """Test the game form."""

    def setUp(self):
        """Create a user."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)
        self.item = Item.objects.create(
            media_id="1",
            source=Sources.IGDB.value,
            media_type=MediaTypes.GAME.value,
            title="Test Game",
            image="http://example.com/image.jpg",
        )

    def test_default_progress(self):
        """Test the game form using the default progress format."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "25:00",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 1500)

    def test_plain_number_progress(self):
        """Test the game form with a plain number for hours (e.g., '5')."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "5",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 300)

    def test_alternate_progress(self):
        """Test the game form using an alternate progress format."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "25h 00min",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 1500)

    def test_second_alternate_progress(self):
        """Test the game form using a second alternate progress format."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "30min",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 30)

    def test_third_alternate_progress(self):
        """Test the game form using a second alternate progress format."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "9h",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 540)

    def test_fourth_alternate_progress(self):
        """Test the game form using a second alternate progress format."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "9h30min",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 570)

    def test_float_progress(self):
        """Test the game form with float progress format (e.g., 1.5 hours)."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "1.5",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 90)

    def test_float_progress_half_hour(self):
        """Test the game form with 0.5 float progress (30 minutes)."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "0.5",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["progress"], 30)

    def test_invalid_negative_float_progress(self):
        """Test that negative float progress is rejected."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "-1.5",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertFalse(form.is_valid())

    def test_invalid_inf_progress(self):
        """Test that infinity progress is rejected."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "inf",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertFalse(form.is_valid())

    def test_invalid_nan_progress(self):
        """Test that NaN progress is rejected."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "nan",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertFalse(form.is_valid())

    def test_invalid_progress(self):
        """Test the game form using an invalid default progress format."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "25:00m",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertFalse(form.is_valid())

    def test_invalid_minutes(self):
        """Test the game form using an invalid default progress format."""
        form_data = {
            "media_id": "1",
            "source": Sources.IGDB.value,
            "media_type": MediaTypes.GAME.value,
            "user": self.user.id,
            "status": Status.COMPLETED.value,
            "progress": "25h61m",
            "repeats": 0,
        }
        form = GameForm(data=form_data)
        self.assertFalse(form.is_valid())


class ManualItemFormTest(TestCase):
    """Test the manual item form functionality."""

    def setUp(self):
        """Create a user and necessary parent items."""
        self.credentials = {"username": "test", "password": "12345"}
        self.user = get_user_model().objects.create_user(**self.credentials)

        # Create a manual TV show
        self.tv_item = Item.objects.create(
            media_id="manual_tv_1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.TV.value,
            title="Test Manual TV",
            image="http://example.com/tv.jpg",
        )
        self.tv = TV.objects.create(
            item=self.tv_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )

        # Create a manual Season
        self.season_item = Item.objects.create(
            media_id="manual_tv_1",
            source=Sources.MANUAL.value,
            media_type=MediaTypes.SEASON.value,
            title="Test Manual TV",
            season_number=1,
            image="http://example.com/season.jpg",
        )
        self.season = Season.objects.create(
            item=self.season_item,
            user=self.user,
            status=Status.IN_PROGRESS.value,
        )

    def test_init_with_user(self):
        """Test form initialization with user parameter."""
        form = ManualItemForm(user=self.user)
        self.assertEqual(form.fields["parent_tv"].queryset.count(), 1)
        self.assertEqual(form.fields["parent_season"].queryset.count(), 1)

    def test_init_without_user(self):
        """Test form initialization without user parameter."""
        form = ManualItemForm()
        self.assertEqual(form.fields["parent_tv"].queryset.count(), 0)
        self.assertEqual(form.fields["parent_season"].queryset.count(), 0)

    def test_valid_standalone_media(self):
        """Test creating a standalone media item (movie, anime, etc.)."""
        form_data = {
            "media_type": MediaTypes.MOVIE.value,
            "title": "Test Manual Movie",
            "image": "http://example.com/movie.jpg",
        }
        form = ManualItemForm(data=form_data, user=self.user)
        self.assertTrue(form.is_valid())

        # Save and verify
        item = form.save()
        self.assertEqual(item.source, Sources.MANUAL.value)
        self.assertTrue(item.media_id)
        self.assertIsNone(item.season_number)
        self.assertIsNone(item.episode_number)

    def test_valid_season_creation(self):
        """Test creating a season for an existing TV show."""
        form_data = {
            "media_type": MediaTypes.SEASON.value,
            "parent_tv": self.tv.id,
            "season_number": 2,
        }
        form = ManualItemForm(data=form_data, user=self.user)
        self.assertTrue(form.is_valid())

        # Save and verify
        item = form.save()
        self.assertEqual(item.source, Sources.MANUAL.value)
        self.assertEqual(item.media_id, self.tv_item.media_id)
        self.assertEqual(item.title, self.tv_item.title)
        self.assertEqual(item.season_number, 2)
        self.assertIsNone(item.episode_number)

    def test_valid_episode_creation(self):
        """Test creating an episode for an existing season."""
        form_data = {
            "media_type": MediaTypes.EPISODE.value,
            "parent_season": self.season.id,
            "episode_number": 5,
        }
        form = ManualItemForm(data=form_data, user=self.user)
        self.assertTrue(form.is_valid())

        # Save and verify
        item = form.save()
        self.assertEqual(item.source, Sources.MANUAL.value)
        self.assertEqual(item.media_id, self.season_item.media_id)
        self.assertEqual(item.title, self.season_item.title)
        self.assertEqual(item.season_number, self.season_item.season_number)
        self.assertEqual(item.episode_number, 5)

    def test_missing_title_for_standalone(self):
        """Test that title is required for standalone."""
        form_data = {
            "media_type": MediaTypes.MOVIE.value,
        }
        form = ManualItemForm(data=form_data, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)

    def test_missing_parent_for_season(self):
        """Test that parent TV is required for seasons."""
        form_data = {
            "media_type": MediaTypes.SEASON.value,
            "season_number": 3,
        }
        form = ManualItemForm(data=form_data, user=self.user)
        self.assertFalse(form.is_valid())

    def test_missing_parent_for_episode(self):
        """Test that parent season is required for episodes."""
        form_data = {
            "media_type": MediaTypes.EPISODE.value,
            "episode_number": 2,
        }
        form = ManualItemForm(data=form_data, user=self.user)
        self.assertFalse(form.is_valid())

    def test_default_image(self):
        """Test that default image is used when none provided."""
        form_data = {
            "media_type": MediaTypes.BOOK.value,
            "title": "Test Manual Book",
        }
        form = ManualItemForm(data=form_data, user=self.user)
        self.assertTrue(form.is_valid())

        # Save and verify
        item = form.save()
        self.assertEqual(item.image, settings.IMG_NONE)

    def test_manual_id_generation(self):
        """Test that unique manual IDs are generated."""
        # Create first item
        form1 = ManualItemForm(
            data={"media_type": MediaTypes.ANIME.value, "title": "Test Anime 1"},
            user=self.user,
        )
        self.assertTrue(form1.is_valid())
        item1 = form1.save()

        # Create second item
        form2 = ManualItemForm(
            data={"media_type": MediaTypes.ANIME.value, "title": "Test Anime 2"},
            user=self.user,
        )
        self.assertTrue(form2.is_valid())
        item2 = form2.save()

        # IDs should be different
        self.assertNotEqual(item1.media_id, item2.media_id)
        self.assertTrue(item1.media_id)
        self.assertTrue(item2.media_id)

    def test_release_date_field(self):
        """The manual form offers an optional date input."""
        form = ManualItemForm(user=self.user)
        field = form.fields["release_date"]

        self.assertFalse(field.required)
        self.assertEqual(field.label, "Release date")
        self.assertEqual(
            field.help_text,
            "First air date for shows; leave empty for seasons to use the "
            "earliest episode date or the show's date.",
        )
        self.assertEqual(field.widget.input_type, "date")
        rendered = str(form["release_date"])
        self.assertIn('type="date"', rendered)
        self.assertIn('name="release_date"', rendered)

    def test_title_year_is_fallback_for_movie_and_show(self):
        """A trailing year fills a blank movie or show date. A typed date wins."""
        implied = self._save_manual(MediaTypes.MOVIE.value, "Cafe Corner (1964)")
        show = self._save_manual(MediaTypes.TV.value, "Show (2001)")
        untouched = self._save_manual(
            MediaTypes.MOVIE.value,
            "Cafe Corner (1964) extra",
        )
        posted = self._save_manual(
            MediaTypes.MOVIE.value,
            "Cafe Corner (1964)",
            release_date="1972-03-04",
        )

        self.assertEqual(implied.release_date, date(1964, 1, 1))
        self.assertEqual(show.release_date, date(2001, 1, 1))
        self.assertIsNone(untouched.release_date)
        self.assertEqual(posted.release_date, date(1972, 3, 4))

    def test_book_does_not_store_release_date(self):
        """A posted date or a year in the title is not stored for other types."""
        item = self._save_manual(
            MediaTypes.BOOK.value,
            "Manual Book (1964)",
            release_date="1999-12-31",
        )

        self.assertIsNone(item.release_date)

    def test_season_without_events_uses_show_date(self):
        """A blank season date copies the parent show when no events exist."""
        self.tv_item.release_date = date(1988, 7, 4)
        self.tv_item.save(update_fields=["release_date"])
        form = ManualItemForm(
            data={
                "media_type": MediaTypes.SEASON.value,
                "parent_tv": self.tv.id,
                "season_number": 3,
            },
            user=self.user,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().release_date, date(1988, 7, 4))

    def test_season_without_date_uses_earliest_real_event(self):
        """A blank season date uses the earliest event, ignoring sentinels."""
        self.tv_item.release_date = date(1990, 1, 1)
        self.tv_item.save(update_fields=["release_date"])
        season_item = self._season_item(2)
        Event.objects.create(
            item=season_item,
            content_number=1,
            datetime=datetime(2011, 1, 1, 12, tzinfo=UTC),
        )
        Event.objects.create(
            item=season_item,
            content_number=2,
            datetime=datetime(2010, 4, 2, 12, tzinfo=UTC),
        )
        Event.objects.create(
            item=season_item,
            content_number=3,
            datetime=SentinelDatetime.min_datetime(),
        )
        Event.objects.create(
            item=season_item,
            content_number=4,
            datetime=SentinelDatetime.max_datetime(),
        )

        saved = self._save_season(season_item, 2)
        self.assertEqual(saved.release_date, date(2010, 4, 2))

    def test_season_sentinels_fall_through_to_show(self):
        """Year 1 and 9999 events are ignored, so the show date is used."""
        self.tv_item.release_date = date(1984, 2, 3)
        self.tv_item.save(update_fields=["release_date"])
        season_item = self._season_item(4)
        Event.objects.create(
            item=season_item,
            content_number=1,
            datetime=SentinelDatetime.min_datetime(),
        )
        Event.objects.create(
            item=season_item,
            content_number=2,
            datetime=SentinelDatetime.max_datetime(),
        )

        saved = self._save_season(season_item, 4)
        self.assertEqual(saved.release_date, date(1984, 2, 3))

    def test_blank_release_date_does_not_clear_stored_date(self):
        """Leaving the field empty keeps a date already stored on the item."""
        item = self._save_manual(
            MediaTypes.MOVIE.value,
            "Stored",
            release_date="1980-01-02",
        )
        form = ManualItemForm(
            data={
                "media_type": MediaTypes.MOVIE.value,
                "title": "Stored (1999)",
                "release_date": "",
                "image": item.image,
            },
            instance=item,
            user=self.user,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().release_date, date(1980, 1, 2))

    def test_episode_fills_blank_season_from_event(self):
        """Adding an episode with an air date fills a season that has none."""
        self.tv_item.release_date = date(1970, 1, 1)
        self.tv_item.save(update_fields=["release_date"])
        Event.objects.create(
            item=self.season_item,
            content_number=5,
            datetime=datetime(2012, 8, 9, 12, tzinfo=UTC),
        )
        episode = self._save_episode(5)

        self.assertIsNone(episode.release_date)
        self.season_item.refresh_from_db()
        self.assertEqual(self.season_item.release_date, date(2012, 8, 9))

    def test_episode_sentinel_does_not_fill_season(self):
        """A sentinel event does not date the season or copy the show date."""
        self.tv_item.release_date = date(1970, 1, 1)
        self.tv_item.save(update_fields=["release_date"])
        Event.objects.create(
            item=self.season_item,
            content_number=6,
            datetime=SentinelDatetime.max_datetime(),
        )
        self._save_episode(6)

        self.season_item.refresh_from_db()
        self.assertIsNone(self.season_item.release_date)

    def test_episode_does_not_overwrite_season_date(self):
        """An episode event does not replace a season date that is already set."""
        self.season_item.release_date = date(1977, 5, 4)
        self.season_item.save(update_fields=["release_date"])
        Event.objects.create(
            item=self.season_item,
            content_number=7,
            datetime=datetime(2015, 1, 1, 12, tzinfo=UTC),
        )
        self._save_episode(7)

        self.season_item.refresh_from_db()
        self.assertEqual(self.season_item.release_date, date(1977, 5, 4))

    def test_show_date_does_not_cascade_to_seasons(self):
        """Setting a show's date leaves seasons that have none unchanged."""
        form = ManualItemForm(
            data={
                "media_type": MediaTypes.TV.value,
                "title": self.tv_item.title,
                "release_date": "2005-05-05",
                "image": self.tv_item.image,
            },
            instance=self.tv_item,
            user=self.user,
        )

        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.tv_item.refresh_from_db()
        self.season_item.refresh_from_db()
        self.assertEqual(self.tv_item.release_date, date(2005, 5, 5))
        self.assertIsNone(self.season_item.release_date)

    def _save_manual(self, media_type, title, release_date=""):
        form = ManualItemForm(
            data={
                "media_type": media_type,
                "title": title,
                "release_date": release_date,
            },
            user=self.user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def _season_item(self, season_number):
        return Item.objects.create(
            media_id=self.tv_item.media_id,
            source=Sources.MANUAL.value,
            media_type=MediaTypes.SEASON.value,
            title=self.tv_item.title,
            season_number=season_number,
            image=self.tv_item.image,
        )

    def _save_season(self, season_item, season_number):
        form = ManualItemForm(
            data={
                "media_type": MediaTypes.SEASON.value,
                "parent_tv": self.tv.id,
                "season_number": season_number,
            },
            instance=season_item,
            user=self.user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def _save_episode(self, episode_number):
        form = ManualItemForm(
            data={
                "media_type": MediaTypes.EPISODE.value,
                "parent_season": self.season.id,
                "episode_number": episode_number,
            },
            user=self.user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

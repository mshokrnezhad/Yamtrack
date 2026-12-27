"""Store a release date on an item without clearing one that is already set."""

import re
from datetime import date, datetime

ISO_DATE_LENGTH = 10
_TITLE_YEAR = re.compile(r"\((\d{4})\)\s*$")


def parse_release_date(raw):
    """Return a date from a provider value, or None when it is missing."""
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    text = raw.strip() if isinstance(raw, str) else ""
    if len(text) < ISO_DATE_LENGTH:
        return None
    try:
        return date.fromisoformat(text[:ISO_DATE_LENGTH])
    except ValueError:
        return None


def date_from_metadata(metadata):
    """Return the release or first-air date carried on provider metadata."""
    if not isinstance(metadata, dict):
        return None
    details = metadata.get("details")
    if not isinstance(details, dict):
        details = {}
    raw = (
        details.get("release_date")
        or details.get("first_air_date")
        or metadata.get("release_date")
        or metadata.get("first_air_date")
    )
    return parse_release_date(raw)


def remember_release_date(item, metadata):
    """Fill a blank ``release_date``. A missing date never clears a stored one."""
    if item is None or item.release_date is not None:
        return item
    parsed = date_from_metadata(metadata)
    if parsed is None:
        return item
    item.release_date = parsed
    if item.pk:
        item.save(update_fields=["release_date"])
    return item


def assign_manual_release_date(item, posted, *, stored, parent_item=None):
    """Return the release date to store for a manually added item.

    A blank value keeps a date that is already stored. Movies and shows fall
    back to a trailing ``(YYYY)`` in the title. Seasons use the earliest real
    event, then the parent show. Other media types are left unchanged.
    """
    from app.models import MediaTypes  # noqa: PLC0415

    if item.media_type not in {
        MediaTypes.MOVIE.value,
        MediaTypes.TV.value,
        MediaTypes.SEASON.value,
        MediaTypes.PODCAST.value,
    }:
        return stored
    if posted is not None:
        return posted
    if stored is not None:
        return stored
    if item.media_type == MediaTypes.SEASON.value:
        parent_date = None if parent_item is None else parent_item.release_date
        return _earliest_event_date(item) or parent_date
    return _date_from_title(item.title)


def fill_season_release_from_episode(season_item, episode_item):
    """Fill a blank season date from this episode's event, when it has one."""
    if (
        season_item is None
        or episode_item is None
        or season_item.release_date is not None
    ):
        return
    found = _earliest_event_date(
        season_item,
        content_number=episode_item.episode_number,
    )
    if found is None:
        found = _earliest_event_date(episode_item)
    if found is None:
        return
    season_item.release_date = found
    season_item.save(update_fields=["release_date"])


def _date_from_title(title):
    """Return January 1 when the title ends with a parenthetical year."""
    if not title:
        return None
    match = _TITLE_YEAR.search(str(title).strip())
    if match is None:
        return None
    try:
        return date(int(match.group(1)), 1, 1)
    except ValueError:
        return None


def _earliest_event_date(item, *, content_number=None):
    """Return the earliest real event date, ignoring year 1 and 9999 sentinels."""
    if getattr(item, "pk", None) is None:
        return None
    from events.models import Event, SentinelDatetime  # noqa: PLC0415

    events = Event.objects.filter(item=item).exclude(
        datetime__year__in=(
            SentinelDatetime.MIN_YEAR,
            SentinelDatetime.MAX_YEAR,
        ),
    )
    if content_number is not None:
        events = events.filter(content_number=content_number)
    earliest = events.order_by("datetime").values_list("datetime", flat=True).first()
    if earliest is None:
        return None
    return earliest.date()

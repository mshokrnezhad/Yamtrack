"""Store a release date on an item when provider metadata already has one."""

from datetime import date, datetime

ISO_DATE_LENGTH = 10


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

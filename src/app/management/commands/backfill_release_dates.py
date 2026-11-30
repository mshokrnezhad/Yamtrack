"""Fill blank release dates on TMDB movies, shows, and seasons."""

import time

from django.core.cache import cache
from django.core.management.base import BaseCommand

from app.models import Item, MediaTypes, Sources
from app.providers import services
from app.release_dates import date_from_metadata

THROTTLE_SECONDS = 0.3
MEDIA_TYPES = (
    MediaTypes.MOVIE.value,
    MediaTypes.TV.value,
    MediaTypes.SEASON.value,
)


class Command(BaseCommand):
    """Backfill ``Item.release_date`` from TMDB metadata."""

    help = (
        "Fill blank release dates for TMDB movies, TV shows, and seasons. "
        "Uses cached metadata when it is already stored."
    )

    def add_arguments(self, parser):
        """Accept a dry run, a media type, a limit, and a force refill."""
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Count what would change without writing.",
        )
        parser.add_argument(
            "--media-type",
            choices=MEDIA_TYPES,
            help="Only this media type. The default is movie, tv, and season.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            help="Stop after this many items of each media type.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Replace release dates that are already set.",
        )

    def handle(self, *_args, **options):
        """Fill dates and print one summary line per media type."""
        media_types = (options["media_type"],) if options["media_type"] else MEDIA_TYPES
        for media_type in media_types:
            counts = _fill_type(
                media_type,
                dry_run=options["dry_run"],
                limit=options["limit"],
                force=options["force"],
            )
            self.stdout.write(
                f"{media_type}: filled={counts['filled']} "
                f"skipped={counts['skipped']} "
                f"no_date={counts['no_date']} "
                f"errors={counts['errors']}",
            )


def _fill_type(media_type, *, dry_run, limit, force):
    counts = {"filled": 0, "skipped": 0, "no_date": 0, "errors": 0}
    base = Item.objects.filter(source=Sources.TMDB.value, media_type=media_type)
    if force:
        todo = base.order_by("pk")
    else:
        counts["skipped"] = base.filter(release_date__isnull=False).count()
        todo = base.filter(release_date__isnull=True).order_by("pk")
    if limit is not None:
        todo = todo[: max(limit, 0)]
    for item in todo.iterator() if limit is None else todo:
        _fill_item(item, counts, dry_run=dry_run, force=force)
    return counts


def _fill_item(item, counts, *, dry_run, force):
    try:
        metadata, fetched = _metadata(item)
    except Exception:  # noqa: BLE001 - one failed lookup must not stop the batch
        counts["errors"] += 1
        return
    if fetched:
        time.sleep(THROTTLE_SECONDS)
    parsed = date_from_metadata(metadata)
    if parsed is None:
        counts["no_date"] += 1
        return
    if item.release_date == parsed or (item.release_date is not None and not force):
        counts["skipped"] += 1
        return
    counts["filled"] += 1
    if dry_run:
        return
    item.release_date = parsed
    item.save(update_fields=["release_date"])


def _metadata(item):
    """Return ``(metadata, fetched)``. Cached metadata does not call TMDB."""
    key = f"{item.source}_{item.media_type}_{item.media_id}"
    if item.media_type == MediaTypes.SEASON.value:
        key = f"{key}_{item.season_number}"
    cached = cache.get(key)
    if isinstance(cached, dict):
        return cached, False
    season_numbers = None
    if item.media_type == MediaTypes.SEASON.value:
        season_numbers = [item.season_number]
    metadata = services.get_media_metadata(
        item.media_type,
        item.media_id,
        item.source,
        season_numbers,
    )
    return metadata, True

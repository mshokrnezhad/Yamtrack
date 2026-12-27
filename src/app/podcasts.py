"""Shared podcast helpers: matching, progress, and channel IDs."""

import re
from datetime import date, datetime

from django.utils import timezone
from django.utils.dateparse import parse_date

from app.models import (
    Podcast,
    PodcastEpisode,
    PodcastEpisodeStatus,
    PodcastMetadata,
    Status,
)

ISO_DATE_LENGTH = 10
COMPLETE_PERCENT = 100
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_CASTBOX_ID = re.compile(r"(?:channel/)?id(\d+)", re.IGNORECASE)
_PROGRESS_RANK = {
    Status.COMPLETED.value: 3,
    Status.IN_PROGRESS.value: 2,
    Status.PAUSED.value: 1,
    Status.PLANNING.value: 1,
    Status.DROPPED.value: 1,
}


def normalize_title(title):
    """Return a lowercase alphanumeric key for matching titles."""
    return _NON_ALNUM.sub(" ", (title or "").lower()).strip()


def parse_day(value):
    """Return a date from a date, datetime, or ISO string."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value:
        return None
    text = str(value).strip()
    if len(text) < ISO_DATE_LENGTH:
        return None
    return parse_date(text[:ISO_DATE_LENGTH])


def channel_entries(raw):
    """Normalize stored Castbox channel IDs into a list of dicts."""
    entries = []
    seen = set()
    for item in raw or []:
        if isinstance(item, dict):
            channel_id = str(item.get("id") or item.get("channel_id") or "").strip()
            url = str(item.get("url") or item.get("castbox_url") or "").strip()
        else:
            text = str(item).strip()
            if text.startswith("http"):
                channel_id = ""
                url = text
            else:
                channel_id = text
                url = f"https://castbox.fm/channel/id{text}" if text else ""
        if not channel_id and url:
            match = _CASTBOX_ID.search(url)
            if match:
                channel_id = match.group(1)
        key = channel_id or url
        if not key or key in seen:
            continue
        seen.add(key)
        entries.append({"id": channel_id, "url": url})
    return entries


def merge_channel_ids(*groups):
    """Return unique Castbox channel dicts from one or more stored lists."""
    merged = []
    for group in groups:
        merged.extend(channel_entries(group))
    return channel_entries(merged)


def episode_match(existing, incoming):
    """Return the saved episode that matches an incoming guid, enclosure, or title."""
    guid = (incoming.get("guid") or "").strip()
    enclosure = (incoming.get("enclosure_url") or "").strip()
    title_key = normalize_title(incoming.get("title"))
    release = parse_day(incoming.get("release_date"))
    if guid:
        for episode in existing:
            if episode.guid and episode.guid == guid:
                return episode
    if enclosure:
        for episode in existing:
            if episode.enclosure_url and episode.enclosure_url == enclosure:
                return episode
    if title_key:
        for episode in existing:
            if (
                normalize_title(episode.title) == title_key
                and episode.release_date == release
            ):
                return episode
    return None


def progress_rank(status, progress_percent):
    """Rank listening progress so Completed beats partial, then unstarted."""
    if status == Status.COMPLETED.value or progress_percent >= COMPLETE_PERCENT:
        return (3, COMPLETE_PERCENT)
    if status == Status.IN_PROGRESS.value or (progress_percent or 0) > 0:
        return (2, progress_percent or 0)
    return (_PROGRESS_RANK.get(status, 0), progress_percent or 0)


def remember_release_date(item):
    """Set Item.release_date to the earliest episode date when one exists."""
    earliest = (
        PodcastEpisode.objects.filter(item=item, release_date__isnull=False)
        .order_by("release_date")
        .values_list("release_date", flat=True)
        .first()
    )
    if earliest and item.release_date != earliest:
        item.release_date = earliest
        item.save(update_fields=["release_date"])
    return item.release_date


def metadata_for(item):
    """Return podcast metadata, creating a blank row when missing."""
    metadata, _created = PodcastMetadata.objects.get_or_create(item=item)
    return metadata


def completed_count(user, item):
    """Return how many of this podcast's episodes the user has completed."""
    return PodcastEpisodeStatus.objects.filter(
        user=user,
        episode__item=item,
        status=Status.COMPLETED.value,
    ).count()


def sync_podcast_progress(user, item):
    """Update Podcast.progress from completed episodes without auto-completing."""
    podcast = (
        Podcast.objects.filter(user=user, item=item).order_by("-created_at").first()
    )
    if podcast is None:
        return None
    progress = completed_count(user, item)
    if podcast.progress != progress:
        podcast.progress = progress
        podcast.save(update_fields=["progress", "progressed_at"])
    elif podcast.progressed_at is None and progress:
        podcast.progressed_at = timezone.now()
        podcast.save(update_fields=["progressed_at"])
    return podcast


def maybe_mark_in_progress(podcast):
    """Move Planning podcasts to In progress after listening starts."""
    if podcast is None:
        return
    if podcast.status in {Status.COMPLETED.value, Status.DROPPED.value}:
        return
    started = PodcastEpisodeStatus.objects.filter(
        user=podcast.user,
        episode__item=podcast.item,
        status__in=(Status.COMPLETED.value, Status.IN_PROGRESS.value),
    ).exists()
    if started and podcast.status != Status.IN_PROGRESS.value:
        podcast.status = Status.IN_PROGRESS.value
        podcast.save(update_fields=["status"])


def episode_stats(user, item):
    """Return completed, in-progress, unstarted, and total episode counts."""
    episodes = list(PodcastEpisode.objects.filter(item=item))
    statuses = {
        row.episode_id: row
        for row in PodcastEpisodeStatus.objects.filter(
            user=user,
            episode__item=item,
        )
    }
    completed = in_progress = unstarted = 0
    for episode in episodes:
        status = getattr(statuses.get(episode.id), "status", "")
        if status == Status.COMPLETED.value:
            completed += 1
        elif status == Status.IN_PROGRESS.value:
            in_progress += 1
        elif not status:
            unstarted += 1
    return {
        "completed": completed,
        "in_progress": in_progress,
        "unstarted": unstarted,
        "total": len(episodes),
    }

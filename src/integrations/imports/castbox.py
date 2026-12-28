"""Import Castbox podcasts from a normalized JSON file."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from app.models import (
    Item,
    MediaTypes,
    Podcast,
    PodcastEpisode,
    PodcastEpisodeStatus,
    PodcastMetadata,
    Sources,
    Status,
)
from app.podcasts import (
    episode_match,
    merge_channel_ids,
    normalize_title,
    parse_day,
    progress_rank,
    remember_release_date,
    sync_podcast_progress,
)

COMPLETE_PERCENT = 100
MEDIA_ID_MAX = 36


def resolve_user(username):
    """Return the named user, or the earliest user when the name is blank."""
    user_model = get_user_model()
    if username:
        try:
            return user_model.objects.get(username=username)
        except user_model.DoesNotExist as error:
            message = f"No user named {username}."
            raise ValueError(message) from error
    user = user_model.objects.order_by("pk").first()
    if user is None:
        message = "No users exist."
        raise ValueError(message)
    return user


def load_payload(path):
    """Read the normalized Castbox JSON file."""
    with Path(path).open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if isinstance(payload, dict):
        payload = payload.get("podcasts") or payload.get("channels") or []
    if not isinstance(payload, list):
        message = "Castbox JSON must be a list of podcasts."
        raise TypeError(message)
    return payload


def import_castbox(user, payload, *, dry_run=False, channels=None):
    """Merge and import podcasts. Dry-run reports without writing."""
    selected = _filter_channels(payload, channels)
    merged, merge_stats = merge_podcasts(selected)
    summary = _empty_summary()
    summary["podcasts"] = len(merged)
    summary["merged_duplicate_channels"] = merge_stats["channels"]
    summary["merged_duplicate_episodes"] = merge_stats["episodes"]
    summary["ambiguities"] = merge_stats["ambiguities"]
    for podcast in merged:
        summary["episodes"] += len(podcast["episodes"])
        _count_statuses(summary, podcast)
        if dry_run:
            continue
        _write_podcast(user, podcast)
    return summary


def merge_podcasts(entries):
    """Merge duplicate channels that share a canonical id, title, or RSS URL."""
    groups = []
    index = {}
    ambiguities = []
    merged_channels = 0
    merged_episodes = 0

    for raw in entries:
        podcast = _normalize_podcast(raw)
        keys = _podcast_keys(podcast)
        match_at = None
        for key in keys:
            if key in index:
                match_at = index[key]
                break
        if match_at is None:
            match_at = len(groups)
            groups.append(podcast)
        else:
            groups[match_at] = _merge_podcast(groups[match_at], podcast)
            merged_channels += 1
        for key in _podcast_keys(groups[match_at]):
            previous = index.get(key)
            if previous is not None and previous != match_at:
                ambiguities.append(
                    f"{groups[match_at]['title']} overlaps {groups[previous]['title']}",
                )
            index[key] = match_at

    for podcast in groups:
        before = len(podcast["episodes"])
        podcast["episodes"] = _merge_episodes(podcast["episodes"])
        merged_episodes += before - len(podcast["episodes"])

    return groups, {
        "channels": merged_channels,
        "episodes": merged_episodes,
        "ambiguities": ambiguities,
    }


def format_summary(summary, *, dry_run=False):
    """Return a readable import summary."""
    prefix = "Dry run: " if dry_run else ""
    lines = [
        f"{prefix}Podcasts: {summary['podcasts']}",
        f"Episodes: {summary['episodes']}",
        f"Merged duplicate channels: {summary['merged_duplicate_channels']}",
        f"Merged duplicate episodes: {summary['merged_duplicate_episodes']}",
        "Status breakdown: "
        + ", ".join(
            f"{name} {count}" for name, count in summary["status_breakdown"].items()
        ),
    ]
    if summary["ambiguities"]:
        lines.append("Ambiguities:")
        lines.extend(f"  - {item}" for item in summary["ambiguities"])
    else:
        lines.append("Ambiguities: none")
    return "\n".join(lines)


def _empty_summary():
    return {
        "podcasts": 0,
        "episodes": 0,
        "merged_duplicate_channels": 0,
        "merged_duplicate_episodes": 0,
        "status_breakdown": defaultdict(int),
        "ambiguities": [],
    }


def _count_statuses(summary, podcast):
    summary["status_breakdown"][_podcast_status(podcast)] += 1
    for episode in podcast["episodes"]:
        label = episode["status"] or "Unstarted"
        summary["status_breakdown"][f"episode:{label}"] += 1


def _filter_channels(payload, channels):
    if not channels:
        return payload
    wanted = {part.strip().lower() for part in channels.split(",") if part.strip()}
    selected = []
    for entry in payload:
        ids = {
            str(item.get("id") if isinstance(item, dict) else item).lower()
            for item in (entry.get("castbox_channel_ids") or [])
        }
        title = (entry.get("title") or "").lower()
        canonical = str(entry.get("canonical_id") or entry.get("slug") or "").lower()
        if wanted & ids or title in wanted or canonical in wanted:
            selected.append(entry)
    return selected


def _normalize_podcast(raw):
    channel_ids = merge_channel_ids(
        raw.get("castbox_channel_ids") or [],
        [raw["castbox_url"]] if raw.get("castbox_url") else [],
    )
    episodes = [_normalize_episode(episode) for episode in raw.get("episodes") or []]
    return {
        "canonical_id": str(raw.get("canonical_id") or raw.get("slug") or "").strip(),
        "title": (raw.get("title") or "").strip() or "Untitled podcast",
        "author": raw.get("author") or "",
        "description": raw.get("description") or "",
        "image": raw.get("image") or settings.IMG_NONE,
        "language": raw.get("language") or "",
        "rss_url": raw.get("rss_url") or "",
        "castbox_url": raw.get("castbox_url")
        or (channel_ids[0]["url"] if channel_ids else ""),
        "castbox_channel_ids": channel_ids,
        "subscribed": bool(raw.get("subscribed", True)),
        "is_ongoing": bool(raw.get("is_ongoing", True)),
        "episodes": episodes,
    }


def _normalize_episode(raw):
    status, percent = _episode_status(raw)
    return {
        "guid": (raw.get("guid") or "").strip(),
        "title": (raw.get("title") or "").strip() or "Untitled episode",
        "description": raw.get("description") or "",
        "release_date": parse_day(raw.get("release_date")),
        "duration_seconds": raw.get("duration_seconds"),
        "link": raw.get("link") or "",
        "enclosure_url": raw.get("enclosure_url") or "",
        "season_number": raw.get("season_number"),
        "episode_number": raw.get("episode_number"),
        "castbox_episode_id": str(raw.get("castbox_episode_id") or ""),
        "status": status,
        "progress_percent": percent,
        "score": raw.get("score"),
    }


def _episode_status(raw):
    status = (raw.get("status") or "").strip()
    percent = raw.get("progress_percent") or 0
    try:
        percent = int(percent)
    except (TypeError, ValueError):
        percent = 0
    percent = max(0, min(percent, COMPLETE_PERCENT))
    lowered = status.lower()
    if lowered in {"completed", "played", "finished"} or percent >= COMPLETE_PERCENT:
        return Status.COMPLETED.value, COMPLETE_PERCENT
    if lowered in {"in progress", "playing", "partial"} or percent > 0:
        return Status.IN_PROGRESS.value, percent
    return "", 0


def _podcast_keys(podcast):
    keys = []
    if podcast["canonical_id"]:
        keys.append(("id", podcast["canonical_id"].lower()))
    title = normalize_title(podcast["title"])
    if title:
        keys.append(("title", title))
    rss = (podcast["rss_url"] or "").strip().lower()
    if rss:
        keys.append(("rss", rss))
    return keys


def _merge_podcast(left, right):
    merged = dict(left)
    for field in (
        "author",
        "description",
        "image",
        "language",
        "rss_url",
        "castbox_url",
    ):
        if not merged.get(field) and right.get(field):
            merged[field] = right[field]
    if not merged.get("canonical_id"):
        merged["canonical_id"] = right.get("canonical_id") or ""
    merged["subscribed"] = left["subscribed"] or right["subscribed"]
    merged["is_ongoing"] = left["is_ongoing"] or right["is_ongoing"]
    merged["castbox_channel_ids"] = merge_channel_ids(
        left["castbox_channel_ids"],
        right["castbox_channel_ids"],
    )
    merged["episodes"] = list(left["episodes"]) + list(right["episodes"])
    return merged


def _merge_episodes(episodes):
    merged = []
    for incoming in episodes:
        match_index = None
        for index, existing in enumerate(merged):
            if _same_episode(existing, incoming):
                match_index = index
                break
        if match_index is None:
            merged.append(incoming)
            continue
        merged[match_index] = _keep_progress(merged[match_index], incoming)
    return merged


def _same_episode(left, right):
    if left.get("guid") and left.get("guid") == right.get("guid"):
        return True
    if left.get("enclosure_url") and left.get("enclosure_url") == right.get(
        "enclosure_url",
    ):
        return True
    if left.get("guid") and right.get("guid"):
        return False
    left_title = normalize_title(left.get("title"))
    right_title = normalize_title(right.get("title"))
    return (
        bool(left_title)
        and left_title == right_title
        and left.get("release_date") == right.get("release_date")
    )


def _keep_progress(left, right):
    winner, other = left, right
    if progress_rank(right["status"], right["progress_percent"]) > progress_rank(
        left["status"],
        left["progress_percent"],
    ):
        winner, other = right, left
    merged = dict(winner)
    for field in (
        "guid",
        "description",
        "link",
        "enclosure_url",
        "castbox_episode_id",
        "duration_seconds",
        "season_number",
        "episode_number",
        "release_date",
    ):
        if not merged.get(field) and other.get(field):
            merged[field] = other[field]
    return merged


def _podcast_status(podcast):
    if any(
        episode["status"] in {Status.COMPLETED.value, Status.IN_PROGRESS.value}
        for episode in podcast["episodes"]
    ):
        return Status.IN_PROGRESS.value
    if podcast.get("subscribed"):
        return Status.PLANNING.value
    return Status.PLANNING.value


def _write_podcast(user, data):
    with transaction.atomic():
        item = _get_or_create_item(data)
        metadata, _created = PodcastMetadata.objects.get_or_create(item=item)
        _update_metadata(metadata, data)
        remember_release_date(item)
        existing = list(PodcastEpisode.objects.filter(item=item))
        has_seasons = any(episode.get("season_number") for episode in data["episodes"])
        for incoming in data["episodes"]:
            if not has_seasons:
                incoming["season_number"] = None
            episode = episode_match(existing, incoming)
            if episode is None:
                episode = PodcastEpisode.objects.create(
                    item=item,
                    guid=incoming["guid"],
                    title=incoming["title"],
                    description=incoming["description"],
                    release_date=incoming["release_date"],
                    duration_seconds=incoming["duration_seconds"] or None,
                    link=incoming["link"],
                    enclosure_url=incoming["enclosure_url"],
                    season_number=incoming["season_number"],
                    episode_number=incoming["episode_number"],
                    castbox_episode_id=incoming["castbox_episode_id"],
                )
                existing.append(episode)
            else:
                _fill_episode(episode, incoming)
            _write_status(user, episode, incoming)
        remember_release_date(item)
        _write_tracking(user, item, data)


def _get_or_create_item(data):
    media_id = _media_id(data)
    item = Item.objects.filter(
        media_id=media_id,
        source=Sources.PODCAST.value,
        media_type=MediaTypes.PODCAST.value,
    ).first()
    if item is None and data["rss_url"]:
        item = (
            Item.objects.filter(
                media_type=MediaTypes.PODCAST.value,
                podcast_metadata__rss_url=data["rss_url"],
            )
            .order_by("id")
            .first()
        )
    if item is None:
        title_key = normalize_title(data["title"])
        for candidate in Item.objects.filter(media_type=MediaTypes.PODCAST.value):
            if normalize_title(candidate.title) == title_key:
                item = candidate
                break
    if item is None:
        item = Item.objects.create(
            media_id=media_id,
            source=Sources.PODCAST.value,
            media_type=MediaTypes.PODCAST.value,
            title=data["title"],
            image=data["image"] or settings.IMG_NONE,
        )
    else:
        updates = []
        if data["title"] and item.title != data["title"]:
            item.title = data["title"]
            updates.append("title")
        if data["image"] and item.image in {"", settings.IMG_NONE}:
            item.image = data["image"]
            updates.append("image")
        if updates:
            item.save(update_fields=updates)
    return item


def _update_metadata(metadata, data):
    fields = []
    for field in ("author", "description", "language", "rss_url", "castbox_url"):
        value = data.get(field) or ""
        if value and getattr(metadata, field) != value:
            setattr(metadata, field, value)
            fields.append(field)
    merged_ids = merge_channel_ids(
        metadata.castbox_channel_ids,
        data["castbox_channel_ids"],
    )
    if merged_ids != (metadata.castbox_channel_ids or []):
        metadata.castbox_channel_ids = merged_ids
        fields.append("castbox_channel_ids")
    if metadata.is_ongoing != data["is_ongoing"]:
        metadata.is_ongoing = data["is_ongoing"]
        fields.append("is_ongoing")
    if fields:
        metadata.save(update_fields=fields)


def _fill_episode(episode, incoming):
    changed = []
    for field in (
        "guid",
        "description",
        "release_date",
        "duration_seconds",
        "link",
        "enclosure_url",
        "season_number",
        "episode_number",
        "castbox_episode_id",
    ):
        value = incoming.get(field)
        current = getattr(episode, field)
        if current in (None, "") and value not in (None, ""):
            setattr(episode, field, value)
            changed.append(field)
    if changed:
        episode.save(update_fields=changed)


def _write_status(user, episode, incoming):
    status_row, created = PodcastEpisodeStatus.objects.get_or_create(
        user=user,
        episode=episode,
        defaults={
            "status": incoming["status"],
            "progress_percent": incoming["progress_percent"],
            "score": incoming.get("score"),
            "imported_at": timezone.now(),
        },
    )
    if created:
        return
    fields = []
    incoming_rank = progress_rank(incoming["status"], incoming["progress_percent"])
    current_rank = progress_rank(status_row.status, status_row.progress_percent)
    if not _user_locked(status_row) and incoming_rank > current_rank:
        status_row.status = incoming["status"]
        status_row.progress_percent = incoming["progress_percent"]
        fields.extend(["status", "progress_percent"])
    if status_row.score is None and incoming.get("score") is not None:
        status_row.score = incoming["score"]
        fields.append("score")
    if status_row.imported_at is None:
        status_row.imported_at = timezone.now()
        fields.append("imported_at")
    if fields:
        status_row.save(update_fields=[*fields, "updated_at"])


def _user_locked(status_row):
    """Return whether the user changed this episode after import."""
    if status_row.notes or status_row.score is not None:
        return True
    return status_row.status in {
        Status.PLANNING.value,
        Status.PAUSED.value,
        Status.DROPPED.value,
    }


def _write_tracking(user, item, data):
    podcast = (
        Podcast.objects.filter(user=user, item=item).order_by("-created_at").first()
    )
    target_status = _podcast_status(data)
    if podcast is None:
        podcast = Podcast(
            user=user,
            item=item,
            status=target_status,
            progress=0,
        )
        podcast.save()
    elif (
        podcast.status not in {Status.COMPLETED.value, Status.DROPPED.value}
        and target_status == Status.IN_PROGRESS.value
        and podcast.status != Status.IN_PROGRESS.value
    ):
        podcast.status = Status.IN_PROGRESS.value
        podcast.save(update_fields=["status"])
    sync_podcast_progress(user, item)


def _media_id(data):
    """Return a media_id that fits Item.media_id (36 chars)."""
    raw = data["canonical_id"] or normalize_title(data["title"]).replace(" ", "-")
    if not raw:
        return Item.generate_manual_id()
    if len(raw) <= MEDIA_ID_MAX:
        return raw
    return hashlib.sha256(raw.encode()).hexdigest()[:MEDIA_ID_MAX]

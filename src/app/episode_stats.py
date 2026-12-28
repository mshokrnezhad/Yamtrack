"""Episode progress counts and status-filter helpers for detail pages."""

from django.utils.translation import gettext as _

from app.models import Episode, MediaTypes, Status
from app.podcasts import episode_stats as podcast_episode_stats

TV_FILTERS = (
    ("all", "All"),
    ("watched", "Watched"),
    ("unwatched", "Unwatched"),
)
PODCAST_FILTERS = (
    ("all", "All"),
    ("unstarted", "Unstarted"),
    (Status.IN_PROGRESS.value, "In progress"),
    (Status.COMPLETED.value, "Completed"),
    (Status.PLANNING.value, "Planning"),
    (Status.PAUSED.value, "Paused"),
    (Status.DROPPED.value, "Dropped"),
    ("favorites", "Favorites"),
    ("downloaded", "Downloaded"),
)
DETAIL_TABS = {
    "overview",
    "seasons",
    "episodes",
    "cast",
    "repeats",
    "streaming",
    "ttb",
}


def detail_tab(request):
    """Return a safe details-page tab name from the query string."""
    tab = request.GET.get("tab") or "overview"
    if tab in DETAIL_TABS or tab.startswith("related-"):
        return tab
    return "overview"


def filter_kind(capabilities):
    """Return ``tv`` or ``podcast`` when this page can filter episodes."""
    if not capabilities.get("has_episode_status_filter"):
        return ""
    kind = capabilities.get("episode_stats_kind") or ""
    return kind if kind in {"tv", "podcast"} else ""


def allowed_filters(kind):
    """Return the allowed ``episode_status`` values for a filter kind."""
    if kind == "tv":
        return {value for value, _label in TV_FILTERS}
    if kind == "podcast":
        return {value for value, _label in PODCAST_FILTERS}
    return {"all"}


def normalize_status_filter(value, kind):
    """Return a known filter value, or ``all`` when the query is unknown."""
    if value in allowed_filters(kind):
        return value
    return "all"


def filter_choices(kind):
    """Return translated dropdown options for the shared episode filter."""
    rows = TV_FILTERS if kind == "tv" else PODCAST_FILTERS if kind == "podcast" else ()
    return [{"value": value, "label": _(label)} for value, label in rows]


def tv_matches_filter(row, status_filter):
    """Return whether a TV episode row matches watched or unwatched."""
    if status_filter in {"", "all"}:
        return True
    watched = bool(row.get("watched") or row.get("history"))
    if status_filter == "watched":
        return watched
    if status_filter == "unwatched":
        return not watched
    return True


def podcast_matches_filter(row, status_filter):
    """Return whether a podcast episode row matches the status filter."""
    if status_filter in {"", "all"}:
        return True
    if status_filter == "unstarted":
        return not row.get("status")
    if status_filter == "favorites":
        return bool(row.get("is_favorite"))
    if status_filter == "downloaded":
        return bool(row.get("is_downloaded"))
    return row.get("status") == status_filter


def matches_filter(row, status_filter, kind):
    """Return whether a shared episode row matches the active filter."""
    if kind == "tv":
        return tv_matches_filter(row, status_filter)
    if kind == "podcast":
        source = row.get("row") or row
        return podcast_matches_filter(source, status_filter)
    return True


def tv_counts_from_episodes(episodes):
    """Count watched and unwatched episodes from a processed season list."""
    total = len(episodes or [])
    watched = sum(1 for episode in episodes or [] if episode.get("history"))
    return _tv_counts(watched, total)


def tv_work_counts(user, media, current_instance):
    """Count series progress from tracked episodes and catalog totals."""
    total = _tv_series_total(media, current_instance)
    watched = 0
    if user is not None and getattr(user, "is_authenticated", False):
        watched = (
            Episode.objects.filter(
                related_season__user=user,
                item__media_id=media.get("media_id"),
                item__source=media.get("source"),
                item__media_type=MediaTypes.EPISODE.value,
            )
            .exclude(item__season_number=0)
            .values("item_id")
            .distinct()
            .count()
        )
    return _tv_counts(watched, total)


def anime_counts(media, current_instance):
    """Count anime episode progress from the tracked item and catalog total."""
    total = _as_int(media.get("max_progress"))
    if not total and current_instance is not None:
        total = _as_int(getattr(current_instance, "max_progress", 0))
    watched = 0
    if current_instance is not None:
        watched = _as_int(getattr(current_instance, "progress", 0))
    return _tv_counts(watched, total)


def podcast_counts(user, item, episodes=None):
    """Return podcast completed, in-progress, unstarted, and total counts."""
    return podcast_episode_stats(user, item, episodes)


def podcast_counts_from_rows(rows):
    """Count podcast statuses from already loaded tracking rows."""
    completed = in_progress = unstarted = 0
    for row in rows or []:
        status = row.get("status") or ""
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
        "total": len(rows or []),
    }


def build(context):
    """Return template context for the compact episode stats strip."""
    capabilities = context.get("capabilities") or {}
    if not capabilities.get("has_episode_stats"):
        return {"episode_stats_strip": {"show": False, "pills": []}}
    if context.get("selected_episode"):
        return {"episode_stats_strip": {"show": False, "pills": []}}

    counts = context.get("episode_progress")
    if not counts:
        counts = _counts_from_context(context, capabilities)
    kind = capabilities.get("episode_stats_kind") or ""
    pills = _pills(kind, counts)
    return {
        "episode_stats_strip": {
            "show": bool(pills),
            "pills": pills,
        },
    }


def _counts_from_context(context, capabilities):
    """Build counts from whatever the current detail view already loaded."""
    kind = capabilities.get("episode_stats_kind") or ""
    media = context.get("media") or {}
    current_instance = context.get("current_instance")
    request = context.get("request")
    user = getattr(request, "user", None)
    media_type = context.get("media_type")

    if kind == "podcast":
        return context.get("episode_stats") or {}
    if media_type == MediaTypes.SEASON.value:
        return tv_counts_from_episodes(media.get("episodes") or [])
    if media_type == MediaTypes.TV.value:
        return tv_work_counts(user, media, current_instance)
    if media_type == MediaTypes.ANIME.value:
        return anime_counts(media, current_instance)
    return {}


def _pills(kind, counts):
    """Turn raw counts into compact score-strip pills, including zeros."""
    if not counts:
        return []
    if kind == "tv":
        return [
            {
                "key": "watched",
                "label": _("Watched"),
                "value": counts.get("watched", 0),
            },
            {
                "key": "unwatched",
                "label": _("Unwatched"),
                "value": counts.get("unwatched", 0),
            },
            {"key": "total", "label": _("Total"), "value": counts.get("total", 0)},
        ]
    if kind == "podcast":
        return [
            {
                "key": "completed",
                "label": _("Completed"),
                "value": counts.get("completed", 0),
            },
            {
                "key": "in_progress",
                "label": _("In progress"),
                "value": counts.get("in_progress", 0),
            },
            {
                "key": "unstarted",
                "label": _("Unstarted"),
                "value": counts.get("unstarted", 0),
            },
            {"key": "total", "label": _("Total"), "value": counts.get("total", 0)},
        ]
    return []


def _tv_counts(watched, total):
    """Return watched, unwatched, and total TV episode counts."""
    watched = max(_as_int(watched), 0)
    total = max(_as_int(total), 0)
    return {
        "watched": watched,
        "unwatched": max(total - watched, 0),
        "total": total,
    }


def _tv_series_total(media, current_instance):
    """Prefer TMDB series totals already on the page, then season sums."""
    total = _as_int(media.get("max_progress"))
    if total:
        return total
    details = media.get("details") or {}
    total = _as_int(details.get("episodes"))
    if total:
        return total
    related = (media.get("related") or {}).get("seasons") or []
    season_total = 0
    for result in related:
        item = result.get("item", result) if isinstance(result, dict) else result
        if isinstance(item, dict):
            season_total += _as_int(item.get("max_progress"))
    if season_total:
        return season_total
    if current_instance is not None:
        return _as_int(getattr(current_instance, "max_progress", 0))
    return 0


def _as_int(value):
    """Return a non-negative int, or 0 when the value is missing."""
    try:
        return max(int(value), 0)
    except (TypeError, ValueError):
        return 0

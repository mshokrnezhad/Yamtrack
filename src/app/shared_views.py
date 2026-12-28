"""Context adapters that feed the four shared media views."""

from urllib.parse import urlencode

from django.core.cache import cache
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import gettext as _

from app.episode_stats import (
    detail_tab,
    filter_choices,
    filter_kind,
    matches_filter,
    normalize_status_filter,
    podcast_counts,
    podcast_counts_from_rows,
    tv_counts_from_episodes,
)
from app.models import Item, MediaTypes, Status
from app.podcasts import (
    channel_entries,
    episode_rows,
    format_duration,
    metadata_for,
    season_summaries,
)
from app.services.dominant_color import (
    FALLBACK_COLOR,
    attach_episode_colors,
    cache_key,
)
from app.templatetags.app_tags import slug
from app.view_capabilities import (
    PODCAST_EPISODE,
    PODCAST_SEASON,
    get_capabilities,
)

VIEW_CHOICES = {"list", "tile"}
ORDER_CHOICES = {"asc", "desc"}

SECTION_LIST_TEMPLATE = "app/views/section_list.html"
WORK_DETAIL_TEMPLATE = "app/views/work_detail.html"
SEASON_DETAIL_TEMPLATE = "app/views/season_detail.html"
ITEM_DETAIL_TEMPLATE = "app/views/item_detail.html"


def query_choice(request, name, allowed, default):
    """Return a GET value when it is allowed, otherwise ``default``."""
    value = request.GET.get(name) or default
    return value if value in allowed else default


def query_url(request, **updates):
    """Return the current path with selected query parameters replaced."""
    params = request.GET.copy()
    params.pop("page", None)
    for key, value in updates.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    query = params.urlencode()
    return f"{request.path}?{query}" if query else request.path


def season_number_of(row):
    """Return a related season's number for chronological sorting."""
    item = row.get("item", row) if isinstance(row, dict) else row
    if isinstance(item, dict):
        return item.get("season_number") or 0
    return getattr(item, "season_number", 0) or 0


def sort_related_seasons(media_metadata, order):
    """Sort a TV show's related seasons oldest-first or newest-first."""
    related = media_metadata.get("related") or {}
    seasons = related.get("seasons")
    if not seasons:
        return
    media_metadata["related"] = {
        **related,
        "seasons": sorted(
            seasons,
            key=season_number_of,
            reverse=order == "desc",
        ),
    }


def sort_episodes(episodes, order):
    """Return episodes in chronological or reverse chronological order."""
    return sorted(
        episodes,
        key=lambda episode: episode.get("episode_number") or 0,
        reverse=order == "desc",
    )


def podcast_item(media_id, source):
    """Return the podcast Item for a details URL."""
    return get_object_or_404(
        Item,
        media_id=media_id,
        source=source,
        media_type=MediaTypes.PODCAST.value,
    )


def podcast_view_mode(request, default="list"):
    """Return list or tile for podcast pages."""
    return query_choice(request, "view", VIEW_CHOICES, default)


def podcast_order(request, default="desc"):
    """Return oldest-first or newest-first for podcast children."""
    return query_choice(request, "order", ORDER_CHOICES, default)


def selected_podcast_episode(request, rows):
    """Return the episode settings row named by ?episode=, or None."""
    episode_param = request.GET.get("episode")
    if not episode_param:
        return None
    try:
        episode_id = int(episode_param)
    except (TypeError, ValueError) as exc:
        raise Http404 from exc
    for row in rows:
        if row["episode"].id == episode_id:
            return row
    raise Http404


def episode_in_season(row, season_param, has_seasons):
    """Return whether the episode belongs on the current season page."""
    if not has_seasons or not season_param:
        return True
    season_number = row["episode"].season_number
    if season_param == "other":
        return season_number is None
    try:
        return season_number == int(season_param)
    except (TypeError, ValueError):
        return False


def current_season_summary(season_rows, season_param):
    """Return the season card matching the current ?season= value."""
    if not season_param:
        return None
    for summary in season_rows:
        if summary["key"] == season_param:
            return summary
    return None


def season_progress_counts(completed, total):
    """Return display counts for a season header and history panel."""
    return {
        "completed": completed or 0,
        "total": total or 0,
    }


def podcast_page_url(request, **params):
    """Return the podcast detail URL with preserved view and filter params."""
    query = {}
    view_mode = params.get("view") or "list"
    if view_mode in VIEW_CHOICES:
        query["view"] = view_mode
    order = params.get("order")
    if order in ORDER_CHOICES:
        query["order"] = order
    season = params.get("season")
    if season:
        query["season"] = season
    status_filter = params.get("episode_status")
    if status_filter and status_filter != "all":
        query["episode_status"] = status_filter
    tab = params["tab"] if "tab" in params else detail_tab(request)
    if tab and tab != "overview":
        query["tab"] = tab
    episode = params.get("episode")
    if episode:
        query["episode"] = episode
    encoded = urlencode(query)
    return f"{request.path}?{encoded}" if encoded else request.path


def episode_filter_links(
    request,
    kind,
    status_filter,
    *,
    view_mode=None,
    order=None,
    season_param="",
    tv=False,
):
    """Return status filter options that keep view, order, season, and tab."""
    tab = detail_tab(request)
    links = []
    for choice in filter_choices(kind):
        value = choice["value"]
        if tv:
            url = query_url(
                request,
                episode_status=None if value == "all" else value,
            )
        else:
            url = podcast_page_url(
                request,
                view=view_mode,
                order=order,
                season=season_param,
                episode_status=value,
                tab=tab,
            )
        links.append(
            {
                "value": value,
                "label": choice["label"],
                "url": url,
                "active": status_filter == value,
            },
        )
    return links


def episode_matches_filter(row, status_filter):
    """Return whether a podcast episode row matches the status filter."""
    return matches_filter(row, status_filter, "podcast")


def sort_podcast_rows(rows, order):
    """Return podcast episode rows oldest-first or newest-first."""
    dated = [row for row in rows if row["episode"].release_date]
    undated = [row for row in rows if not row["episode"].release_date]
    dated.sort(
        key=lambda row: (
            row["episode"].release_date,
            row["episode"].episode_number or 0,
            row["episode"].id,
        ),
        reverse=order == "desc",
    )
    undated.sort(
        key=lambda row: (row["episode"].episode_number or 0, row["episode"].id),
        reverse=order == "desc",
    )
    return dated + undated


def sort_podcast_seasons(summaries, order):
    """Return season cards in the requested order, Other episodes last."""
    numbered = [row for row in summaries if row["season"] is not None]
    other = [row for row in summaries if row["season"] is None]
    numbered.sort(key=lambda row: row["season"] or 0, reverse=order == "desc")
    return numbered + other


def podcast_episode_neighbors(rows, selected):
    """Return previous and next episode rows in the current list order."""
    ids = [row["episode"].id for row in rows]
    try:
        index = ids.index(selected["episode"].id)
    except ValueError:
        return None, None
    previous_row = rows[index - 1] if index > 0 else None
    next_row = rows[index + 1] if index + 1 < len(rows) else None
    return previous_row, next_row


def tv_episode_url(source, media_id, title, season_number, episode_number):
    """Return the TV episode detail URL."""
    return reverse(
        "episode_details",
        kwargs={
            "source": source,
            "media_id": media_id,
            "title": slug(title),
            "season_number": season_number,
            "episode_number": episode_number,
        },
    )


def tv_season_url(source, media_id, title, season_number):
    """Return the TV season detail URL."""
    return reverse(
        "season_details",
        kwargs={
            "source": source,
            "media_id": media_id,
            "title": slug(title),
            "season_number": season_number,
        },
    )


def work_url(source, media_type, media_id, title):
    """Return the main work or item detail URL."""
    return reverse(
        "media_details",
        kwargs={
            "source": source,
            "media_type": media_type,
            "media_id": media_id,
            "title": slug(title),
        },
    )


def iso_date(value):
    """Return YYYY-MM-DD for a date, datetime, or ISO string."""
    if not value:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()[:10]
    return str(value)[:10]


def _season_item(result):
    """Return the season metadata dict from a wrapped or flat related row."""
    if isinstance(result, dict) and "item" in result:
        return result["item"], result.get("media")
    return result, None


def normalize_tv_season_cards(related_items):
    """Turn TV related-season rows into shared season cards."""
    cards = []
    for result in related_items or []:
        item, media = _season_item(result)
        season_number = item.get("season_number")
        progress = getattr(media, "progress", 0) if media else 0
        cards.append(
            {
                "url": tv_season_url(
                    item.get("source"),
                    item.get("media_id"),
                    item.get("title"),
                    season_number,
                ),
                "item": item,
                "media": media,
                "title": item.get("season_title") or item.get("title"),
                "image": item.get("image"),
                "dominant_color": item.get("dominant_color"),
                "season_number": season_number,
                "max_progress": item.get("max_progress"),
                "completed": progress or 0,
                "in_progress": 0,
                "total": item.get("max_progress") or 0,
                "first_air_date": iso_date(item.get("first_air_date")),
                "earliest": "",
                "latest": iso_date(item.get("first_air_date")),
                "status": getattr(media, "status", "") if media else "",
                "score": getattr(media, "formatted_score", "") if media else "",
                "kind": "tv",
                "key": str(season_number) if season_number is not None else "",
            },
        )
    return cards


def normalize_podcast_season_cards(season_rows, image, color=None):
    """Turn podcast season summaries into shared season cards."""
    return [
        {
            "url": summary.get("url"),
            "item": None,
            "media": None,
            "title": summary["label"],
            "image": image,
            "dominant_color": color,
            "season_number": summary["season"],
            "max_progress": summary["total"],
            "completed": summary["completed"],
            "in_progress": summary["in_progress"],
            "total": summary["total"],
            "first_air_date": "",
            "earliest": summary["earliest"],
            "latest": summary["latest"],
            "status": "",
            "score": "",
            "kind": "podcast",
            "key": summary["key"],
        }
        for summary in season_rows
    ]


def normalize_tv_episodes(episodes, source, media_id, title, season_number):
    """Turn processed TV episodes into shared episode rows."""
    rows = []
    for episode in episodes:
        history = episode.get("history") or []
        rows.append(
            {
                "kind": "tv",
                "episode": episode,
                "title": episode.get("title"),
                "episode_number": episode.get("episode_number"),
                "date": iso_date(episode.get("air_date")),
                "runtime": episode.get("runtime"),
                "image": episode.get("image"),
                "overview": episode.get("overview"),
                "history": history,
                "watched": bool(history),
                "watch_count": len(history),
                "dominant_color": episode.get("dominant_color"),
                "url": tv_episode_url(
                    source,
                    media_id,
                    title,
                    season_number,
                    episode["episode_number"],
                ),
                "badge": "",
                "status": "",
                "progress_percent": 0,
                "is_favorite": False,
                "is_downloaded": False,
            },
        )
    return rows


def normalize_podcast_episodes(rows, image, color=None):
    """Turn podcast tracking rows into shared episode rows."""
    normalized = []
    for row in rows:
        episode = row["episode"]
        status = row.get("status")
        normalized.append(
            {
                "kind": "podcast",
                "row": row,
                "episode": episode,
                "title": episode.title,
                "episode_number": episode.episode_number,
                "date": iso_date(episode.release_date),
                "runtime": row.get("duration"),
                "image": image,
                "dominant_color": color,
                "overview": episode.description,
                "url": row.get("settings_url"),
                "history": [],
                "watched": status == Status.COMPLETED.value,
                "watch_count": 0,
                "badge": row.get("badge"),
                "status": status,
                "progress_percent": row.get("progress_percent") or 0,
                "start_date": row.get("start_date"),
                "end_date": row.get("end_date"),
                "score": row.get("score"),
                "notes": row.get("notes") or "",
                "is_favorite": row.get("is_favorite"),
                "is_downloaded": row.get("is_downloaded"),
            },
        )
    return normalized


def podcast_detail_bundle(request, media_id, source):
    """Load podcast rows and decide work, season, or episode view."""
    item = podcast_item(media_id, source)
    metadata = metadata_for(item)
    caps = get_capabilities(MediaTypes.PODCAST.value)
    view_mode = podcast_view_mode(request, caps["default_season_view"])
    order = podcast_order(request, caps["default_child_order"])
    status_filter = normalize_status_filter(
        request.GET.get("episode_status", "all"),
        "podcast",
    )
    season_param = request.GET.get("season") or ""
    tab = detail_tab(request)
    rows = episode_rows(request.user, item)
    has_seasons = any(row["episode"].season_number for row in rows)
    selected = selected_podcast_episode(request, rows)
    show_seasons = has_seasons and not season_param and selected is None
    season_rows = (
        sort_podcast_seasons(season_summaries(rows), order) if has_seasons else []
    )
    for summary in season_rows:
        summary["url"] = podcast_page_url(
            request,
            view=view_mode,
            order=order,
            season=summary["key"],
            episode_status=status_filter,
            tab=tab,
        )
    visible = []
    if selected is None and not show_seasons:
        visible = [
            row
            for row in rows
            if episode_in_season(row, season_param, has_seasons)
            and episode_matches_filter(row, status_filter)
        ]
        visible = sort_podcast_rows(visible, order)
        for row in visible:
            row["settings_url"] = podcast_page_url(
                request,
                view=view_mode,
                order=order,
                season=season_param,
                episode_status=status_filter,
                episode=row["episode"].id,
            )
    current_season = current_season_summary(season_rows, season_param)
    season_rows_for_stats = [
        row for row in rows if episode_in_season(row, season_param, has_seasons)
    ]
    if season_param and has_seasons:
        progress_counts = podcast_counts_from_rows(season_rows_for_stats)
    else:
        progress_counts = podcast_counts(
            request.user,
            item,
            [row["episode"] for row in rows],
        )
    lists = list(
        item.custom_lists.filter(owner=request.user).values_list("name", flat=True),
    )
    if selected is not None:
        page = "item"
        capability_type = PODCAST_EPISODE
    elif season_param and has_seasons:
        page = "season"
        capability_type = PODCAST_SEASON
    else:
        page = "work"
        capability_type = MediaTypes.PODCAST.value

    previous_row, next_row = (None, None)
    if selected is not None:
        ordered_for_nav = sort_podcast_rows(
            [
                row
                for row in rows
                if episode_in_season(
                    row,
                    season_param
                    or (
                        "other"
                        if has_seasons and selected["episode"].season_number is None
                        else (
                            str(selected["episode"].season_number)
                            if has_seasons and selected["episode"].season_number
                            else ""
                        )
                    ),
                    has_seasons,
                )
            ],
            order,
        )
        previous_row, next_row = podcast_episode_neighbors(ordered_for_nav, selected)

    poster_color = cache.get(cache_key(item.image)) or FALLBACK_COLOR
    back_url, back_label, back_title = _podcast_back(
        request,
        item,
        view_mode=view_mode,
        order=order,
        status_filter=status_filter,
        season_param=season_param,
        has_seasons=has_seasons,
        selected=selected,
        current_season=current_season,
        page=page,
    )
    return {
        "podcast_item": item,
        "podcast_metadata": metadata,
        "castbox_channels": channel_entries(metadata.castbox_channel_ids),
        "episode_stats": progress_counts,
        "episode_progress": progress_counts,
        "episode_rows": visible,
        "season_rows": season_rows,
        "season_cards": normalize_podcast_season_cards(
            season_rows,
            item.image,
            poster_color,
        ),
        "shared_episodes": normalize_podcast_episodes(
            visible,
            item.image,
            poster_color,
        ),
        "current_season": current_season,
        "season_progress": (
            season_progress_counts(
                current_season["completed"],
                current_season["total"],
            )
            if page == "season" and current_season
            else None
        ),
        "selected_episode": selected,
        "selected_duration": (
            format_duration(selected["episode"].duration_seconds) if selected else ""
        ),
        "has_seasons": has_seasons,
        "show_seasons": show_seasons,
        "season_param": season_param,
        "view_mode": view_mode,
        "order_mode": order,
        "episode_status": status_filter,
        "episode_filters": episode_filter_links(
            request,
            "podcast",
            status_filter,
            view_mode=view_mode,
            order=order,
            season_param=season_param,
        ),
        "detail_tab": tab,
        "list_url": podcast_page_url(
            request,
            view="list",
            order=order,
            season=season_param,
            episode_status=status_filter,
            tab=tab,
            episode=selected["episode"].id if selected else None,
        ),
        "tile_url": podcast_page_url(
            request,
            view="tile",
            order=order,
            season=season_param,
            episode_status=status_filter,
            tab=tab,
            episode=selected["episode"].id if selected else None,
        ),
        "asc_url": podcast_page_url(
            request,
            view=view_mode,
            order="asc",
            season=season_param,
            episode_status=status_filter,
            tab=tab,
        ),
        "desc_url": podcast_page_url(
            request,
            view=view_mode,
            order="desc",
            season=season_param,
            episode_status=status_filter,
            tab=tab,
        ),
        "seasons_url": podcast_page_url(
            request,
            view=view_mode,
            order=order,
            tab=tab,
        ),
        "episodes_back_url": back_url,
        "back_url": back_url,
        "back_label": back_label,
        "back_title": back_title,
        "status_choices": Status.choices,
        "completed_status": Status.COMPLETED.value,
        "podcast_lists": lists,
        "podcast_page": page,
        "capability_type": capability_type,
        "capabilities": get_capabilities(capability_type),
        "prev_episode_url": (
            podcast_page_url(
                request,
                view=view_mode,
                order=order,
                season=season_param,
                episode_status=status_filter,
                tab=tab,
                episode=previous_row["episode"].id,
            )
            if previous_row
            else ""
        ),
        "next_episode_url": (
            podcast_page_url(
                request,
                view=view_mode,
                order=order,
                season=season_param,
                episode_status=status_filter,
                tab=tab,
                episode=next_row["episode"].id,
            )
            if next_row
            else ""
        ),
        "parent_title": item.title,
        "parent_url": work_url(
            source,
            MediaTypes.PODCAST.value,
            media_id,
            item.title,
        ),
    }


def _podcast_back(request, item, **state):
    """Return the parent URL, label, and title for podcast season or episode pages."""
    view_mode = state["view_mode"]
    order = state["order"]
    page = state["page"]
    work = podcast_page_url(request, view=view_mode, order=order)
    if page == "work":
        return work, "", ""
    if page == "season":
        return work, _("← Back to %(title)s") % {"title": item.title}, item.title
    selected = state["selected"]
    has_seasons = state["has_seasons"]
    season = state["season_param"]
    current_season = state["current_season"]
    if has_seasons and not season and selected:
        number = selected["episode"].season_number
        season = "other" if number is None else str(number)
    parent = podcast_page_url(
        request,
        view=view_mode,
        order=order,
        season=season if has_seasons else "",
        episode_status=state["status_filter"],
        tab=detail_tab(request),
    )
    if has_seasons:
        if current_season:
            title = current_season["label"]
        elif selected and selected["episode"].season_number:
            title = _("Season %(season)s") % {
                "season": selected["episode"].season_number,
            }
        else:
            title = _("Other episodes")
    else:
        title = _("Episodes")
    return parent, _("← Back to %(title)s") % {"title": title}, title


def tv_season_episode_context(request, season_metadata, source, media_id, title):
    """Add shared episode rows, toggles, and optional tile colors."""
    caps = get_capabilities(MediaTypes.SEASON.value)
    episodes_view = query_choice(
        request,
        "episodes_view",
        VIEW_CHOICES,
        caps["default_episode_view"],
    )
    episodes_order = query_choice(
        request,
        "episodes_order",
        ORDER_CHOICES,
        caps["default_child_order"],
    )
    season_metadata["episodes"] = sort_episodes(
        season_metadata.get("episodes") or [],
        episodes_order,
    )
    if episodes_view == "tile":
        attach_episode_colors(season_metadata["episodes"])
    season_number = season_metadata.get("season_number")
    kind = filter_kind(caps)
    status_filter = normalize_status_filter(
        request.GET.get("episode_status", "all"),
        kind,
    )
    shared_episodes = normalize_tv_episodes(
        season_metadata["episodes"],
        source,
        media_id,
        title,
        season_number,
    )
    visible_episodes = [
        row for row in shared_episodes if matches_filter(row, status_filter, kind)
    ]
    return {
        "episodes_view": episodes_view,
        "episodes_order": episodes_order,
        "episodes_list_url": query_url(request, episodes_view="list"),
        "episodes_tile_url": query_url(request, episodes_view="tile"),
        "episodes_asc_url": query_url(request, episodes_order="asc"),
        "episodes_desc_url": query_url(request, episodes_order="desc"),
        "view_mode": episodes_view,
        "order_mode": episodes_order,
        "list_url": query_url(request, episodes_view="list"),
        "tile_url": query_url(request, episodes_view="tile"),
        "asc_url": query_url(request, episodes_order="asc"),
        "desc_url": query_url(request, episodes_order="desc"),
        "shared_episodes": visible_episodes,
        "episode_status": status_filter,
        "episode_filters": episode_filter_links(
            request,
            kind,
            status_filter,
            tv=True,
        ),
        "episode_progress": tv_counts_from_episodes(season_metadata["episodes"]),
        "detail_tab": detail_tab(request),
        "episode_tile_mode": caps["episode_tile_mode"],
    }


def tv_work_season_context(request, media_metadata):
    """Add TV season toggles and shared season cards."""
    caps = get_capabilities(MediaTypes.TV.value)
    seasons_view = query_choice(
        request,
        "seasons_view",
        VIEW_CHOICES,
        caps["default_season_view"],
    )
    seasons_order = query_choice(
        request,
        "seasons_order",
        ORDER_CHOICES,
        caps["default_child_order"],
    )
    sort_related_seasons(media_metadata, seasons_order)
    related = (media_metadata.get("related") or {}).get("seasons") or []
    return {
        "seasons_view": seasons_view,
        "seasons_order": seasons_order,
        "seasons_list_url": query_url(request, seasons_view="list"),
        "seasons_tile_url": query_url(request, seasons_view="tile"),
        "seasons_asc_url": query_url(request, seasons_order="asc"),
        "seasons_desc_url": query_url(request, seasons_order="desc"),
        "view_mode": seasons_view,
        "order_mode": seasons_order,
        "list_url": query_url(request, seasons_view="list"),
        "tile_url": query_url(request, seasons_view="tile"),
        "asc_url": query_url(request, seasons_order="asc"),
        "desc_url": query_url(request, seasons_order="desc"),
        "season_cards": normalize_tv_season_cards(related),
        "show_seasons": bool(related),
        "has_seasons": bool(related),
        "detail_tab": detail_tab(request),
    }


def pick_tv_episode(episodes, episode_number):
    """Return the processed episode dict, or raise 404."""
    for episode in episodes:
        if episode.get("episode_number") == int(episode_number):
            return episode
    raise Http404


def tv_episode_neighbors(episodes, episode_number):
    """Return previous and next processed episodes in chronological order."""
    ordered = sort_episodes(episodes, "asc")
    numbers = [episode.get("episode_number") for episode in ordered]
    try:
        index = numbers.index(int(episode_number))
    except ValueError:
        return None, None
    previous_episode = ordered[index - 1] if index > 0 else None
    next_episode = ordered[index + 1] if index + 1 < len(ordered) else None
    return previous_episode, next_episode

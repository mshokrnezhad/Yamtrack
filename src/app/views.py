import logging
from pathlib import Path
from urllib.parse import unquote, urlencode

import requests
from celery.result import AsyncResult
from defusedxml.ElementTree import ParseError
from django.apps import apps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Prefetch, prefetch_related_objects
from django.http import (
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseForbidden,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from app import (
    config,
    dashboard,
    episode_stats,
    helpers,
    history_processor,
    public,
    ratings,
    shared_views,
)
from app import home as home_helpers
from app import statistics as stats
from app.forms import EpisodeForm, ManualItemForm, get_form_class
from app.models import (
    TV,
    BasicMedia,
    Episode,
    Item,
    MediaTypes,
    PodcastEpisode,
    PodcastEpisodeStatus,
    PodcastMetadata,
    Season,
    Sources,
    Status,
    UserMessage,
)
from app.podcasts import (
    COMPLETE_PERCENT,
    maybe_mark_in_progress,
    metadata_for,
    sync_podcast_progress,
)
from app.providers import manual, services, tmdb
from app.release_dates import remember_release_date
from app.services.dominant_color import attach_episode_colors, attach_media_color
from app.services.podcast_rss import refresh_item as refresh_podcast_rss
from app.templatetags import app_tags
from app.view_capabilities import get_capabilities
from app.year_filter import inactive_year, year_context
from events.models import Event
from users.models import (
    DateFormatChoices,
    HomeSortChoices,
    MediaSortChoices,
    MediaStatusChoices,
    User,
)

logger = logging.getLogger(__name__)
PARENT_SEARCH_LIMIT = 20
VIEW_CHOICES = shared_views.VIEW_CHOICES
ORDER_CHOICES = shared_views.ORDER_CHOICES
_query_choice = shared_views.query_choice
_query_url = shared_views.query_url


def _home_year(year, section_key):
    """Release year applies to the in-progress lists on Home."""
    if section_key == Status.IN_PROGRESS.value:
        return year["bounds"]
    return None


def _list_year(request, target_user, media_type):
    """Year control for movie, TV, and season libraries. Saved on your own page."""
    if media_type not in {
        MediaTypes.MOVIE.value,
        MediaTypes.TV.value,
        MediaTypes.SEASON.value,
    }:
        return inactive_year()
    return year_context(
        request,
        save=request.user == target_user,
        owner=target_user,
    )


@require_GET
def home(request):
    """Home page with media items in progress and planning."""
    sort_by = request.user.update_preference("home_sort", request.GET.get("sort"))
    media_type_to_load = request.GET.get("load_media_type")
    section_to_load = request.GET.get("load_status", Status.IN_PROGRESS.value)
    hide_unreleased_param = request.GET.get("hide_unreleased")
    hide_unreleased = request.user.update_preference(
        "home_hide_unreleased",
        None if hide_unreleased_param is None else hide_unreleased_param == "true",
    )
    year = year_context(request, save=True)
    items_limit = 14

    # If this is an HTMX request to load more items for a specific media type
    if request.headers.get("HX-Request") and media_type_to_load:
        list_by_type = home_helpers.get_home_media_types(
            request,
            sort_by,
            section_to_load,
            items_limit,
            media_type_to_load,
            hide_unreleased=hide_unreleased,
            year=_home_year(year, section_to_load),
        )
        return render(
            request,
            "app/components/home_grid.html",
            {
                "media_list": list_by_type.get(
                    media_type_to_load,
                    {"items": [], "total": 0},
                ),
                "home_status": section_to_load,
            },
        )

    home_sections = [
        home_helpers.build_home_section(
            section_key,
            home_helpers.get_home_media_types(
                request,
                sort_by,
                section_key,
                items_limit,
                hide_unreleased=hide_unreleased,
                year=_home_year(year, section_key),
            ),
        )
        for section_key in (Status.IN_PROGRESS.value, Status.PLANNING.value)
    ]

    context = {
        "home_sections": home_sections,
        "current_sort": sort_by,
        "current_sort_label": dict(HomeSortChoices.choices).get(sort_by, sort_by),
        "sort_choices": HomeSortChoices.choices,
        "hide_unreleased": hide_unreleased,
        "items_limit": items_limit,
        "year": year,
    }
    return render(request, "app/home.html", context)


@require_POST
def dashboard_refresh(request):
    """Queue a calendar reload and a status re-check for the current user."""
    task_id = dashboard.queue_refresh(request.user)
    return render(
        request,
        "app/components/dashboard_refresh.html",
        {"task_id": task_id},
    )


@require_GET
def dashboard_refresh_status(request, task_id):
    """Reload the dashboard once the refresh job has finished."""
    if not dashboard.refresh_is_current(request.user, task_id):
        return render(
            request,
            "app/components/dashboard_refresh.html",
            {"task_id": None},
        )
    if AsyncResult(task_id).ready():
        response = HttpResponse()
        response["HX-Refresh"] = "true"
        return response
    return HttpResponse(status=204)


@login_not_required
@require_GET
def root(request):
    """Send yourself to Home, and everyone else to the public summary or login."""
    if request.user.is_authenticated:
        return redirect("dashboard")
    owner = public.public_user()
    if owner is None:
        return redirect_to_login(reverse("dashboard"))
    html = cache.get(public.cache_key(owner))
    if html is None:
        html = render_to_string(
            "app/public_summary.html",
            public.summary(owner),
            request=request,
        )
        cache.set(public.cache_key(owner), html, public.CACHE_SECONDS)
    return HttpResponse(html)


@require_GET
def dashboard_view(request):
    """Home: the chooser for the movie, series, game, book, and podcast dashboards."""
    return render(
        request,
        "app/dashboard_home.html",
        {"marquee_items": dashboard.marquee_items(request.user)},
    )


@require_GET
def dashboard_movies(request):
    """Movie rows for the logged-in user."""
    year = year_context(request, save=True)
    return render(
        request,
        "app/dashboard.html",
        {
            "page_title": _("Movies"),
            "show_refresh": False,
            "rows": dashboard.build_movie_rows(
                request.user,
                year=year["bounds"],
                year_label=year["value"],
            ),
            "year": year,
        },
    )


@require_GET
def dashboard_series(request):
    """Series rows for the logged-in user."""
    year = year_context(request, save=True)
    return render(
        request,
        "app/dashboard.html",
        {
            "page_title": _("Series"),
            "show_refresh": True,
            "rows": dashboard.build_series_rows(
                request.user,
                year=year["bounds"],
                year_label=year["value"],
            ),
            "year": year,
        },
    )


@require_GET
def dashboard_games(request):
    """Game rows for the logged-in user."""
    return render(
        request,
        "app/dashboard.html",
        {
            "page_title": _("Games"),
            "show_refresh": False,
            "rows": dashboard.build_game_rows(request.user),
        },
    )


@require_GET
def dashboard_books(request):
    """Book rows for the logged-in user."""
    return render(
        request,
        "app/dashboard.html",
        {
            "page_title": _("Books"),
            "show_refresh": False,
            "rows": dashboard.build_book_rows(request.user),
        },
    )


@require_GET
def dashboard_podcasts(request):
    """Podcast rows for the logged-in user."""
    return render(
        request,
        "app/dashboard.html",
        {
            "page_title": _("Podcasts"),
            "show_refresh": False,
            "rows": dashboard.build_podcast_rows(request.user),
        },
    )


@require_GET
def dashboard_row(request, row_key):
    """One dashboard row, without the ten-item cap."""
    year_row = dashboard.filters_by_year(row_key)
    year = year_context(request, save=True) if year_row else inactive_year()
    context = dashboard.row_page(
        request.user,
        row_key,
        request.GET.get("page"),
        year=year["bounds"] if year_row else None,
        year_label=year["value"] if year_row else "",
    )
    if context is None:
        msg = "Dashboard row not found"
        raise Http404(msg)
    context["year"] = year
    view_mode = _query_choice(request, "view", VIEW_CHOICES, "tile")
    context["view_mode"] = view_mode
    context["list_url"] = _query_url(request, view="list")
    context["tile_url"] = _query_url(request, view="tile")
    context["section_kind"] = "dashboard"
    context["capabilities"] = {"has_year_filter": year_row}
    template = shared_views.SECTION_LIST_TEMPLATE
    if request.headers.get("HX-Request"):
        if view_mode == "list":
            template = "app/components/dashboard_list_items.html"
        else:
            template = "app/components/dashboard_grid_items.html"
    return render(request, template, context)


@require_POST
def progress_edit(request, media_type, instance_id):
    """Increase or decrease the progress of a media item from home page."""
    operation = request.POST["operation"]
    hide_unreleased = request.user.home_hide_unreleased
    home_status = request.POST.get("home_status")

    media = helpers.get_owned_media_or_404(
        request, media_type, instance_id, prefetch=True
    )

    if operation == "increase":
        media.increase_progress()
    elif operation == "decrease":
        media.decrease_progress()

    if media_type == MediaTypes.SEASON.value:
        # clear prefetch cache to get the updated episodes
        media.refresh_from_db()
        prefetch_related_objects(
            [media],
            Prefetch(
                "episodes",
                queryset=Episode.objects.select_related("item"),
            ),
            Prefetch(
                "item__event_set",
                queryset=Event.objects.all(),
                to_attr="prefetched_events",
            ),
        )

    if hide_unreleased and home_status == Status.IN_PROGRESS.value:
        if media_type == MediaTypes.SEASON.value:
            BasicMedia.objects.annotate_max_progress([media], media_type)
        BasicMedia.objects._annotate_next_event([media])

        if not home_helpers.is_active_in_progress_media(media):
            response = HttpResponse()
            response["HX-Retarget"] = f"#home-media-{media.item.media_type}-{media.id}"
            response["HX-Reswap"] = "delete"
            return response

    context = {
        "media": media,
        "home_status": home_status,
    }
    return render(
        request,
        "app/components/progress_changer.html",
        context,
    )


@login_not_required
@require_GET
def media_list(request, username, media_type):
    """Return the media list page."""
    target_user = get_object_or_404(User, username=username)

    # if user is looking at own page then update preferences
    if request.user == target_user:
        layout = target_user.update_preference(
            f"{media_type}_layout",
            request.GET.get("layout"),
        )
        sort_filter = target_user.update_preference(
            f"{media_type}_sort",
            request.GET.get("sort"),
        )
        status_filter = target_user.update_preference(
            f"{media_type}_status",
            request.GET.get("status"),
        )
    else:
        # privacy check then media type check
        if target_user.profile_private:
            msg = "User not found"
            raise Http404(msg)

        enabled_media_types = target_user.get_enabled_media_types()
        if not enabled_media_types:
            msg = "User doesn't have any media types enabled"
            raise Http404(msg)

        if media_type not in enabled_media_types:
            return redirect(
                "medialist",
                username=target_user.username,
                media_type=enabled_media_types[0],
            )

        layout = target_user.get_valid_preference(
            f"{media_type}_layout",
            request.GET.get("layout"),
        )
        sort_filter = target_user.get_valid_preference(
            f"{media_type}_sort",
            request.GET.get("sort"),
        )
        status_filter = target_user.get_valid_preference(
            f"{media_type}_status",
            request.GET.get("status"),
        )

    search_query = request.GET.get("search", "")
    page = request.GET.get("page", 1)

    # Prepare status filter for database query
    if not status_filter:
        status_filter = MediaStatusChoices.ALL

    year = _list_year(request, target_user, media_type)

    # Get media list with filters applied
    media_queryset = BasicMedia.objects.get_media_list(
        user=target_user,
        media_type=media_type,
        status_filter=status_filter,
        sort_filter=sort_filter,
        search=search_query,
        year=year["bounds"],
    )

    # Paginate results
    items_per_page = 32
    paginator = Paginator(media_queryset, items_per_page)
    media_page = paginator.get_page(page)

    BasicMedia.objects.annotate_max_progress(
        media_page.object_list,
        media_type,
    )

    context = {
        "media_type": media_type,
        "media_type_plural": app_tags.media_type_readable_plural(media_type).lower(),
        "media_list": media_page,
        "current_layout": layout,
        "layout_class": ".media-grid" if layout == "grid" else "tbody",
        "current_sort": sort_filter,
        "current_status": status_filter,
        "sort_choices": MediaSortChoices.choices,
        "status_choices": MediaStatusChoices.choices,
        "target_user": target_user,
        "year": year,
    }

    # Handle HTMX requests for partial updates. Soft-navigation requests (e.g.
    # after saving from an edit modal) need the full page for the body swap.
    if request.headers.get("HX-Request") and not request.headers.get(
        "X-Soft-Navigation"
    ):
        # Filtering from empty list
        if request.headers.get("HX-Target") == "empty_list":
            # If still empty, keep user in the same page
            if not media_page.object_list:
                return HttpResponse(status=204)
            response = HttpResponse()
            response["HX-Redirect"] = reverse(
                "medialist", args=[target_user.username, media_type]
            )
            return response
        if layout == "grid":
            template_name = "app/components/media_grid_items.html"
        else:
            template_name = "app/components/media_table_items.html"
    else:
        template_name = shared_views.SECTION_LIST_TEMPLATE

    context["section_kind"] = "library"
    context["capabilities"] = get_capabilities(media_type)
    return render(request, template_name, context)


@require_GET
def media_search(request):
    """Return the media search page."""
    media_type = request.user.update_preference(
        "last_search_type",
        request.GET["media_type"],
    )
    query = request.GET["q"]
    page = int(request.GET.get("page", 1))
    layout = request.GET.get("layout", "grid")

    # only receives source when searching with secondary source
    source = request.GET.get(
        "source",
        config.get_default_source_name(media_type).value,
    )

    data = services.search(
        media_type,
        query,
        page,
        source,
        show_adult_titles=request.user.show_adult_titles,
    )

    # Enrich search results with user tracking data
    if data.get("results"):
        data["results"] = helpers.enrich_items_with_user_data(
            request, data["results"], "search"
        )

    context = {
        "data": data,
        "source": source,
        "media_type": media_type,
        "layout": layout,
    }

    return render(request, "app/search.html", context)


@require_GET
def media_details(request, source, media_type, media_id, title):  # noqa: ARG001 title for URL
    """Return the details page for a media item."""
    media_metadata = services.get_media_metadata(media_type, media_id, source)
    user_medias = BasicMedia.objects.filter_media_prefetch(
        request.user,
        media_id,
        media_type,
        source,
    )
    current_instance = user_medias[0] if user_medias else None

    if current_instance is not None:
        helpers.refresh_item_image_if_missing(
            current_instance.item, media_metadata.get("image")
        )

    # Enrich related items with user tracking data
    if media_metadata.get("related"):
        for section_name, related_items in media_metadata["related"].items():
            if related_items:
                media_metadata["related"][section_name] = (
                    helpers.enrich_items_with_user_data(
                        request, related_items, section_name
                    )
                )

    if media_type in ["tv", "movie"]:
        watch_providers = tmdb.filter_providers(
            media_metadata.get("providers"), request.user.watch_provider_region
        )
    else:
        watch_providers = None

    context = {
        "media": media_metadata,
        "media_type": media_type,
        "user_medias": user_medias,
        "current_instance": current_instance,
        "watch_providers": watch_providers,
        "watch_provider_region": request.user.watch_provider_region,
        "public_ratings": ratings.page_context(
            request.user,
            source,
            media_type,
            media_id,
        ),
    }
    if media_type == MediaTypes.PODCAST.value:
        attach_media_color(media_metadata)
        context.update(shared_views.podcast_detail_bundle(request, media_id, source))
        page = context["podcast_page"]
        if page == "item":
            return render(request, shared_views.ITEM_DETAIL_TEMPLATE, context)
        if page == "season":
            return render(request, shared_views.SEASON_DETAIL_TEMPLATE, context)
        return render(request, shared_views.WORK_DETAIL_TEMPLATE, context)

    capabilities = get_capabilities(media_type)
    context["capabilities"] = capabilities
    context["capability_type"] = media_type
    context["selected_episode"] = None
    attach_media_color(media_metadata)
    return _render_standard_detail(
        request,
        context,
        media_type,
        media_metadata,
        current_instance,
    )


def _render_standard_detail(
    request,
    context,
    media_type,
    media_metadata,
    current_instance,
):
    """Render the shared work or item page for non-podcast catalog titles."""
    if media_type == MediaTypes.TV.value:
        context.update(shared_views.tv_work_season_context(request, media_metadata))
        context["episode_progress"] = episode_stats.tv_work_counts(
            request.user,
            media_metadata,
            current_instance,
        )
        return render(request, shared_views.WORK_DETAIL_TEMPLATE, context)
    if media_type == MediaTypes.ANIME.value:
        context["episode_progress"] = episode_stats.anime_counts(
            media_metadata,
            current_instance,
        )
    return render(request, shared_views.ITEM_DETAIL_TEMPLATE, context)


@require_GET
def season_details(request, source, media_id, title, season_number):
    """Return the details page for a season."""
    tv_with_seasons_metadata = services.get_media_metadata(
        "tv_with_seasons",
        media_id,
        source,
        [season_number],
    )
    season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]

    user_medias = BasicMedia.objects.filter_media_prefetch(
        request.user,
        media_id,
        MediaTypes.SEASON.value,
        source,
        season_number=season_number,
    )

    current_instance = user_medias[0] if user_medias else None
    episodes_in_db = current_instance.episodes.all() if current_instance else []

    if current_instance is not None:
        helpers.refresh_item_image_if_missing(
            current_instance.item, season_metadata.get("image")
        )

    if source == Sources.MANUAL.value:
        season_metadata["episodes"] = manual.process_episodes(
            season_metadata,
            episodes_in_db,
        )
    else:
        season_metadata["episodes"] = tmdb.process_episodes(
            season_metadata,
            episodes_in_db,
        )

    # Enrich related items with user tracking data
    if season_metadata.get("related"):
        for section_name, related_items in season_metadata["related"].items():
            if related_items:
                season_metadata["related"][section_name] = (
                    helpers.enrich_items_with_user_data(
                        request,
                        related_items,
                        section_name,
                    )
                )

    context = {
        "media": season_metadata,
        "tv": tv_with_seasons_metadata,
        "media_type": MediaTypes.SEASON.value,
        "user_medias": user_medias,
        "current_instance": current_instance,
        "watch_providers": tmdb.filter_providers(
            season_metadata.get("providers"), request.user.watch_provider_region
        ),
        "watch_provider_region": request.user.watch_provider_region,
        "public_ratings": ratings.page_context(
            request.user,
            source,
            MediaTypes.SEASON.value,
            media_id,
        ),
        "capabilities": get_capabilities(MediaTypes.SEASON.value),
        "capability_type": MediaTypes.SEASON.value,
        "season_progress": shared_views.season_progress_counts(
            current_instance.progress if current_instance else 0,
            (
                getattr(current_instance, "max_progress", None)
                if current_instance
                else None
            )
            or season_metadata.get("max_progress")
            or len(season_metadata.get("episodes") or []),
        ),
        "back_url": shared_views.work_url(
            source,
            MediaTypes.TV.value,
            media_id,
            season_metadata.get("title") or title,
        ),
        "back_label": _("← Back to %(title)s")
        % {"title": season_metadata.get("title") or title},
        "back_title": season_metadata.get("title") or title,
        "parent_url": shared_views.work_url(
            source,
            MediaTypes.TV.value,
            media_id,
            season_metadata.get("title") or title,
        ),
        "parent_title": season_metadata.get("title") or title,
        "season_param": str(season_number),
    }
    if season_metadata.get("season_number") is None:
        season_metadata["season_number"] = season_number
    related = tv_with_seasons_metadata.get("related") or {}
    related_seasons = related.get("seasons") or []
    attach_media_color(season_metadata)
    context["season_cards"] = shared_views.normalize_tv_season_cards(related_seasons)
    shared_views.attach_card_colors(context["season_cards"])
    query_params = request.GET.copy()
    query_params.pop("tab", None)
    query = query_params.urlencode()
    if query:
        for card in context["season_cards"]:
            card["url"] = f"{card['url']}?{query}"
    context.update(
        shared_views.tv_season_episode_context(
            request,
            season_metadata,
            source,
            media_id,
            season_metadata.get("title") or title,
        ),
    )
    return render(request, shared_views.SEASON_DETAIL_TEMPLATE, context)


@require_GET
def episode_details(request, source, media_id, title, season_number, episode_number):
    """Return the shared item page for one TV episode."""
    tv_with_seasons_metadata = services.get_media_metadata(
        "tv_with_seasons",
        media_id,
        source,
        [season_number],
    )
    season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]
    user_medias = BasicMedia.objects.filter_media_prefetch(
        request.user,
        media_id,
        MediaTypes.SEASON.value,
        source,
        season_number=season_number,
    )
    current_instance = user_medias[0] if user_medias else None
    episodes_in_db = current_instance.episodes.all() if current_instance else []
    if source == Sources.MANUAL.value:
        season_metadata["episodes"] = manual.process_episodes(
            season_metadata,
            episodes_in_db,
        )
    else:
        season_metadata["episodes"] = tmdb.process_episodes(
            season_metadata,
            episodes_in_db,
        )
    if season_metadata.get("season_number") is None:
        season_metadata["season_number"] = season_number
    episode = shared_views.pick_tv_episode(
        season_metadata.get("episodes") or [],
        episode_number,
    )
    attach_episode_colors([episode])
    attach_media_color(episode)
    previous_episode, next_episode = shared_views.tv_episode_neighbors(
        season_metadata.get("episodes") or [],
        episode_number,
    )
    show_title = season_metadata.get("title") or title
    media = {
        **episode,
        "title": show_title,
        "episode_title": episode.get("title"),
        "synopsis": episode.get("overview") or "",
        "season_title": season_metadata.get("season_title"),
        "details": {
            "season": season_number,
            "episode": episode_number,
            "air_date": episode.get("air_date"),
            "runtime": episode.get("runtime"),
        },
        "genres": season_metadata.get("genres") or [],
        "cast": season_metadata.get("cast") or episode.get("cast") or [],
        "related": {},
        "source_url": season_metadata.get("source_url"),
    }
    context = {
        "media": media,
        "episode": episode,
        "season_media": season_metadata,
        "tv": tv_with_seasons_metadata,
        "media_type": MediaTypes.EPISODE.value,
        "user_medias": [],
        "current_instance": None,
        "watch_providers": None,
        "watch_provider_region": request.user.watch_provider_region,
        "public_ratings": {"show": False},
        "capabilities": get_capabilities(MediaTypes.EPISODE.value),
        "capability_type": MediaTypes.EPISODE.value,
        "selected_episode": None,
        "episode_action_row": shared_views.normalize_tv_episodes(
            [episode],
            source,
            media_id,
            show_title,
            season_number,
        )[0],
        "back_url": shared_views.tv_season_url(
            source,
            media_id,
            show_title,
            season_number,
        ),
        "back_label": _("← Back to %(title)s")
        % {"title": season_metadata.get("season_title") or f"Season {season_number}"},
        "back_title": season_metadata.get("season_title") or f"Season {season_number}",
        "parent_url": shared_views.tv_season_url(
            source,
            media_id,
            show_title,
            season_number,
        ),
        "prev_episode_url": (
            shared_views.tv_episode_url(
                source,
                media_id,
                show_title,
                season_number,
                previous_episode["episode_number"],
            )
            if previous_episode
            else ""
        ),
        "next_episode_url": (
            shared_views.tv_episode_url(
                source,
                media_id,
                show_title,
                season_number,
                next_episode["episode_number"],
            )
            if next_episode
            else ""
        ),
    }
    return render(request, shared_views.ITEM_DETAIL_TEMPLATE, context)


@require_GET
def episode_details_short(request, source, media_id, season_number, episode_number):
    """Episode detail URL without a title slug."""
    return episode_details(
        request,
        source,
        media_id,
        "episode",
        season_number,
        episode_number,
    )


@require_POST
def update_letterboxd_rating(request, source, media_type, media_id):
    """Save the shared Letterboxd score for a movie, show, or anime."""
    if media_type not in ratings.RATED_MEDIA_TYPES:
        return HttpResponseBadRequest(_("This media type has no public rating."))
    if request.user.is_demo:
        return HttpResponseForbidden(_("Demo accounts cannot edit public ratings."))

    try:
        value = ratings.parse_letterboxd(request.POST.get("letterboxd"))
    except ValueError:
        return HttpResponseBadRequest(_("Enter a Letterboxd score from 0 to 5."))

    try:
        item = ratings.save_letterboxd(source, media_type, media_id, value)
    except (requests.RequestException, services.ProviderAPIError):
        logger.exception("Could not store a Letterboxd score for %s", media_id)
        return HttpResponseBadRequest(_("Could not save the Letterboxd score."))

    ratings.schedule_refresh(item)
    response = HttpResponse(status=204)
    response["HX-Refresh"] = "true"
    return response


@require_POST
def update_media_score(request, media_type, instance_id):
    """Update the user's score for a media item."""
    media = helpers.get_owned_media_or_404(request, media_type, instance_id)

    score = float(request.POST.get("score"))
    media.score = score
    media.save()
    logger.info(
        "%s score updated to %s",
        media,
        score,
    )

    return JsonResponse(
        {
            "success": True,
            "score": score,
        },
    )


@require_POST
def update_media_status(request, media_type, instance_id):
    """Update the user's status for a tracked media item."""
    media = helpers.get_owned_media_or_404(request, media_type, instance_id)
    status = request.POST.get("status")
    if status not in Status.values:
        return HttpResponseBadRequest(_("Select a valid status."))

    if media.status != status:
        media.status = status
        now = timezone.now().replace(second=0, microsecond=0)
        # TV and Season expose start/end as read-only properties, not fields.
        date_fields = {field.name for field in media._meta.concrete_fields}
        if (
            status == Status.IN_PROGRESS.value
            and "start_date" in date_fields
            and media.start_date is None
        ):
            media.start_date = now
        elif (
            status == Status.COMPLETED.value
            and "end_date" in date_fields
            and media.end_date is None
        ):
            media.end_date = now
        media.save()
        logger.info("%s status updated to %s", media, status)

    next_url = request.POST.get("next")
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = "/"
    return redirect(next_url)


@require_POST
def sync_metadata(request, source, media_type, media_id, season_number=None):
    """Refresh the metadata for a media item."""
    local_msg = _local_sync_message(source)
    if local_msg:
        msg = local_msg
        messages.error(request, msg)
        if request.headers.get("HX-Request"):
            return _redirect_after_sync(request)
        return HttpResponse(msg, status=400)

    cache_key = f"{source}_{media_type}_{media_id}"
    if media_type == MediaTypes.SEASON.value:
        cache_key += f"_{season_number}"

    ttl = cache.ttl(cache_key)
    logger.debug("%s - Cache TTL for: %s", cache_key, ttl)

    if ttl is not None and ttl > (settings.CACHE_TIMEOUT - 3):
        msg = _("The data was recently synced, please wait a few seconds.")
        messages.error(request, msg)
        logger.error(msg)
    else:
        deleted = cache.delete(cache_key)
        logger.debug("%s - Old cache deleted: %s", cache_key, deleted)

        metadata = services.get_media_metadata(
            media_type,
            media_id,
            source,
            [season_number],
        )
        item, _created = Item.objects.update_or_create(
            media_id=media_id,
            source=source,
            media_type=media_type,
            season_number=season_number,
            defaults={
                "title": metadata["title"],
                "image": metadata["image"],
            },
        )
        remember_release_date(item, metadata)
        title = metadata["title"]
        if season_number:
            title += f" - Season {season_number}"

        if media_type == MediaTypes.SEASON.value:
            metadata["episodes"] = tmdb.process_episodes(
                metadata,
                [],
            )

            # Create a dictionary of existing episodes keyed by episode number
            existing_episodes = {
                ep.episode_number: ep
                for ep in Item.objects.filter(
                    source=source,
                    media_type=MediaTypes.EPISODE.value,
                    media_id=media_id,
                    season_number=season_number,
                )
            }

            episodes_to_update = []
            episode_count = 0

            for episode_data in metadata["episodes"]:
                episode_number = episode_data["episode_number"]
                if episode_number in existing_episodes:
                    episode_item = existing_episodes[episode_number]
                    episode_item.title = metadata["title"]
                    episode_item.image = episode_data["image"]
                    episodes_to_update.append(episode_item)
                    episode_count += 1

            logger.info(
                "Found %s existing episodes to update for %s",
                episode_count,
                title,
            )

            if episodes_to_update:
                updated_count = Item.objects.bulk_update(
                    episodes_to_update,
                    ["title", "image"],
                    batch_size=100,
                )
                logger.info(
                    "Successfully updated %s episodes for %s",
                    updated_count,
                    title,
                )

        item.fetch_releases(delay=False)

        msg = _("%(title)s was synced to %(source)s successfully.") % (
            {"title": title, "source": Sources(source).label}
        )
        messages.success(request, msg)

    return _redirect_after_sync(request)


@require_GET
def track_modal(
    request,
    source,
    media_type,
    media_id,
    season_number=None,
):
    """Return the tracking form for a media item."""
    instance_id = request.GET.get("instance_id")
    if instance_id:
        media = BasicMedia.objects.get_media(
            request.user,
            media_type,
            instance_id,
        )
    elif request.GET.get("is_create"):
        media = None
    else:
        # no specific instance, try to find the first one
        user_medias = BasicMedia.objects.filter_media(
            request.user,
            media_id,
            media_type,
            source,
            season_number=season_number,
        )
        media = user_medias.first()
        if media:
            instance_id = media.id

    initial_data = {
        "media_id": media_id,
        "source": source,
        "media_type": media_type,
        "season_number": season_number,
        "instance_id": instance_id,
    }

    if media:
        title = media.item
        if media_type == MediaTypes.GAME.value:
            initial_data["progress"] = helpers.minutes_to_hhmm(media.progress)
    else:
        title = services.get_media_metadata(
            media_type,
            media_id,
            source,
            [season_number],
        )["title"]
        if media_type == MediaTypes.SEASON.value:
            title += f" S{season_number}"

    form = get_form_class(media_type)(instance=media, initial=initial_data)

    return render(
        request,
        "app/components/fill_track.html",
        {
            "title": title,
            "form": form,
            "media": media,
            "return_url": request.GET["return_url"],
        },
    )


@require_POST
def media_save(request):
    """Save or update media data to the database."""
    media_id = request.POST["media_id"]
    source = request.POST["source"]
    media_type = request.POST["media_type"]
    season_number = request.POST.get("season_number")
    instance_id = request.POST.get("instance_id")

    if instance_id:
        instance = helpers.get_owned_media_or_404(request, media_type, instance_id)
    else:
        metadata = services.get_media_metadata(
            media_type,
            media_id,
            source,
            [season_number],
        )
        item, _created = Item.objects.get_or_create(
            media_id=media_id,
            source=source,
            media_type=media_type,
            season_number=season_number,
            defaults={
                "title": metadata["title"],
                "image": metadata["image"],
            },
        )
        remember_release_date(item, metadata)
        model = apps.get_model(app_label="app", model_name=media_type)
        instance = model(item=item, user=request.user)

    # Validate the form and save the instance if it's valid
    form_class = get_form_class(media_type)
    form = form_class(request.POST, instance=instance)
    if form.is_valid():
        form.save()
        logger.info("%s saved successfully.", form.instance)
    else:
        logger.error(form.errors.as_json())
        helpers.form_error_messages(form, request)

    return helpers.redirect_back(request)


@require_POST
def media_delete(request):
    """Delete media data from the database."""
    instance_id = request.POST["instance_id"]
    media_type = request.POST["media_type"]
    media = helpers.get_owned_media_or_404(request, media_type, instance_id)
    media.delete()
    logger.info("%s deleted successfully.", media)

    return helpers.redirect_back(request)


@require_POST
def mark_user_messages_shown(request):
    """Mark all unseen persistent messages for the user as shown."""
    message_ids = [
        int(message_id)
        for message_id in request.POST.getlist("message_ids")
        if message_id.isdigit()
    ]
    if not message_ids:
        return HttpResponse(status=204)

    UserMessage.objects.filter(
        id__in=message_ids,
        user=request.user,
        shown_at__isnull=True,
    ).update(shown_at=timezone.now())
    return HttpResponse(status=204)


@require_POST
def episode_save(request):
    """Handle the creation, deletion, and updating of episodes for a season."""
    media_id = request.POST["media_id"]
    season_number = int(request.POST["season_number"])
    episode_number = int(request.POST["episode_number"])
    source = request.POST["source"]

    form = EpisodeForm(request.POST)
    if not form.is_valid():
        logger.error("Form validation failed: %s", form.errors)
        return HttpResponseBadRequest(_("Invalid form data"))

    try:
        related_season = Season.objects.get(
            item__media_id=media_id,
            item__source=source,
            item__season_number=season_number,
            item__episode_number=None,
            user=request.user,
        )
    except Season.DoesNotExist:
        tv_with_seasons_metadata = services.get_media_metadata(
            "tv_with_seasons",
            media_id,
            source,
            [season_number],
        )
        season_metadata = tv_with_seasons_metadata[f"season/{season_number}"]

        item, _created = Item.objects.get_or_create(
            media_id=media_id,
            source=Sources.TMDB.value,
            media_type=MediaTypes.SEASON.value,
            season_number=season_number,
            defaults={
                "title": tv_with_seasons_metadata["title"],
                "image": season_metadata["image"],
            },
        )
        remember_release_date(item, season_metadata)
        related_season = Season.objects.create(
            item=item,
            user=request.user,
            score=None,
            status=Status.IN_PROGRESS.value,
            notes="",
        )

        logger.info("%s did not exist, it was created successfully.", related_season)

    related_season.watch(
        episode_number,
        form.cleaned_data["end_date"],
        form.cleaned_data["notes"],
    )

    return helpers.redirect_back(request)


@require_http_methods(["GET", "POST"])
def create_entry(request):
    """Return the form for manually adding media items."""
    if request.method == "GET":
        media_types = request.user.get_selectable_media_types()
        return render(request, "app/create_entry.html", {"media_types": media_types})

    # Process the form submission
    form = ManualItemForm(request.POST, user=request.user)
    if not form.is_valid():
        # Handle form validation errors
        logger.error(form.errors.as_json())
        helpers.form_error_messages(form, request)
        return redirect("create_entry")

    # Try to save the item
    try:
        item = form.save()
    except IntegrityError:
        # Handle duplicate item
        media_name = form.cleaned_data["title"]
        if form.cleaned_data.get("season_number"):
            media_name += " - " + _("Season %(season_number)s") % {
                "season_number": form.cleaned_data["season_number"]
            }
        if form.cleaned_data.get("episode_number"):
            media_name += " - " + _("Episode %(episode_number)s") % {
                "episode_number": form.cleaned_data["episode_number"]
            }

        logger.exception("%s already exists in the database.", media_name)
        messages.error(
            request,
            _("%(media_name)s already exists in the database.")
            % {"media_name": media_name},
        )
        return redirect("create_entry")

    # Prepare and validate the media form
    updated_request = request.POST.copy()
    updated_request.update({"source": item.source, "media_id": item.media_id})
    media_form = get_form_class(item.media_type)(updated_request)

    if not media_form.is_valid():
        # Handle media form validation errors
        logger.error(media_form.errors.as_json())
        helpers.form_error_messages(media_form, request)

        # Delete the item since the media creation failed
        item.delete()
        logger.info("%s was deleted due to media form validation failure", item)
        return redirect("create_entry")

    # Save the media instance
    media_form.instance.user = request.user
    media_form.instance.item = item

    # Handle relationships based on media type
    if item.media_type == MediaTypes.SEASON.value:
        media_form.instance.related_tv = form.cleaned_data["parent_tv"]
    elif item.media_type == MediaTypes.EPISODE.value:
        media_form.instance.related_season = form.cleaned_data["parent_season"]

    media_form.save()

    if item.media_type == MediaTypes.PODCAST.value:
        metadata_for(item)

    # Success message
    msg = _("%(item)s added successfully.") % {"item": item}
    messages.success(request, msg)
    logger.info(msg)

    return redirect("create_entry")


@require_GET
def search_parent_tv(request):
    """Return the search results for parent TV shows."""
    query = request.GET.get("q", "").strip()

    if len(query) == 1:
        return render(request, "app/components/search_parent_tv.html")

    logger.debug(
        "%s - Searching for TV shows with query: %s",
        request.user.username,
        query,
    )

    # An empty query lists every custom show, so the field can be browsed.
    parent_tvs = TV.objects.filter(
        user=request.user,
        item__source=Sources.MANUAL.value,
        item__media_type=MediaTypes.TV.value,
        item__title__icontains=query,
    ).order_by("item__title")[:PARENT_SEARCH_LIMIT]

    return render(
        request,
        "app/components/search_parent_tv.html",
        {"results": parent_tvs, "query": query},
    )


@require_GET
def search_parent_season(request):
    """Return the search results for parent seasons."""
    query = request.GET.get("q", "").strip()

    if len(query) == 1 and not query.isdecimal():
        return render(request, "app/components/search_parent_tv.html")

    logger.debug(
        "%s - Searching for seasons with query: %s",
        request.user.username,
        query,
    )

    # An empty query lists every custom season. A number picks that season
    # number first, since a title like "(1964)" would match almost any digit.
    seasons = Season.objects.filter(
        user=request.user,
        item__source=Sources.MANUAL.value,
        item__media_type=MediaTypes.SEASON.value,
    ).order_by("item__title", "item__season_number")
    parent_seasons = None
    if query.isdecimal():
        parent_seasons = seasons.filter(item__season_number=int(query))
    if not parent_seasons:
        parent_seasons = seasons.filter(item__title__icontains=query)
    parent_seasons = parent_seasons[:PARENT_SEARCH_LIMIT]

    return render(
        request,
        "app/components/search_parent_season.html",
        {"results": parent_seasons, "query": query},
    )


@require_GET
def history_modal(
    request,
    source,
    media_type,
    media_id,
    season_number=None,
    episode_number=None,
):
    """Return the history page for a media item."""
    user_medias = BasicMedia.objects.filter_media(
        request.user,
        media_id,
        media_type,
        source,
        season_number=season_number,
        episode_number=episode_number,
    )

    total_medias = user_medias.count()
    timeline_entries = []
    for index, media in enumerate(user_medias, start=1):
        if history := media.history.all():
            media_entry_number = total_medias - index + 1
            timeline_entries.extend(
                history_processor.process_history_entries(
                    history,
                    media_type,
                    media_entry_number,
                    request.user,
                ),
            )
    return render(
        request,
        "app/components/fill_history.html",
        {
            "media_type": media_type,
            "timeline": timeline_entries,
            "total_medias": total_medias,
            "return_url": request.GET["return_url"],
        },
    )


@require_http_methods(["DELETE"])
def delete_history_record(request, media_type, history_id):
    """Delete a specific history record."""
    try:
        historical_model = apps.get_model(
            app_label="app",
            model_name=f"historical{media_type.lower()}",
        )

        historical_model.objects.get(
            history_id=history_id,
            history_user=request.user,
        ).delete()

        logger.info(
            "Deleted history record %s",
            str(history_id),
        )

        # Return empty 200 response - the element will be removed by HTMX
        return HttpResponse()

    except historical_model.DoesNotExist:
        logger.exception(
            "History record %s not found for user %s",
            str(history_id),
            str(request.user),
        )
        return HttpResponse(_("Record not found"), status=404)


@require_GET
def statistics(request):
    """Return the statistics page."""
    start_date, end_date = stats.parse_activity_date_range(request)

    # Get all user media data in a single operation
    user_media, media_count = stats.get_user_media(
        request.user,
        start_date,
        end_date,
    )

    # Calculate all statistics from the retrieved data
    media_type_distribution = stats.get_media_type_distribution(
        media_count,
    )
    score_distribution, top_rated = stats.get_score_distribution(user_media)
    status_distribution = stats.get_status_distribution(user_media)
    status_pie_chart_data = stats.get_status_pie_chart_data(
        status_distribution,
    )
    consumption_stats = stats.get_consumption_stats(user_media, media_count)

    total = media_count["total"]
    in_progress_count = stats.get_status_total(
        status_distribution,
        Status.IN_PROGRESS.value,
    )
    rated_percent = (
        round(score_distribution["total_scored"] / total * 100) if total else None
    )

    context = {
        "start_date": start_date,
        "end_date": end_date,
        "media_count": media_count,
        "media_type_distribution": media_type_distribution,
        "score_distribution": score_distribution,
        "top_rated": top_rated,
        "status_distribution": status_distribution,
        "status_pie_chart_data": status_pie_chart_data,
        "consumption_stats": consumption_stats,
        "in_progress_count": in_progress_count,
        "rated_percent": rated_percent,
        "date_format_values": DateFormatChoices.values,
    }

    return render(request, "app/statistics.html", context)


@require_GET
def journal(request):
    """Return the journal page: a global feed of the user's tracking activity."""
    start_date, end_date = stats.parse_activity_date_range(request)

    items_per_page = 20
    # Keyset pagination: the cursor points just past the previous page's last
    # row, so each request reads at most one page per media type regardless of
    # scroll depth (never re-scanning everything above the current page).
    cursor = history_processor.parse_journal_cursor(request)
    page_rows, has_next = history_processor.get_journal_page(
        request.user,
        start_date,
        end_date,
        limit=items_per_page,
        cursor=cursor,
    )
    entries = history_processor.build_journal_entries(page_rows, request.user)
    journal_days = history_processor.build_journal_days(entries, request.user)

    # Preserve the active date range when the feed paginates via HTMX.
    date_params = {
        key: request.GET[key]
        for key in ("start-date", "end-date")
        if key in request.GET
    }

    # Cursor for the next page: the last row rendered on this one.
    next_params = dict(date_params)
    if page_rows:
        last_date, last_type, last_id = page_rows[-1]
        next_params["cursor_date"] = last_date.isoformat()
        next_params["cursor_type"] = last_type
        next_params["cursor_id"] = last_id

    prev_day = request.GET.get("last_day", "")

    context = {
        "entries": entries,
        "journal_days": journal_days,
        # The previous page's last day, so a day split across pages isn't
        # relabelled; the last day on this page, forwarded to the next page.
        # Falls back to prev_day when this page rendered no days, so a day that
        # spans an all-filtered page isn't shown twice.
        "prev_day": prev_day,
        "last_day": journal_days[-1]["day_iso"] if journal_days else prev_day,
        "has_next": has_next,
        "next_query": urlencode(next_params),
        "filter_query": urlencode(date_params),
        "start_date": start_date,
        "end_date": end_date,
    }

    # The activity dashboard only appears on the full page, so skip its queries
    # on the HTMX partial requests that load additional feed pages. Soft
    # navigations (body swaps) still need the full page.
    if request.headers.get("HX-Request") and not request.headers.get(
        "X-Soft-Navigation"
    ):
        return render(request, "app/components/journal_items.html", context)

    context.update(
        {
            "activity_data": stats.get_activity_data(
                request.user,
                start_date,
                end_date,
            ),
            "activity_total": history_processor.get_journal_count(
                request.user,
                start_date,
                end_date,
            ),
            "date_format_values": DateFormatChoices.values,
        },
    )
    return render(request, "app/journal.html", context)


@require_GET
def service_worker():
    """Serve the service worker file."""
    sw_path = Path(settings.STATICFILES_DIRS[0]) / "js" / "serviceworker.js"
    with sw_path.open() as f:
        response = HttpResponse(f.read(), content_type="application/javascript")
        response["Service-Worker-Allowed"] = "/"
        return response


def _redirect_after_sync(request):
    """Send the user back to a local next URL after a metadata sync."""
    raw_next = request.POST.get("next") or request.GET.get("next") or ""
    next_url = unquote(raw_next)
    if next_url:
        query = request.GET.copy()
        query["next"] = next_url
        request.GET = query
    return helpers.redirect_back(request)


def _local_sync_message(source):
    """Return the sync error for local-only sources, or None."""
    messages_by_source = {
        Sources.GOODREADS.value: _("Goodreads items cannot be synced."),
        Sources.PODCAST.value: _("Podcast items cannot be synced."),
        Sources.MANUAL.value: _("Manual items cannot be synced."),
    }
    return messages_by_source.get(source)


def _podcast_item(media_id, source):
    """Return the podcast Item for a details URL."""
    return get_object_or_404(
        Item,
        media_id=media_id,
        source=source,
        media_type=MediaTypes.PODCAST.value,
    )


@require_POST
def podcast_rss_refresh(request, source, media_id):
    """Refresh one podcast's RSS feed from the detail page."""
    item = _podcast_item(media_id, source)
    metadata = PodcastMetadata.objects.filter(item=item).first()
    if metadata is None or not metadata.rss_url:
        messages.error(request, _("This podcast has no RSS URL."))
        return redirect(request.POST.get("next") or "/")
    try:
        counts = refresh_podcast_rss(item)
    except (OSError, ParseError, requests.RequestException, ValueError):
        logger.exception("Podcast RSS refresh failed for %s", item)
        messages.error(request, _("Could not refresh the RSS feed."))
        return redirect(request.POST.get("next") or "/")
    messages.success(
        request,
        _("RSS refreshed: %(created)s new, %(updated)s updated.")
        % {"created": counts["created"], "updated": counts["updated"]},
    )
    return redirect(request.POST.get("next") or "/")


@require_POST
def podcast_episode_save(request, episode_id):
    """Update one episode's listening state and parent podcast progress."""
    episode = get_object_or_404(
        PodcastEpisode.objects.select_related("item"),
        pk=episode_id,
        item__media_type=MediaTypes.PODCAST.value,
    )
    tracking, _created = PodcastEpisodeStatus.objects.get_or_create(
        user=request.user,
        episode=episode,
    )
    if request.POST.get("action") == "complete":
        tracking.status = Status.COMPLETED.value
        tracking.progress_percent = COMPLETE_PERCENT
        tracking.save()
    else:
        error = _apply_episode_form(request, tracking)
        if error is not None:
            return error
    podcast = sync_podcast_progress(request.user, episode.item)
    maybe_mark_in_progress(podcast)
    next_url = request.POST.get("next") or request.headers.get("referer") or "/"
    return redirect(next_url)


def _apply_episode_form(request, tracking):
    """Copy posted tracking fields onto the episode status row."""
    status = request.POST.get("status", tracking.status)
    if status not in {"", *Status.values}:
        return HttpResponseBadRequest(_("Invalid status"))
    tracking.status = status
    try:
        tracking.progress_percent = max(
            0,
            min(int(request.POST.get("progress_percent") or 0), 100),
        )
    except (TypeError, ValueError):
        return HttpResponseBadRequest(_("Invalid progress"))
    if tracking.status == Status.COMPLETED.value:
        tracking.progress_percent = COMPLETE_PERCENT
    tracking.start_date = request.POST.get("start_date") or None
    tracking.end_date = request.POST.get("end_date") or None
    score = request.POST.get("score")
    tracking.score = int(score) if score not in (None, "") else None
    tracking.notes = request.POST.get("notes", tracking.notes)
    tracking.is_favorite = request.POST.get("is_favorite") == "on"
    tracking.is_downloaded = request.POST.get("is_downloaded") == "on"
    tracking.save()
    return None

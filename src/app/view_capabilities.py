"""Central view-level and feature flags for every media type."""

from app.models import MediaTypes

# Virtual types used by podcast season and episode pages. They are not
# MediaTypes values, but the shared views still look them up here.
PODCAST_SEASON = "podcast_season"
PODCAST_EPISODE = "podcast_episode"

_ITEM_DEFAULTS = {
    "opens_as": "item",
    "has_seasons": False,
    "has_episodes": False,
    "default_child_order": "asc",
    "has_episode_status_filter": False,
    "has_episode_stats": False,
    "episode_stats_kind": "",
    "has_rss_refresh": False,
    "has_castbox_links": False,
    "has_metadata_sync": True,
    "has_public_ratings": False,
    "has_personal_score": True,
    "has_letterboxd": False,
    "has_cast": False,
    "has_related": True,
    "has_repeats": True,
    "has_add_entry": True,
    "has_watch_providers": False,
    "has_obfuscate_unseen": False,
    "has_inline_tracking_form": False,
    "has_favorite_downloaded_flags": False,
    "has_year_filter": False,
    "has_progress": True,
    "has_last_watched": False,
    "has_episode_track_modal": False,
    "has_episode_complete": False,
    "has_episode_lists": False,
    "has_episode_history": False,
    "has_episode_settings": False,
    "has_season_picker": False,
    "poster_mode": "cover",
    "episode_tile_mode": "",
    "default_season_view": "tile",
    "default_episode_view": "list",
}


def _caps(**overrides):
    """Return a capability dict with item defaults filled in."""
    merged = dict(_ITEM_DEFAULTS)
    merged.update(overrides)
    return merged


VIEW_CAPABILITIES = {
    MediaTypes.MOVIE.value: _caps(
        has_public_ratings=True,
        has_letterboxd=True,
        has_cast=True,
        has_watch_providers=True,
        has_year_filter=True,
        has_progress=False,
    ),
    MediaTypes.TV.value: _caps(
        opens_as="work",
        has_seasons=True,
        has_episodes=True,
        default_child_order="asc",
        has_public_ratings=True,
        has_letterboxd=True,
        has_cast=True,
        has_watch_providers=True,
        has_obfuscate_unseen=True,
        has_year_filter=True,
        has_last_watched=True,
        has_episode_stats=True,
        episode_stats_kind="tv",
        has_add_entry=False,
        episode_tile_mode="dominant_color_centered",
        default_season_view="tile",
        default_episode_view="list",
    ),
    MediaTypes.SEASON.value: _caps(
        opens_as="season",
        has_episodes=True,
        default_child_order="asc",
        has_cast=True,
        has_watch_providers=True,
        has_obfuscate_unseen=True,
        has_year_filter=True,
        has_episode_status_filter=True,
        has_episode_stats=True,
        episode_stats_kind="tv",
        has_episode_track_modal=True,
        has_episode_lists=True,
        has_episode_history=True,
        has_season_picker=True,
        has_add_entry=False,
        episode_tile_mode="dominant_color_centered",
        default_episode_view="list",
    ),
    MediaTypes.EPISODE.value: _caps(
        has_personal_score=False,
        has_cast=True,
        has_related=False,
        has_repeats=True,
        has_add_entry=False,
        has_metadata_sync=False,
        has_obfuscate_unseen=True,
        has_episode_track_modal=True,
        has_episode_lists=True,
        has_episode_history=True,
        poster_mode="contain",
        episode_tile_mode="dominant_color_centered",
    ),
    MediaTypes.ANIME.value: _caps(
        has_public_ratings=True,
        has_letterboxd=True,
        has_cast=True,
        has_episode_stats=True,
        episode_stats_kind="tv",
    ),
    MediaTypes.MANGA.value: _caps(),
    MediaTypes.GAME.value: _caps(),
    MediaTypes.BOOK.value: _caps(),
    MediaTypes.COMIC.value: _caps(),
    MediaTypes.BOARDGAME.value: _caps(),
    MediaTypes.PODCAST.value: _caps(
        opens_as="work",
        has_seasons=True,
        has_episodes=True,
        default_child_order="desc",
        has_episode_status_filter=True,
        has_episode_stats=True,
        episode_stats_kind="podcast",
        has_rss_refresh=True,
        has_castbox_links=True,
        has_metadata_sync=False,
        has_related=False,
        has_inline_tracking_form=False,
        has_favorite_downloaded_flags=True,
        has_episode_complete=True,
        has_episode_settings=True,
        poster_mode="contain",
        episode_tile_mode="portrait_poster",
        default_season_view="list",
        default_episode_view="list",
    ),
    PODCAST_SEASON: _caps(
        opens_as="season",
        has_episodes=True,
        default_child_order="desc",
        has_episode_status_filter=True,
        has_episode_stats=True,
        episode_stats_kind="podcast",
        has_metadata_sync=False,
        has_related=False,
        has_favorite_downloaded_flags=True,
        has_episode_complete=True,
        has_episode_settings=True,
        has_season_picker=True,
        poster_mode="contain",
        episode_tile_mode="portrait_poster",
        default_episode_view="list",
    ),
    PODCAST_EPISODE: _caps(
        has_metadata_sync=False,
        has_related=False,
        has_repeats=False,
        has_inline_tracking_form=True,
        has_favorite_downloaded_flags=True,
        has_add_entry=False,
        poster_mode="contain",
        episode_tile_mode="portrait_poster",
    ),
}


def get_capabilities(media_type):
    """Return the capability dict for a media type or virtual podcast type."""
    try:
        return VIEW_CAPABILITIES[media_type]
    except KeyError:
        msg = f"Unknown media type '{media_type}' in view capabilities."
        raise KeyError(msg) from None


def opens_as(media_type):
    """Return ``work``, ``season``, or ``item`` for the given type."""
    return get_capabilities(media_type)["opens_as"]


def capability_media_type(media_type, *, podcast_season=False, podcast_episode=False):
    """Map a request onto the capability key used by the shared views."""
    if podcast_episode:
        return PODCAST_EPISODE
    if podcast_season:
        return PODCAST_SEASON
    return media_type

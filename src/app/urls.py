from django.urls import path, register_converter
from django.views.generic import RedirectView

from app import converters, views

register_converter(converters.MediaTypeChecker, "media_type")
register_converter(converters.SourceChecker, "source")


urlpatterns = [
    path("", views.root, name="root"),
    path("home", views.home, name="home"),
    path("dashboard", views.dashboard_view, name="dashboard"),
    path("dashboard/refresh", views.dashboard_refresh, name="dashboard_refresh"),
    path(
        "dashboard/refresh/<str:task_id>",
        views.dashboard_refresh_status,
        name="dashboard_refresh_status",
    ),
    path(
        "dashboard/movies-tv",
        RedirectView.as_view(pattern_name="dashboard", permanent=False),
    ),
    path("dashboard/movies", views.dashboard_movies, name="dashboard_movies"),
    path("dashboard/series", views.dashboard_series, name="dashboard_series"),
    path("dashboard/games", views.dashboard_games, name="dashboard_games"),
    path("dashboard/books", views.dashboard_books, name="dashboard_books"),
    path("dashboard/podcasts", views.dashboard_podcasts, name="dashboard_podcasts"),
    path("dashboard/<slug:row_key>", views.dashboard_row, name="dashboard_row"),
    path("<str:username>/<media_type:media_type>", views.media_list, name="medialist"),
    path("search", views.media_search, name="search"),
    path(
        "details/<source:source>/<media_type:media_type>/<str:media_id>/<str:title>",
        views.media_details,
        name="media_details",
    ),
    path(
        "details/<source:source>/tv/<str:media_id>/<str:title>/season/<int:season_number>",
        views.season_details,
        name="season_details",
    ),
    path(
        "details/<source:source>/tv/<str:media_id>/<str:title>/season/<int:season_number>/episode/<int:episode_number>",
        views.episode_details,
        name="episode_details",
    ),
    path(
        "details/<source:source>/tv/<str:media_id>/season/<int:season_number>/episode/<int:episode_number>",
        views.episode_details_short,
        name="episode_details_short",
    ),
    path(
        "update-score/<media_type:media_type>/<int:instance_id>",
        views.update_media_score,
        name="update_media_score",
    ),
    path(
        "update-status/<media_type:media_type>/<int:instance_id>",
        views.update_media_status,
        name="update_media_status",
    ),
    path(
        "letterboxd/<source:source>/<media_type:media_type>/<str:media_id>",
        views.update_letterboxd_rating,
        name="update_letterboxd_rating",
    ),
    path(
        "details/sync/<source:source>/<media_type:media_type>/<str:media_id>",
        views.sync_metadata,
        name="sync_metadata",
    ),
    path(
        "details/sync/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>",
        views.sync_metadata,
        name="sync_metadata",
    ),
    path(
        "track_modal/<source:source>/<media_type:media_type>/<str:media_id>",
        views.track_modal,
        name="track_modal",
    ),
    path(
        "track_modal/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>",
        views.track_modal,
        name="track_modal",
    ),
    path(
        "progress_edit/<media_type:media_type>/<int:instance_id>",
        views.progress_edit,
        name="progress_edit",
    ),
    path("media_save", views.media_save, name="media_save"),
    path("media_delete", views.media_delete, name="media_delete"),
    path(
        "user_messages/mark_shown",
        views.mark_user_messages_shown,
        name="mark_user_messages_shown",
    ),
    path("episode_save", views.episode_save, name="episode_save"),
    path(
        "history_modal/<source:source>/<media_type:media_type>/<str:media_id>",
        views.history_modal,
        name="history_modal",
    ),
    path(
        "history_modal/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>",
        views.history_modal,
        name="history_modal",
    ),
    path(
        "history_modal/<source:source>/<media_type:media_type>/<str:media_id>/<int:season_number>/<int:episode_number>",
        views.history_modal,
        name="history_modal",
    ),
    path(
        "media/history/<str:media_type>/<int:history_id>/delete/",
        views.delete_history_record,
        name="delete_history_record",
    ),
    path(
        "podcasts/<source:source>/<str:media_id>/rss",
        views.podcast_rss_refresh,
        name="podcast_rss_refresh",
    ),
    path(
        "podcasts/episodes/<int:episode_id>",
        views.podcast_episode_save,
        name="podcast_episode_save",
    ),
    path("create", views.create_entry, name="create_entry"),
    path("search/parent_tv", views.search_parent_tv, name="search_parent_tv"),
    path(
        "search/parent_season",
        views.search_parent_season,
        name="search_parent_season",
    ),
    path("statistics", views.statistics, name="statistics"),
    path("journal", views.journal, name="journal"),
    path("serviceworker.js", views.service_worker, name="service_worker"),
]

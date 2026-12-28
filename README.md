<!-- --8<-- [start:docs-index-intro] -->

# Yamtrack

![App Tests](https://github.com/FuzzyGrim/Yamtrack/actions/workflows/app-tests.yml/badge.svg)
![Docker Image](https://github.com/FuzzyGrim/Yamtrack/actions/workflows/docker-image.yml/badge.svg)
![CodeFactor](https://www.codefactor.io/repository/github/fuzzygrim/yamtrack/badge)
![Codecov](https://codecov.io/github/FuzzyGrim/Yamtrack/branch/dev/graph/badge.svg?token=PWUG660120)
![GitHub](https://img.shields.io/badge/license-AGPL--3.0-blue)

Yamtrack is a self hosted media tracker for movies, tv shows, anime, manga, video games, books, comics, board games, and, in this fork, podcasts.

This repository is the personal fork [mshokrnezhad/Yamtrack](https://github.com/mshokrnezhad/Yamtrack) on branch `personal/home-dashboard`. It is based on [FuzzyGrim/Yamtrack](https://github.com/FuzzyGrim/Yamtrack). The license is [GNU AGPL-3.0](LICENSE), the same as upstream.

<!-- --8<-- [end:docs-index-intro] -->

## Documentation

Upstream documentation is at [fuzzygrim.github.io/Yamtrack](https://fuzzygrim.github.io/Yamtrack/). This README describes the personal fork: its custom dashboards, shared views, podcasts, layout, and the local test and production workflow.

<!-- --8<-- [start:docs-index-body] -->

## This fork and upstream

| | Upstream | This fork |
| --- | --- | --- |
| Repository | [FuzzyGrim/Yamtrack](https://github.com/FuzzyGrim/Yamtrack) | [mshokrnezhad/Yamtrack](https://github.com/mshokrnezhad/Yamtrack) |
| Default published image | `ghcr.io/fuzzygrim/yamtrack` | Local image `yamtrack:personal-<short sha>` |
| Home after login | Upstream Home at `/` | `/` redirects a signed-in user to `/dashboard` |
| Extra media type | Movies, TV, anime, manga, games, books, comics, board games | The same types, plus podcasts stored locally from RSS and Castbox |

Git remotes in this checkout: `origin` is the personal GitHub repo, `upstream` is FuzzyGrim/Yamtrack. Custom work lives on `personal/home-dashboard`.

Upstream features that this fork still carries include tracking history, custom lists, calendar and iCalendar feeds, Apprise notifications, multi-user accounts, OIDC and social login, Jellyfin/Plex/Emby webhooks, and imports from Trakt, Simkl, MyAnimeList, AniList, Kitsu, and CSV. The public demo and issue tracker remain on the upstream project.

## Features

- Track movies, tv shows, anime, manga, games, books, comics, board games, and podcasts.
- Track each season of a tv show individually and episodes watched.
- Save score, status, progress, repeats (rewatches, rereads...), start and end dates, or write a note.
- Sort and browse by an aggregated public score (IMDb, Rotten Tomatoes, Metacritic, TMDB, and a manual Letterboxd score) with per-user weights. Set `OMDB_API_KEY` to fill in the OMDb sources.
- Keep a tracking history with each action with a media, such as when you added it, when you started it, when you started watching it again, etc.
- Create custom media entries, for niche media that cannot be found by the supported APIs.
- Create personal lists to organize your media for any purpose, add other members to collaborate on your lists.
- Keep up with your upcoming media with a calendar, which can be subscribed to in external applications using a iCalendar (.ics) URL.
- Receive notifications of upcoming releases via Apprise (supports Discord, Telegram, ntfy, Slack, email, and many more).
- Easy deployment with Docker via docker-compose with SQLite or PostgreSQL.
- Multi-users functionality allowing individual accounts with personalized tracking.
- Flexible authentication options including OIDC and 100+ social providers (Google, GitHub, Discord, etc.) via django-allauth.
- Integration with [Jellyfin](https://jellyfin.org/), [Plex](https://plex.tv/) and [Emby](https://emby.media/) to automatically track new media watched.
- Import from [Trakt](https://trakt.tv/), [Simkl](https://simkl.com/), [MyAnimeList](https://myanimelist.net/), [AniList](https://anilist.co/) and [Kitsu](https://kitsu.app/) with support for periodic automatic imports.
- Export all your tracked media to a CSV file and import it back.
- Personal dashboards for Movies, Series, Games, Books, and Podcasts, with See all pages.
- A Year filter for movies and series.
- Shared detail and list pages driven by per-type view capabilities.
- RTL layout for Persian titles and synopses, LTR for English, and a mobile-friendly toolbar.

## Directory and module map

Every path below exists in this repository.

### Repository root

| Path | Role |
| --- | --- |
| `README.md` | This document. `docs/index.md` includes the marked sections. |
| `LICENSE` | GNU Affero General Public License v3. |
| `Dockerfile` | Builds the runtime image. Copies `src/` into `/yamtrack`. |
| `entrypoint.sh` | Container start: migrations, collectstatic, supervisord. |
| `supervisord.conf` | Runs nginx, Gunicorn, and Celery inside the container. |
| `nginx.conf` | Serves the app on port 8000 inside the container. |
| `docker-compose.yml` | Upstream SQLite Compose example. |
| `docker-compose.postgres.yml` | Upstream PostgreSQL Compose example. |
| `pyproject.toml` | Python 3.12+, Django, Celery, Ruff, and test extras. |
| `uv.lock` | Locked dependency versions. |
| `.python-version` | `3.12`. |
| `Procfile` | Local `web`, `worker`, and Tailwind `css` processes. |
| `pytest.ini` | Points pytest at `config.test_settings`. |
| `.pre-commit-config.yaml` | Migration check, Ruff, djLint, django-upgrade. |
| `docs/` | Upstream Zensical docs (`docs/index.md`, `docs/setup.md`, `docs/development.md`, and the other pages listed in `zensical.toml`). |
| `.github/workflows/` | Upstream CI, including `.github/workflows/app-tests.yml` and `.github/workflows/docker-image.yml`. |
| `src/` | Django project. |

### Django project (`src/`)

| Path | Role |
| --- | --- |
| `src/manage.py` | Django entry point. |
| `src/config/` | Settings, URLs, WSGI, Celery, Gunicorn, test settings. |
| `src/config/settings.py` | App settings, including OMDb limits and the nightly Celery beat schedule. |
| `src/config/test_settings.py` | Test settings: FakeRedis, eager Celery, empty `OMDB_API_KEY`. |
| `src/config/urls.py` | Mounts `app`, `integrations`, `users`, `lists`, `events`, and `/health/`. |
| `src/app/` | Media tracking, dashboards, shared views, podcasts, ratings. |
| `src/users/` | Accounts, preferences, public-score weights, year-filter preference. |
| `src/lists/` | Custom lists. |
| `src/events/` | Calendar, releases, notifications. |
| `src/integrations/` | Imports, exports, Jellyfin/Plex/Emby webhooks. |
| `src/templates/` | HTML templates, including `src/templates/base.html`. |
| `src/static/` | CSS, JS, fonts, favicons. |
| `src/locale/` | Translation catalogs. UI languages are English and Italian. |
| `src/db/` | Default SQLite directory for a source checkout (`src/db/db.sqlite3`). |

Without `DB_HOST`, Django uses SQLite at `src/db/db.sqlite3`. The Docker image copies `src/` to `/yamtrack`, so the same relative path is `/yamtrack/db/db.sqlite3`.

### `src/app` modules

| Path | Role |
| --- | --- |
| `src/app/models.py` | `Item`, tracking models, `ItemRating`, and podcast models. |
| `src/app/views.py` | HTTP views. Detail and library pages render the shared templates. |
| `src/app/urls.py` | App routes, including dashboards, podcast RSS, and episode save. |
| `src/app/view_capabilities.py` | Per-type flags that turn shared page features on or off. |
| `src/app/shared_views.py` | Context adapters for the four shared views. |
| `src/app/score_strip.py` | Compact personal and public score pills on detail pages. |
| `src/app/episode_stats.py` | Episode counts and status filters for TV, anime, and podcasts. |
| `src/app/dashboard.py` | Dashboard row queries, See all paging, and series refresh. |
| `src/app/year_filter.py` | Release-year parse, save, and queryset filter. |
| `src/app/ratings.py` | Public-score fetch, weights, OMDb budget, game critic scores. |
| `src/app/release_dates.py` | Stores `Item.release_date` used by the Year filter. |
| `src/app/podcasts.py` | Podcast matching, progress, Castbox IDs, newest-first episode order. |
| `src/app/public.py` | Optional read-only summary at `/` for signed-out visitors. |
| `src/app/home.py` | Upstream Home sections at `/home`. |
| `src/app/statistics.py` | Statistics page data. |
| `src/app/history_processor.py` | Tracking-history sentences. |
| `src/app/tasks.py` | Celery tasks: public ratings, dashboard refresh, message cleanup. |
| `src/app/helpers.py` | Shared request and metadata helpers. |
| `src/app/forms.py` | Tracking and manual-entry forms. |
| `src/app/admin.py` | Django admin, including podcast models. |
| `src/app/apps.py` | App config; loads signals. |
| `src/app/signals.py` | Celery task-result bookkeeping. |
| `src/app/middleware.py` | Optional auto-login middleware. |
| `src/app/mixins.py` | Calendar-trigger mixin. |
| `src/app/config.py` | Status colors and media-type display config. |
| `src/app/context_processors.py` | Template globals. |
| `src/app/converters.py` | URL converters for media type and source. |
| `src/app/templatetags/app_tags.py` | Template tags, including `text_dir`, `is_rtl`, score strip, episode stats. |
| `src/app/providers/` | Catalog adapters: TMDB, MAL, AniList, IGDB, Open Library, Hardcover, Comic Vine, BGG, Goodreads, OMDb, TVDB, manual, podcast. |
| `src/app/providers/podcast.py` | Reads stored podcast metadata. Search is local. No catalog HTTP. |
| `src/app/providers/omdb.py` | OMDb ratings. HTTP 401 for a limit or bad key stops further OMDb calls. |
| `src/app/services/podcast_rss.py` | Fetch, parse, and merge RSS. Never deletes saved episodes. |
| `src/app/services/dominant_color.py` | Caches a poster-frame color from an image URL. |
| `src/app/management/commands/` | Management commands listed below. |

Management commands in `src/app/management/commands/`:

| Command file | What it does |
| --- | --- |
| `src/app/management/commands/backfill_public_ratings.py` | Fills public scores for movies, TV, and anime. Stops OMDb at `OMDB_DAILY_LIMIT`. |
| `src/app/management/commands/backfill_release_dates.py` | Fills TMDB movie, show, and season dates (`--dry-run`, `--media-type`, `--limit`, `--force`). |
| `src/app/management/commands/refresh_game_critic_scores.py` | Stores IGDB critic scores on games (`--all` refreshes every game). |
| `src/app/management/commands/refresh_podcast_rss.py` | Refreshes every podcast that has an RSS URL. Keeps episodes and statuses. |
| `src/app/management/commands/import_castbox_podcasts.py` | Imports a normalized Castbox JSON file (`--username`, `--file`, `--dry-run`, `--channels`). |
| `src/app/management/commands/apply_goodreads_supplement.py` | Applies Goodreads averages, pages, and covers from CSVs. |
| `src/app/management/commands/repair_goodreads_import.py` | Re-runs a Goodreads export for one user. |
| `src/app/management/commands/cleanup_orphan_book_items.py` | Deletes book items with no tracking row and no list membership. |

### Other Django apps

| Path | Role |
| --- | --- |
| `src/users/models.py` | User model, including `release_year_filter` and `rating_weight_*` fields. |
| `src/users/views.py` | Account, preferences, import/export pages. |
| `src/lists/views.py` | Custom list pages. Year filter keeps non-movie/TV items. |
| `src/lists/models.py` | `CustomList` and membership. Dashboard rows look up lists named `Downloaded`, `Favorites`, `Xbox`, and `Nintendo Switch`. |
| `src/events/` | Calendar views, release fetchers, Apprise notifications. |
| `src/integrations/imports/` | Trakt, Simkl, MAL, AniList, Kitsu, IMDb, Steam, HLTB, Goodreads, Yamtrack CSV, Castbox. |
| `src/integrations/imports/castbox.py` | Castbox JSON import. Re-running never deletes episodes or notes. |
| `src/integrations/webhooks/` | Jellyfin, Plex, Emby. |
| `src/integrations/exports.py` | CSV export. |

### Templates

Page templates:

| Path | Role |
| --- | --- |
| `src/templates/base.html` | Shell, sidebar, mobile menu, `src/static/css/theme.css`, `src/static/js/poster-contain.js`. |
| `src/templates/app/dashboard_home.html` | `/dashboard` chooser: Movies, Series, Games, Books, Podcasts. |
| `src/templates/app/dashboard.html` | One category dashboard with capped rows. |
| `src/templates/app/home.html` | Upstream Home at `/home`. |
| `src/templates/app/search.html` | Search. |
| `src/templates/app/create_entry.html` | Manual entries. |
| `src/templates/app/statistics.html` | Statistics. |
| `src/templates/app/journal.html` | Journal. |
| `src/templates/app/public_summary.html` | Signed-out public summary. |
| `src/templates/app/views/section_list.html` | Library lists and dashboard See all pages. |
| `src/templates/app/views/work_detail.html` | TV show and podcast work pages. |
| `src/templates/app/views/season_detail.html` | TV season and podcast season pages. |
| `src/templates/app/views/item_detail.html` | Movies, other item types, TV episodes, podcast episodes. |
| `src/templates/lists/list_detail.html` | Custom list detail, including the Year control. |
| `src/templates/app/icons/` | SVG icons used by the shell and cards. |

Shared components in `src/templates/app/components/`:

**Detail pages**

- `src/templates/app/components/detail_poster.html` — portrait poster frame on a dominant-color background
- `src/templates/app/components/detail_actions.html` — track, status, and related actions
- `src/templates/app/components/detail_sidebar.html` — history, details, provider links
- `src/templates/app/components/detail_sections.html` — cast, related titles, repeats, notes
- `src/templates/app/components/detail_disclosure_script.html` — mobile disclosure behavior
- `src/templates/app/components/personal_status.html` — current tracking status
- `src/templates/app/components/score_strip.html` — personal and public scores
- `src/templates/app/components/episode_stats_strip.html` — watched/unwatched or podcast progress pills
- `src/templates/app/components/cast_card.html` — one cast member

**Seasons and episodes**

- `src/templates/app/components/shared_seasons.html` — season list and tiles
- `src/templates/app/components/shared_episodes.html` — episode list and tiles
- `src/templates/app/components/season_progress.html` — completed/total on a season card
- `src/templates/app/components/episode_status.html` — episode status control
- `src/templates/app/components/episode_status_filter.html` — All / Watched / Unwatched, or podcast statuses
- `src/templates/app/components/episode_actions.html` — episode track and complete actions
- `src/templates/app/components/episode_nav.html` — previous/next episode
- `src/templates/app/components/episode_empty_state.html` — empty episode list
- `src/templates/app/components/fill_track_episode.html` — episode tracking modal body
- `src/templates/app/components/order_toggle.html` — Old / New
- `src/templates/app/components/view_toggle.html` — List / Tile

**Podcasts**

- `src/templates/app/components/podcast_rss_refresh.html` — Refresh RSS on the work page title
- `src/templates/app/components/podcast_tracking_form.html` — inline episode tracking form

**Cards, lists, home, dashboard**

- `src/templates/app/components/media_card.html` — grid card
- `src/templates/app/components/media_card_list.html` — list-row card
- `src/templates/app/components/media_card_actions.html` — card buttons and modals
- `src/templates/app/components/media_grid_items.html` — library grid page fragment
- `src/templates/app/components/media_table_items.html` — library table page fragment
- `src/templates/app/components/dashboard_grid_items.html` — See all grid fragment
- `src/templates/app/components/dashboard_list_items.html` — See all list fragment
- `src/templates/app/components/dashboard_refresh.html` — series dashboard Refresh poll
- `src/templates/app/components/home_section.html` — one Home status section
- `src/templates/app/components/home_grid.html` — Home card grid
- `src/templates/app/components/progress_bar.html` — card progress
- `src/templates/app/components/progress_changer.html` — Home progress control
- `src/templates/app/components/year_filter.html` — Year control
- `src/templates/app/components/journal_items.html` — journal rows
- `src/templates/app/components/journal_badge.html` — journal badge

**Modals, search, messages**

- `src/templates/app/components/fill_track.html` — tracking modal
- `src/templates/app/components/fill_history.html` — history modal
- `src/templates/app/components/search_parent_tv.html` — parent show search for manual seasons
- `src/templates/app/components/search_parent_season.html` — parent season search for manual episodes
- `src/templates/app/components/messages/messages_stack.html`
- `src/templates/app/components/messages/messages_oob.html`
- `src/templates/app/components/messages/toast.html`
- `src/templates/app/components/messages/persistent_messages_actions.html`

### Static files used by the custom UI

| Path | Role |
| --- | --- |
| `src/static/css/input.css` | Tailwind input. |
| `src/static/css/main.css` | Built Tailwind CSS. |
| `src/static/css/theme.css` | Fork theme, RTL rules, poster frames, 44px toolbar controls, mobile layout. |
| `src/static/js/poster-contain.js` | Fits contained posters and can sample a fallback color in the browser. |
| `src/static/fonts/` | Self-hosted Archivo Black, Space Mono, and Inter files. |

## Request flow

1. `src/config/urls.py` sends most pages to `src/app/urls.py`.
2. A signed-in visit to `/` goes to `/dashboard` (`src/templates/app/dashboard_home.html`). Signed-out visitors see the optional public summary when `PUBLIC_PROFILE_USER` is set, otherwise login.
3. `/home` is the upstream Home view.
4. `/dashboard/movies`, `/dashboard/series`, `/dashboard/games`, `/dashboard/books`, and `/dashboard/podcasts` render `src/templates/app/dashboard.html`.
5. `/dashboard/<row>` is the See all page for that row, rendered with `src/templates/app/views/section_list.html`. `/dashboard/movies-tv` redirects to `/dashboard`.
6. Library pages (`/<username>/<media_type>`) also use `src/templates/app/views/section_list.html`.
7. Detail pages choose `src/templates/app/views/work_detail.html`, `src/templates/app/views/season_detail.html`, or `src/templates/app/views/item_detail.html` from `src/app/view_capabilities.py` (`opens_as`) and, for podcasts, from query parameters (`season`, `episode`).

`/health/` checks cache, database, Celery, and Redis.

## Shared view architecture

`src/app/view_capabilities.py` is the switchboard. Each media type gets a capability dict: whether the page opens as a work, season, or item; whether it has seasons, episodes, public ratings, Letterboxd, year filter, RSS refresh, Castbox links, episode stats, and so on. Podcast seasons and episodes use the virtual types `podcast_season` and `podcast_episode`.

`src/app/shared_views.py` turns TV and podcast data into the same season cards and episode rows, then picks one of:

- `src/templates/app/views/section_list.html`
- `src/templates/app/views/work_detail.html`
- `src/templates/app/views/season_detail.html`
- `src/templates/app/views/item_detail.html`

Those templates include the shared components listed above. `src/app/score_strip.py` and `src/app/episode_stats.py` fill the compact strips under the title. `src/app/views.py` loads catalog metadata, attaches a dominant color, and renders the chosen template. Library pages and dashboard See all pages use `src/templates/app/views/section_list.html`.

TV seasons default to oldest-first tiles. TV episodes default to oldest-first lists. Podcast children default to newest-first lists. List/Tile and Old/New are query parameters (`view` / `order`, or `seasons_view` / `episodes_view` and the matching `*_order` keys on TV pages).

## Personal dashboards

`/` redirects a signed-in user to `/dashboard`, a chooser with Movies, Series, Games, Books, and Podcasts. The upstream Home view lives at `/home`. The sidebar Home link also points at `/dashboard`.

Each dashboard row shows 10 titles. **See all** opens the same titles in the same order, without that cap, as a responsive grid or list of the same cards. Long lists load further pages as you scroll (`PAGE_SIZE` is 32).

### Movies (`/dashboard/movies`)

| Row | Route | What it lists |
| --- | --- | --- |
| Top Downloaded movies | `/dashboard/top-downloaded-movies` | Movies in your Downloaded list, highest public score first |
| Top Planning movies | `/dashboard/top-planning-movies` | Movies you marked Planning, highest public score first |

### Series (`/dashboard/series`)

| Row | Route | What it lists |
| --- | --- | --- |
| Top Downloaded TV | `/dashboard/top-downloaded-tv` | TV shows in your Downloaded list, highest public score first |
| Top Planning TV | `/dashboard/top-planning-tv` | TV shows you marked Planning, highest public score first |
| Continue watching | `/dashboard/continue-watching` | In progress shows that still have an aired episode you have not watched (specials excluded), most recently watched first |
| New episodes | `/dashboard/new-episodes` | In progress shows that still have an aired episode you have not watched (specials excluded), most recently aired episode first |

Continue watching and New episodes cards show the next episode (for example `S1E2`) and how many aired episodes are left. Downloaded and Planning cards show the public score.

**Refresh** on the Series dashboard reloads your calendar, then marks a show completed when it has ended or been canceled and every aired episode is watched.

### Games (`/dashboard/games`)

Games lists Continue Playing and Best Owned for the custom lists named `Xbox` and `Nintendo Switch`. A game in both lists appears on both platforms. A missing list leaves those rows empty. Continue Playing is games marked In progress or Paused, most recently updated first. Best Owned lists owned games not started yet (untracked or Planning), highest IGDB critic score first.

Game cards show IGDB's aggregated critic rating as a whole number from 0 to 100. That rating is stored in the item's Metacritic fields. `manage.py refresh_game_critic_scores` backfills it (`--all` refreshes every game). The nightly public-ratings job refreshes stale games.

### Books (`/dashboard/books`)

Books lists Currently reading and one row per custom Goodreads shelf. Currently reading is books marked In progress, with pages read out of the imported page count. Each other row is a custom tag (not the exclusive shelves `read`, `currently-reading`, `to-read`, or `did-not-finish`) of books that are not Completed, highest Goodreads average first. Completed books are imported with their tags, and left off those tag rows.

### Podcasts (`/dashboard/podcasts`)

See [Podcasts](#podcasts) below.

## Public scores

The public score is a weighted average of IMDb, Rotten Tomatoes, Metacritic, TMDB, and a manual Letterboxd score. Weights are per user (`rating_weight_imdb` and the matching fields on `src/users/models.py`). A source with too few votes is left out of the average; its rating still shows on the detail page.

| Setting | Role |
| --- | --- |
| `OMDB_API_KEY` | Optional [OMDb](https://www.omdbapi.com/) key. Without it, IMDb, Rotten Tomatoes, and Metacritic stay empty. |
| `OMDB_DAILY_LIMIT` | Maximum OMDb requests per day. Default `900`. |
| `PUBLIC_SCORE_MIN_IMDB_VOTES` | IMDb scores with fewer votes are left out of the public score. Default `1000`. |
| `PUBLIC_SCORE_MIN_TMDB_VOTES` | TMDB scores with fewer votes are left out of the public score. Default `50`. |

`manage.py backfill_public_ratings` fills those scores for movies, TV, and anime already in the library. It runs in batches and stops calling OMDb once `OMDB_DAILY_LIMIT` is reached.

An OMDb HTTP 401 for a reached request limit or an invalid API key stops further OMDb calls for that run. Five consecutive OMDb failures pause OMDb for the rest of the run. Cached scores are still used. Nightly jobs run at local time: public ratings at 00:30, calendar reload at 03:00, and message cleanup at 04:15.

## Year filter

A **Year** control on your movie, series, and season library pages, the Movies and Series dashboards (and their See all pages), custom lists, and Home limits titles to a release year. `?year=2026` is one year, `?year=2020-2026` is an inclusive range, and `?year=2020-` or `?year=-1999` leaves one end open. `?year=all` clears it. The choice is saved on your account (`release_year_filter`) and reused when the parameter is absent. Titles with no release date, including manual shows, stay visible under All and drop out while a year is selected. Seasons use their own air date, then the parent show's. On custom lists, books and other non-movie/TV types stay visible. Games, Books, and Podcasts dashboards do not use this filter. On Home, the Year filter applies to the In progress lists.

`manage.py backfill_release_dates` fills those dates for TMDB movies, shows, and seasons already in the library (`--dry-run`, `--media-type movie|tv|season`, `--limit`, `--force`). It uses cached metadata when present.

## Podcasts

Podcasts are a local media type. Detail pages read `PodcastMetadata` and `PodcastEpisode` from the database. `src/app/providers/podcast.py` does not call an external catalog. Search looks through podcasts already stored. Metadata sync is disabled for podcast items.

### Models (`src/app/models.py`)

| Model | Role |
| --- | --- |
| `Podcast` | Per-user tracking row. Progress is the completed-episode count. Listening through the feed never auto-completes the show. |
| `PodcastMetadata` | Author, description, language, RSS URL, Castbox URL and channel IDs, last RSS refresh. |
| `PodcastEpisode` | Shared episode catalog: guid, title, dates, duration, enclosure, season and episode numbers. Default order is newest first. |
| `PodcastEpisodeStatus` | Per-user episode status, progress percent, dates, score, notes, favorite, downloaded. |

### RSS sync and refresh

`src/app/services/podcast_rss.py` downloads a feed, parses RSS 2.0 with the iTunes namespace, and merges episodes by guid, enclosure URL, or title plus release date. New episodes are created. Blank catalog fields are filled. User tracking rows are left alone. Saved episodes are never deleted.

Refresh paths:

- Title-row Refresh RSS on the podcast work page (`src/templates/app/components/podcast_rss_refresh.html`, route `/podcasts/<source>/<media_id>/rss`).
- `manage.py refresh_podcast_rss` for every podcast that has an RSS URL.

RSS is not on the nightly Celery beat schedule.

### Castbox import

`src/integrations/imports/castbox.py` and `manage.py import_castbox_podcasts` import a normalized JSON file. Re-running never deletes episodes or user notes. Channel IDs and Castbox URLs are stored on `PodcastMetadata` and shown on the detail sidebar with the RSS URL.

### Episode order and pages

Podcast episodes default to newest-to-oldest (`default_child_order` is `desc`). Dated episodes sort by release date, then episode number. Undated episodes follow. The Old / New toggle can reverse that. A podcast with season numbers opens on season cards; `?season=` opens one season; `?episode=` opens one episode with the inline tracking form.

### Podcasts dashboard

Three mutually exclusive rows, each sorted by latest released episode (undated podcasts last, then title):

| Row | Route | What it lists |
| --- | --- | --- |
| Favorites | `/dashboard/favorite-podcasts` | Podcasts on your Favorites list, any status |
| Subscribed & Listened | `/dashboard/subscribed-listened` | Podcasts not on Favorites that are In progress, or that have a completed or in-progress episode, excluding Completed, Paused, and Dropped |
| Subscribed · Unlistened | `/dashboard/subscribed-unlistened` | Planning podcasts not on Favorites that have no completed or in-progress episode |

Completed, Paused, and Dropped podcasts stay off the dashboard unless they are on Favorites. Empty rows are hidden. Older See all keys (`listening-now`, `planning-podcasts`, `completed-podcasts`, `paused-podcasts`, `dropped-podcasts`) still open a status list.

## Layout, language direction, and posters

The UI language is English (`LANGUAGE_CODE = "en"`), with Italian as the other catalog. Title, synopsis, and card text direction follow the text itself: Persian and Arabic script render RTL, English and other Latin text render LTR. Helpers are `text_dir` and `is_rtl` in `src/app/templatetags/app_tags.py`. Matching CSS lives in `src/static/css/theme.css`.

Detail posters use a consistent 2:3 portrait frame. The image is contained, not cropped, on a background filled with the poster’s dominant color (`src/app/services/dominant_color.py`, `src/templates/app/components/detail_poster.html`, `src/static/js/poster-contain.js`). TV episode tiles center the still on that color. Podcast episode tiles use the portrait poster.

List/Tile and Old/New toolbar controls are square 44×44 buttons. Other toolbar actions keep a 44px minimum height. On a narrow screen the dashboard See all toolbar keeps the heading, view toggle, Year filter, and Dashboard back control usable without clipping.

## Local development

Source checkout for this setup: `~/Desktop/Projects/Yamtrack`.

Prerequisites match upstream: [uv](https://docs.astral.sh/uv/getting-started/installation/), Redis, Docker, GNU gettext, and the Tailwind CLI if you rebuild `src/static/css/main.css`.

```bash
cd ~/Desktop/Projects/Yamtrack
uv sync
```

Create a `.env` in the repository root with the keys you use (`TMDB_API`, `SECRET`, optional `OMDB_API_KEY`, and the rest listed in `docs/env-variables.md`). `.env` is gitignored.

```bash
cd src
uv run manage.py migrate
uv run manage.py compilemessages
```

Run the app with the `Procfile` (`uvx honcho -e /dev/null start`) or with `uv run manage.py runserver` from `src`, plus a Celery worker. Upstream development notes are in `docs/development.md`.

## Tests and Ruff

From the source checkout, using the repo virtualenv:

```bash
cd ~/Desktop/Projects/Yamtrack/src
../.venv/bin/python manage.py test --noinput
../.venv/bin/python manage.py test app.tests.test_dashboard_podcasts --noinput
../.venv/bin/python manage.py makemigrations --check --dry-run
```

Pass any Django test label in place of `app.tests.test_dashboard_podcasts`. Tests use `src/config/test_settings.py` (FakeRedis, eager Celery, no live OMDb key).

```bash
cd ~/Desktop/Projects/Yamtrack
.venv/bin/ruff check
.venv/bin/ruff format --check
```

Useful focused labels for this fork include `app.tests.test_dashboard`, `app.tests.test_dashboard_podcasts`, `app.tests.test_view_capabilities`, `app.tests.test_year_filter`, `app.tests.test_score_strip`, `app.tests.test_episode_stats`, `app.tests.test_podcast_rss`, `app.tests.views.test_podcast`, and `integrations.tests.imports.test_castbox`.

## Personal Docker workflow

These directories sit outside the git repository.

| Role | Location | App | Redis | Port |
| --- | --- | --- | --- | --- |
| Source | `~/Desktop/Projects/Yamtrack` | image build only | | |
| Test | `~/Desktop/Projects/yamtrack-test` | container `yamtrack-test`, Compose project `yamtrack-test` | `yamtrack-test-redis` | 8001 |
| Production | `~/yamtrack` | container `yamtrack` | `yamtrack-redis` | 8000 |

Test uses its own database in `~/Desktop/Projects/yamtrack-test/db`. Production uses the SQLite WAL database `~/yamtrack/db/db.sqlite3`, mounted at `/yamtrack/db`. Production backups go in `~/yamtrack/backups/`. Deployment history is `~/yamtrack/ROLLBACK-dashboard.md`.

Never copy the test database over production. Never run `docker compose down -v`. Never flush Redis.

### Build an image

From the source checkout, after the commit you intend to deploy:

```bash
cd ~/Desktop/Projects/Yamtrack
docker build -t yamtrack:personal-<short sha> .
```

### Deploy to test

1. Build `yamtrack:personal-<short sha>` from the source checkout.
2. Set the `image:` line in the test `docker-compose.yml` to that tag.
3. Start only the app container:

```bash
cd ~/Desktop/Projects/yamtrack-test
docker compose up -d --no-deps yamtrack
```

Confirm the test app on port 8001 before touching production.

### Back up production

Before every production deploy:

1. Take a SQLite online backup to `~/yamtrack/backups/db-pre-<change>-<timestamp>.sqlite3`.
2. Run `PRAGMA integrity_check` on that backup.
3. Copy the current production `docker-compose.yml` into `~/yamtrack/backups/`.
4. If `/yamtrack/backups` inside the container contains files, preserve those files. That path is not mounted, so a container recreate would drop them.

### Deploy to production

Point the production Compose `image:` line at the tested tag, then:

```bash
cd ~/yamtrack
docker compose up -d --no-deps --no-build --pull never yamtrack
docker compose ps
```

Check `http://127.0.0.1:8000/health/`. Record the image tag, backup filename, and result in `~/yamtrack/ROLLBACK-dashboard.md`.

### Rollback

Restore the saved Compose file and start the previous image with the same production start command.

If the database must be restored:

1. Stop the `yamtrack` container.
2. Move `db.sqlite3`, `db.sqlite3-wal`, and `db.sqlite3-shm` aside.
3. Copy the backup into place as `db.sqlite3`.
4. Restore the saved Compose file.
5. Start `yamtrack` again.

A database restore loses writes made after the backup.

## Installing with Docker (upstream example)

The files `docker-compose.yml` and `docker-compose.postgres.yml` in this repository are the upstream examples. For a generic install, follow [Setup documentation](https://fuzzygrim.github.io/Yamtrack/release/setup/). This personal machine uses the test and production directories above, not those example files as the live Compose projects.

## Support the upstream project

Yamtrack is FuzzyGrim's project. Stars, bug reports, feature suggestions, and pull requests for upstream belong on [GitHub](https://github.com/FuzzyGrim/Yamtrack). Translations are on [Crowdin](https://crowdin.com/project/yamtrack). Financial support: [Ko-fi](https://ko-fi.com/fuzzygrim).

This personal fork is maintained separately on `personal/home-dashboard`.

<!-- --8<-- [end:docs-index-body] -->

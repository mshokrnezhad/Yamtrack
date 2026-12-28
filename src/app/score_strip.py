"""Build the compact detail-page score strip."""

from decimal import Decimal, InvalidOperation

from django.utils.translation import gettext as _

from app.models import Item, ItemRating, MediaTypes, Sources
from app.ratings import format_public_value, format_source_value

MISSING_SCORES = {"", "-", "\u2013", "\u2014", "n/a", "N/A", "none", "None"}
PROVIDER_LABELS = {
    Sources.TMDB.value: "TMDB",
    Sources.MAL.value: "MAL",
    Sources.ANILIST.value: "AniList",
    Sources.MANGAUPDATES.value: "MangaUpdates",
    Sources.IGDB.value: "IGDB",
    Sources.OPENLIBRARY.value: "Open Library",
    Sources.HARDCOVER.value: "Hardcover",
    Sources.COMICVINE.value: "Comic Vine",
    Sources.BGG.value: "BGG",
    Sources.GOODREADS.value: "Goodreads",
}
PUBLIC_SHORT_LABELS = {
    "imdb": "IMDb",
    "rotten_tomatoes": "RT",
    "metacritic": "Metacritic",
    "tmdb": "TMDB",
    "letterboxd": "Letterboxd",
}


def has_score(value):
    """Return whether ``value`` is a real score, including numeric zero."""
    if value is None:
        return False
    if isinstance(value, str) and value.strip() in MISSING_SCORES:
        return False
    try:
        Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return False
    return True


def has_external_score(score, score_count=None):
    """Return whether a provider score is real and backed by votes."""
    if not has_score(score):
        return False
    try:
        if Decimal(str(score)) == 0:
            return False
    except (InvalidOperation, ValueError, TypeError):
        return False
    if score_count is None:
        return True
    try:
        return int(score_count) > 0
    except (TypeError, ValueError):
        return True


def format_personal(value):
    """Format a personal 0-10 score, keeping a real zero."""
    if not has_score(value):
        return ""
    number = Decimal(str(value))
    if number == number.to_integral():
        return str(int(number))
    return format_public_value(number)


def build(context):
    """Return template context for the shared score strip."""
    request = context.get("request")
    user = getattr(request, "user", None)
    capabilities = context.get("capabilities") or {}
    media = context.get("media") or {}
    public_ratings = context.get("public_ratings") or {}
    pills = _external_pills(media, public_ratings, context.get("media_type"))
    letterboxd = _letterboxd_state(public_ratings, user, capabilities)
    personal = _personal_state(context, capabilities, user)
    show = bool(personal or pills or letterboxd["show_pill"])
    return {
        "score_strip": {
            "show": show,
            "personal": personal,
            "pills": pills,
            "letterboxd": letterboxd,
        },
        "media": media,
        "media_type": context.get("media_type"),
        "current_instance": context.get("current_instance"),
        "selected_episode": context.get("selected_episode"),
        "capabilities": capabilities,
        "public_ratings": public_ratings,
    }


def _personal_state(context, capabilities, user):
    """Return the personal score pill, or None when this page has none."""
    if not capabilities.get("has_personal_score"):
        return None
    if user is None or not getattr(user, "is_authenticated", False):
        return None

    selected = context.get("selected_episode")
    if selected is not None:
        value = selected.get("score")
        return {
            "kind": "podcast_episode",
            "editable": True,
            "value": value if has_score(value) else None,
            "display": format_personal(value),
            "episode": selected,
        }

    instance = context.get("current_instance")
    if instance is not None:
        value = getattr(instance, "score", None)
        return {
            "kind": "tracked",
            "editable": True,
            "value": value if has_score(value) else None,
            "display": format_personal(value),
            "instance_id": instance.id,
            "media_type": context.get("media_type"),
        }

    if capabilities.get("has_inline_tracking_form"):
        return None
    return {
        "kind": "untracked",
        "editable": True,
        "value": None,
        "display": "",
    }


def _letterboxd_state(public_ratings, user, capabilities):
    """Return Letterboxd pill and editor state."""
    enabled = bool(capabilities.get("has_letterboxd") and public_ratings.get("show"))
    raw = public_ratings.get("letterboxd_input") or ""
    has_value = bool(raw) or raw == "0"
    if not has_value:
        for source in public_ratings.get("sources") or []:
            if source.get("key") == "letterboxd" and not source.get("missing"):
                has_value = True
                raw = source.get("display", "").replace("/5", "")
                break
    editable = bool(
        enabled
        and user is not None
        and getattr(user, "is_authenticated", False)
        and not getattr(user, "is_demo", False),
    )
    display = ""
    if has_value:
        display = raw if str(raw).endswith("/5") else f"{raw}/5"
    return {
        "enabled": enabled,
        "editable": editable,
        "show_pill": bool(enabled and has_value),
        "show_action": editable,
        "value": raw if has_value else "",
        "display": display,
        "source": public_ratings.get("source"),
        "media_type": public_ratings.get("media_type"),
        "media_id": public_ratings.get("media_id"),
    }


def _external_pills(media, public_ratings, media_type):
    """Return visible external score pills, skipping blanks and duplicates."""
    pills = []
    seen = set()

    if public_ratings.get("show") and not public_ratings.get("aggregate_missing"):
        aggregate = public_ratings.get("aggregate_display")
        if has_score(aggregate):
            pills.append(
                {"key": "public", "label": _("Public"), "display": aggregate},
            )
            seen.add("public")

    if public_ratings.get("show"):
        for source in public_ratings.get("sources") or []:
            key = source.get("key")
            if key == "letterboxd" or source.get("missing") or key in seen:
                continue
            display = source.get("display")
            if not _display_has_score(display):
                continue
            pills.append(
                {
                    "key": key,
                    "label": PUBLIC_SHORT_LABELS.get(key, source.get("label") or key),
                    "display": display,
                },
            )
            seen.add(key)

    provider_pill = _provider_pill(media, seen)
    if provider_pill is not None:
        pills.append(provider_pill)
        seen.add(provider_pill["key"])

    extra = _stored_extra_pills(media, media_type, seen)
    pills.extend(extra)
    return pills


def _provider_pill(media, seen):
    """Return the catalog provider score when it is not already shown."""
    if not isinstance(media, dict):
        return None
    score = media.get("score")
    if not has_external_score(score, media.get("score_count")):
        return None
    source = media.get("source")
    key = {
        Sources.TMDB.value: "tmdb",
        Sources.MAL.value: "mal",
        Sources.IGDB.value: "igdb",
        Sources.GOODREADS.value: "goodreads",
        Sources.ANILIST.value: "anilist",
        Sources.HARDCOVER.value: "hardcover",
        Sources.OPENLIBRARY.value: "openlibrary",
        Sources.BGG.value: "bgg",
        Sources.MANGAUPDATES.value: "mangaupdates",
    }.get(source, source)
    if not key or key in seen:
        return None
    label = PROVIDER_LABELS.get(source, (source or "").upper() or _("Score"))
    return {
        "key": key,
        "label": label,
        "display": f"{format_public_value(score)}/10",
    }


def _stored_extra_pills(media, media_type, seen):
    """Return stored critic or Goodreads scores that the catalog omitted."""
    if not isinstance(media, dict):
        return []
    item = _find_item(media, media_type)
    if item is None:
        return []
    rating = ItemRating.objects.filter(item=item).first()
    if rating is None:
        return []

    pills = []
    if (
        media_type == MediaTypes.GAME.value
        and "metacritic" not in seen
        and has_score(rating.metacritic_value)
    ):
        pills.append(
            {
                "key": "metacritic",
                "label": "Metacritic",
                "display": format_source_value(rating.metacritic_value, ""),
            },
        )
    if (
        "goodreads" not in seen
        and media.get("source") != Sources.GOODREADS.value
        and has_score(rating.goodreads_value)
    ):
        pills.append(
            {
                "key": "goodreads",
                "label": "Goodreads",
                "display": f"{format_public_value(rating.goodreads_value)}/5",
            },
        )
    return pills


def _find_item(media, media_type):
    """Return the catalog item for this detail page, if it is stored."""
    media_id = media.get("media_id")
    source = media.get("source")
    item_type = media.get("media_type") or media_type
    if not media_id or not source or not item_type:
        return None
    return Item.objects.filter(
        media_id=media_id,
        source=source,
        media_type=item_type,
        season_number=media.get("season_number"),
        episode_number=media.get("episode_number"),
    ).first()


def _display_has_score(display):
    """Return whether a formatted public score is present."""
    if display is None:
        return False
    text = str(display).strip()
    if text in MISSING_SCORES:
        return False
    stripped = text.rstrip("%").replace("/10", "").replace("/5", "")
    return has_score(stripped)

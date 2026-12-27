"""Release-year filter shared by the library, dashboards, lists, and home."""

import re
from datetime import date
from urllib.parse import urlencode

from django.db.models import Case, DateField, F, OuterRef, Q, Subquery, When
from django.db.models.functions import Coalesce, ExtractYear
from django.utils.translation import gettext as _

from app.models import TV, Item, MediaTypes, Movie, Season

YEAR_TYPES = (
    MediaTypes.MOVIE.value,
    MediaTypes.TV.value,
    MediaTypes.SEASON.value,
)
PRESERVE_KEYS = (
    "sort",
    "status",
    "layout",
    "search",
    "q",
    "type",
    "hide_unreleased",
    "view",
)
_YEAR = r"\d{4}"
_SINGLE = re.compile(rf"^{_YEAR}$")
_RANGE = re.compile(rf"^({_YEAR})?-({_YEAR})?$")


def parse_year(value):
    """Return inclusive ``(start, end)`` years, or None when nothing is filtered.

    Either side may be None for an open range. A single year is ``(year, year)``.
    Invalid text, including a reversed range, is All.
    """
    text = "" if value is None else str(value).strip()
    if text == "" or text.lower() == "all":
        return None
    if _SINGLE.fullmatch(text):
        return (int(text), int(text))
    match = _RANGE.fullmatch(text)
    start = int(match.group(1)) if match and match.group(1) else None
    end = int(match.group(2)) if match and match.group(2) else None
    reversed_range = start is not None and end is not None and start > end
    if match is None or text == "-" or reversed_range:
        return None
    if start is None and end is None:
        return None
    return (start, end)


def canonical_year(value):
    """Return the stored preference. An empty string means All."""
    bounds = parse_year(value)
    if bounds is None:
        return ""
    start, end = bounds
    if start is not None and start == end:
        return str(start)
    if start is None:
        return f"-{end}"
    if end is None:
        return f"{start}-"
    return f"{start}-{end}"


def empty_message(label):
    """Return the empty-state sentence for an active year filter."""
    return _("No titles from %(year)s.") % {"year": label}


def request_year_raw(params):
    """Return the year text from a request, or None when the param is absent.

    A filled From/To pair wins over All. A concrete year in the select wins
    over leftover range inputs.
    """
    has_year = "year" in params
    has_from = "from" in params
    has_to = "to" in params
    if not has_year and not has_from and not has_to:
        return None
    year = (params.get("year") or "").strip()
    start = (params.get("from") or "").strip()
    end = (params.get("to") or "").strip()
    if year and year not in {"all", "range"}:
        return year
    if start or end or year == "range":
        if not start and not end:
            return "all"
        return f"{start}-{end}"
    if has_year:
        return year or "all"
    return None


def _acceptable(raw):
    """Return a stored label, or None when the text is not a year filter."""
    text = str(raw).strip()
    if text == "" or text.lower() == "all":
        return ""
    label = canonical_year(text)
    if label:
        return label
    return None


def resolve_year(request, *, save):
    """Return ``(bounds or None, label)``.

    ``?year=`` saves when ``save`` is set. An absent parameter reads the saved
    label in that case, and means All otherwise. Invalid text is All and is
    not stored.
    """
    raw = request_year_raw(request.GET)
    user = request.user
    if raw is not None:
        label = _acceptable(raw)
        if label is None:
            return None, ""
        if save and user.is_authenticated:
            user.update_preference("release_year_filter", label)
        return parse_year(label) if label else None, label
    if save and user.is_authenticated:
        label = canonical_year(getattr(user, "release_year_filter", ""))
        return parse_year(label) if label else None, label
    return None, ""


def year_context(request, *, save, owner=None):
    """Return the template context for the Year control."""
    bounds, label = resolve_year(request, save=save)
    user = request.user if owner is None else owner
    years = available_years(user) if getattr(user, "pk", None) else []
    preserve = [
        (key, request.GET.get(key))
        for key in PRESERVE_KEYS
        if request.GET.get(key) not in (None, "")
    ]
    is_range = bool(bounds) and bounds[0] != bounds[1]
    return {
        "show": True,
        "value": label,
        "active": bool(label),
        "bounds": bounds,
        "choices": years,
        "preserve": preserve,
        "clear_query": urlencode([*preserve, ("year", "all")]),
        "from": "" if not is_range or bounds[0] is None else str(bounds[0]),
        "to": "" if not is_range or bounds[1] is None else str(bounds[1]),
    }


def inactive_year():
    """Context for a page that does not offer the Year control."""
    return {
        "show": False,
        "value": "",
        "active": False,
        "bounds": None,
        "choices": [],
        "preserve": [],
        "clear_query": "year=all",
        "from": "",
        "to": "",
    }


def available_years(user):
    """Return release years present in this user's movies and shows, newest first."""
    if not getattr(user, "pk", None):
        return []
    tracked = Movie.objects.filter(user=user).values("item_id")
    shows = TV.objects.filter(user=user).values("item_id")
    seasons = Season.objects.filter(user=user).values("item_id")
    listed = Item.objects.filter(
        custom_lists__owner=user,
        media_type__in=YEAR_TYPES,
    ).values("id")
    items = Item.objects.filter(
        Q(pk__in=tracked) | Q(pk__in=shows) | Q(pk__in=seasons) | Q(pk__in=listed),
    )
    years = (
        _annotate_release(items, on_item=True)
        .exclude(effective_release__isnull=True)
        .annotate(release_year=ExtractYear("effective_release"))
        .values_list("release_year", flat=True)
        .distinct()
        .order_by("-release_year")
    )
    return [year for year in years if year]


def apply_year_filter(queryset, bounds, *, keep_other_types=False):
    """Limit a media or item queryset to the year bounds.

    Items with no release date are left out. Seasons use their own date, then
    the parent show's date. With ``keep_other_types``, books and the rest stay.
    """
    if not bounds:
        return queryset
    on_item = queryset.model is Item
    queryset = _annotate_release(queryset, on_item=on_item)
    dated = _bounds_q(bounds)
    if keep_other_types:
        return queryset.filter(~Q(media_type__in=YEAR_TYPES) | dated)
    return queryset.filter(dated)


def _bounds_q(bounds):
    start, end = bounds
    if start is not None and start == end:
        return Q(effective_release__year=start)
    query = Q(effective_release__isnull=False)
    if start is not None:
        query &= Q(effective_release__gte=date(start, 1, 1))
    if end is not None:
        query &= Q(effective_release__lte=date(end, 12, 31))
    return query


def _parent_show_date(media_id_ref, source_ref):
    return Subquery(
        Item.objects.filter(
            media_id=OuterRef(media_id_ref),
            source=OuterRef(source_ref),
            media_type=MediaTypes.TV.value,
            season_number__isnull=True,
            episode_number__isnull=True,
        ).values("release_date")[:1],
        output_field=DateField(),
    )


def _annotate_release(queryset, *, on_item):
    if on_item:
        parent = _parent_show_date("media_id", "source")
        release = Case(
            When(
                media_type=MediaTypes.SEASON.value,
                then=Coalesce(F("release_date"), parent),
            ),
            default=F("release_date"),
            output_field=DateField(),
        )
    else:
        parent = _parent_show_date("item__media_id", "item__source")
        release = Case(
            When(
                item__media_type=MediaTypes.SEASON.value,
                then=Coalesce(F("item__release_date"), parent),
            ),
            default=F("item__release_date"),
            output_field=DateField(),
        )
    return queryset.annotate(effective_release=release)

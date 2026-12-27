from django.conf import settings

from app.models import Item, MediaTypes, PodcastEpisode, PodcastMetadata, Sources
from app.podcasts import channel_entries
from app.providers import services

PAGE_SIZE = 24


def podcast(media_id):
    """Return stored podcast metadata. Does not make HTTP requests."""
    item = (
        Item.objects.filter(
            media_id=str(media_id),
            media_type=MediaTypes.PODCAST.value,
        )
        .select_related("podcast_metadata")
        .first()
    )
    if item is None:
        services.raise_not_found_error(
            Sources.PODCAST.value,
            media_id,
            MediaTypes.PODCAST.value,
        )

    metadata = _metadata(item)
    channels = channel_entries(metadata.castbox_channel_ids if metadata else [])
    source_url = ""
    if metadata and metadata.rss_url:
        source_url = metadata.rss_url
    elif metadata and metadata.castbox_url:
        source_url = metadata.castbox_url
    elif channels:
        source_url = channels[0]["url"]

    episode_count = PodcastEpisode.objects.filter(item=item).count()
    return {
        "media_id": item.media_id,
        "source": item.source,
        "source_url": source_url,
        "media_type": MediaTypes.PODCAST.value,
        "title": item.title,
        "max_progress": episode_count or None,
        "image": item.image or settings.IMG_NONE,
        "synopsis": (metadata.description if metadata else "")
        or "No synopsis available.",
        "genres": [],
        "score": None,
        "score_count": None,
        "details": {
            "author": metadata.author if metadata else "",
            "language": metadata.language if metadata else "",
            "rss_url": metadata.rss_url if metadata else "",
            "castbox_url": metadata.castbox_url if metadata else "",
            "castbox_channels": channels,
            "is_ongoing": metadata.is_ongoing if metadata else True,
            "episodes": episode_count,
        },
        "related": {},
    }


def search(query, page):
    """Search locally stored podcasts. Does not make HTTP requests."""
    queryset = Item.objects.filter(
        media_type=MediaTypes.PODCAST.value,
        title__icontains=query,
    ).order_by("title")
    total = queryset.count()
    start = (max(int(page), 1) - 1) * PAGE_SIZE
    results = [
        {
            "media_id": item.media_id,
            "source": item.source,
            "media_type": MediaTypes.PODCAST.value,
            "title": item.title,
            "image": item.image,
        }
        for item in queryset[start : start + PAGE_SIZE]
    ]
    return {
        "page": int(page),
        "total_results": total,
        "total_pages": max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1),
        "results": results,
    }


def _metadata(item):
    """Return podcast metadata, or None when the row is missing."""
    try:
        return item.podcast_metadata
    except PodcastMetadata.DoesNotExist:
        return None

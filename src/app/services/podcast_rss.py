"""Fetch and merge podcast RSS feeds without deleting saved episodes."""

import logging
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from xml.etree.ElementTree import ParseError

import requests
from defusedxml import ElementTree
from django.conf import settings
from django.utils import timezone

from app.models import Item, MediaTypes, PodcastEpisode, PodcastMetadata
from app.podcasts import episode_match, remember_release_date

logger = logging.getLogger(__name__)

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
_UNESCAPED_AMP = re.compile(
    r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9A-Fa-f]+);)",
)
_DURATION = re.compile(r"^(?:(\d+):)?(\d+):(\d+)$")
_XML_DECL_ENCODING = re.compile(
    rb"""<\?xml[^>]*encoding\s*=\s*['"]([A-Za-z0-9._-]+)['"]""",
    re.IGNORECASE,
)
_XML_DECL_SCAN = 256


def refresh_item(item, xml_text=None):
    """Merge the podcast RSS feed into saved episodes. Never deletes rows."""
    metadata = PodcastMetadata.objects.filter(item=item).first()
    rss_url = metadata.rss_url if metadata else ""
    if xml_text is None:
        if not rss_url:
            return {"created": 0, "updated": 0, "kept": 0}
        xml_text = fetch_feed(rss_url)
    parsed = parse_feed(xml_text)
    return apply_feed(item, parsed)


def refresh_all(queryset=None):
    """Refresh every podcast that has an RSS URL. Returns per-item counts."""
    items = queryset
    if items is None:
        items = Item.objects.filter(
            media_type=MediaTypes.PODCAST.value,
            podcast_metadata__rss_url__gt="",
        )
    results = []
    for item in items.select_related("podcast_metadata"):
        try:
            counts = refresh_item(item)
        except (requests.RequestException, ParseError, ValueError) as error:
            logger.warning("RSS refresh failed for %s: %s", item, error)
            results.append({"item": item, "error": str(error)})
            continue
        results.append({"item": item, **counts})
    return results


def fetch_feed(url):
    """Download an RSS feed. Used by refresh, never during page render."""
    response = requests.get(url, timeout=settings.REQUEST_TIMEOUT)
    response.raise_for_status()
    return decode_feed_bytes(response.content)


def decode_feed_bytes(payload):
    """Decode RSS bytes using BOM, XML declaration, then UTF-8."""
    if not payload:
        return ""
    if payload.startswith(b"\xef\xbb\xbf"):
        return payload.decode("utf-8-sig")
    if payload.startswith((b"\xff\xfe", b"\xfe\xff")):
        return payload.decode("utf-16")
    encoding = "utf-8"
    match = _XML_DECL_ENCODING.search(payload[:_XML_DECL_SCAN])
    if match:
        encoding = match.group(1).decode("ascii")
    try:
        return payload.decode(encoding)
    except (LookupError, UnicodeDecodeError):
        return payload.decode("utf-8", errors="replace")


def parse_feed(xml_text):
    """Parse RSS 2.0 with the iTunes namespace into channel and episode dicts."""
    if isinstance(xml_text, bytes):
        xml_text = decode_feed_bytes(xml_text)
    cleaned = _UNESCAPED_AMP.sub("&amp;", xml_text or "")
    root = ElementTree.fromstring(cleaned)
    channel = root.find("channel")
    if channel is None:
        channel = root
    image = _image(channel)
    episodes = [_episode(node) for node in channel.findall("item")]
    return {
        "title": _text(channel, "title"),
        "author": _itunes(channel, "author") or _text(channel, "author"),
        "description": _text(channel, "description"),
        "language": _text(channel, "language"),
        "image": image,
        "episodes": [episode for episode in episodes if episode["title"]],
    }


def apply_feed(item, parsed):
    """Create missing episodes and fill blank metadata. Keep user tracking."""
    metadata, _created = PodcastMetadata.objects.get_or_create(item=item)
    _fill_blank(metadata, "author", parsed.get("author"))
    _fill_blank(metadata, "description", parsed.get("description"))
    _fill_blank(metadata, "language", parsed.get("language"))
    metadata.last_rss_refresh = timezone.now()
    metadata.save()

    if parsed.get("title") and not item.title:
        item.title = parsed["title"]
        item.save(update_fields=["title"])
    if parsed.get("image") and (not item.image or item.image == settings.IMG_NONE):
        item.image = parsed["image"]
        item.save(update_fields=["image"])

    existing = list(PodcastEpisode.objects.filter(item=item))
    created = updated = kept = 0
    has_seasons = any(episode.get("season_number") for episode in parsed["episodes"])
    for incoming in parsed["episodes"]:
        if not has_seasons:
            incoming["season_number"] = None
        match = episode_match(existing, incoming)
        if match is None:
            episode = PodcastEpisode.objects.create(
                item=item,
                **_episode_fields(incoming),
            )
            existing.append(episode)
            created += 1
            continue
        changed = _fill_episode(match, incoming)
        if changed:
            updated += 1
        else:
            kept += 1
    remember_release_date(item)
    return {"created": created, "updated": updated, "kept": kept}


def _episode_fields(incoming):
    return {
        "guid": incoming.get("guid") or "",
        "title": incoming["title"],
        "description": incoming.get("description") or "",
        "release_date": incoming.get("release_date"),
        "duration_seconds": incoming.get("duration_seconds"),
        "link": incoming.get("link") or "",
        "enclosure_url": incoming.get("enclosure_url") or "",
        "season_number": incoming.get("season_number"),
        "episode_number": incoming.get("episode_number"),
    }


def _fill_episode(episode, incoming):
    """Fill blank catalog fields. Never touch user status rows."""
    changed = []
    mapping = {
        "guid": incoming.get("guid") or "",
        "description": incoming.get("description") or "",
        "release_date": incoming.get("release_date"),
        "duration_seconds": incoming.get("duration_seconds"),
        "link": incoming.get("link") or "",
        "enclosure_url": incoming.get("enclosure_url") or "",
        "season_number": incoming.get("season_number"),
        "episode_number": incoming.get("episode_number"),
    }
    if incoming.get("title") and not episode.title:
        episode.title = incoming["title"]
        changed.append("title")
    for field, value in mapping.items():
        current = getattr(episode, field)
        if current in (None, "") and value not in (None, ""):
            setattr(episode, field, value)
            changed.append(field)
    if changed:
        episode.save(update_fields=changed)
        return True
    return False


def _fill_blank(obj, field, value):
    if value and not getattr(obj, field):
        setattr(obj, field, value)


def _episode(node):
    enclosure = node.find("enclosure")
    enclosure_url = ""
    if enclosure is not None:
        enclosure_url = enclosure.attrib.get("url", "")
    guid_node = node.find("guid")
    guid = (guid_node.text or "").strip() if guid_node is not None else ""
    return {
        "guid": guid,
        "title": _text(node, "title"),
        "description": _text(node, "description"),
        "release_date": _pub_date(_text(node, "pubDate")),
        "duration_seconds": _duration(_itunes(node, "duration")),
        "link": _text(node, "link"),
        "enclosure_url": enclosure_url,
        "season_number": _positive(_itunes(node, "season")),
        "episode_number": _positive(_itunes(node, "episode")),
    }


def _image(channel):
    itunes_image = channel.find(f"{{{ITUNES}}}image")
    if itunes_image is not None:
        href = itunes_image.attrib.get("href")
        if href:
            return href
    image = channel.find("image")
    if image is not None:
        return _text(image, "url")
    return ""


def _text(node, tag):
    child = node.find(tag)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _itunes(node, tag):
    child = node.find(f"{{{ITUNES}}}{tag}")
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _pub_date(value):
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
    if parsed is None:
        return None
    return parsed.date()


def _duration(value):
    if not value:
        return None
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    match = _DURATION.match(text)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    return hours * 3600 + minutes * 60 + seconds


def _positive(value):
    if not value:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return number

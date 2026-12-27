from django.core.management.base import BaseCommand

from app.services.podcast_rss import refresh_all


class Command(BaseCommand):
    """Refresh RSS feeds for stored podcasts without deleting episodes."""

    help = "Refresh podcast RSS feeds. Saved episodes and user statuses are kept."

    def handle(self, *_args, **_options):
        """Refresh every podcast that has an RSS URL."""
        results = refresh_all()
        created = updated = failed = 0
        for result in results:
            if result.get("error"):
                failed += 1
                self.stderr.write(f"{result['item']}: {result['error']}")
                continue
            created += result.get("created", 0)
            updated += result.get("updated", 0)
        self.stdout.write(
            f"Refreshed {len(results) - failed} podcasts. "
            f"Created {created}. Updated {updated}. Failed {failed}.",
        )

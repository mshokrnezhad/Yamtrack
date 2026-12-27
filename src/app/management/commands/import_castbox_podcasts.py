from django.core.management.base import BaseCommand, CommandError

from integrations.imports.castbox import (
    format_summary,
    import_castbox,
    load_payload,
    resolve_user,
)


class Command(BaseCommand):
    """Import Castbox podcasts from a normalized JSON file."""

    help = "Import Castbox podcasts. Re-running never deletes episodes or user notes."

    def add_arguments(self, parser):
        """Accept user, file, dry-run, and channel filters."""
        parser.add_argument("--username", default="")
        parser.add_argument("--file", required=True)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--channels", default="")

    def handle(self, *_args, **options):
        """Import or preview the Castbox JSON file."""
        try:
            user = resolve_user(options["username"])
            payload = load_payload(options["file"])
        except (OSError, TypeError, ValueError) as error:
            raise CommandError(str(error)) from error
        summary = import_castbox(
            user,
            payload,
            dry_run=options["dry_run"],
            channels=options["channels"] or None,
        )
        self.stdout.write(format_summary(summary, dry_run=options["dry_run"]))

from django.core.management.base import BaseCommand, CommandError

from reels.services import (
    MetaAPIError,
    MetaConfigurationError,
    refresh_active_sources,
)


class Command(BaseCommand):
    help = "Refresh active, approved Instagram hashtag sources."

    def handle(self, *args, **options):
        try:
            refreshed, stored = refresh_active_sources()
        except (MetaAPIError, MetaConfigurationError) as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Refreshed {refreshed} due source(s); stored or updated {stored} Reel result(s)."
            )
        )

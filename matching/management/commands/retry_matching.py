"""Run matching again for reports where it failed or didn't finish (X3, ER5).

The live site runs this every 15 minutes (see .platform/hooks/postdeploy).
On your laptop:  python manage.py retry_matching
"""
from django.core.management.base import BaseCommand

from matching.runner import retry_pending


class Command(BaseCommand):
    help = "Run matching again for every report that still needs it."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=500)

    def handle(self, *args, **opts):
        done, failed = retry_pending(limit=opts["limit"])
        self.stdout.write(f"Matching re-run for {done} report(s); {failed} still failing.")

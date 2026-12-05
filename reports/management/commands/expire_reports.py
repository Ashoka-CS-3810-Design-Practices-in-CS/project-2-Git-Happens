"""Expire reports with no activity for 90 days (L4).

The live site runs this once a day (see .platform/hooks/postdeploy).
On your laptop:  python manage.py expire_reports
"""
from django.core.management.base import BaseCommand

from reports.expiry import expire_due, expiry_days


class Command(BaseCommand):
    help = "Mark reports with no activity for 90 days as expired."

    def handle(self, *args, **opts):
        n = expire_due()
        self.stdout.write(f"{n} report(s) expired after {expiry_days()} days with no activity.")

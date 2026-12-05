"""Reports with no activity expire (L4, NFR4).

An OPEN or MATCH_PENDING report that nobody has touched for 90 days
(settings.REPORT_EXPIRY_DAYS) becomes EXPIRED: it leaves the map, its chats
become read-only and its waiting suggestions are withdrawn. The owner can
reopen it. Runs once a day on the live site (`manage.py expire_reports`).
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Report
from .services import EDITABLE, change_status


def expiry_days():
    return getattr(settings, "REPORT_EXPIRY_DAYS", 90)


def due(now=None):
    cutoff = (now or timezone.now()) - timedelta(days=expiry_days())
    return Report.objects.filter(status__in=EDITABLE, last_activity_at__lt=cutoff)


def expire_one(report_id, now=None):
    """Expire one report if it is still due. True if it changed."""
    with transaction.atomic():
        report = due(now).select_for_update().filter(pk=report_id).first()
        if report is None:
            return False     # someone touched it meanwhile
        change_status(report, Report.Status.EXPIRED, None,
                      note=f"No activity for {expiry_days()} days")
        return True


def expire_due(now=None):
    """Expire every report that is due. Each one is its own small change."""
    return sum(expire_one(pk, now) for pk in list(due(now).values_list("pk", flat=True)))

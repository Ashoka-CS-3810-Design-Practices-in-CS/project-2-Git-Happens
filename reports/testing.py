"""Small helpers that the tests in every app use to make users and reports."""
from datetime import timedelta
from itertools import count

from django.contrib.auth import get_user_model
from django.utils import timezone

from reports.models import Category, Report

_n = count(1)


def make_user(**extra):
    n = next(_n)
    return get_user_model().objects.create_user(
        username=f"user{n}", email=f"user{n}@ashoka.edu.in", **extra)


def make_report(kind="LOST", owner=None, **extra):
    start = timezone.now() - timedelta(hours=2)
    fields = dict(
        owner=owner or make_user(), report_type=kind, title="Blue bottle",
        description="Steel bottle with a sticker",
        category=Category.objects.get_or_create(name="Water bottles")[0],
        event_start=start, event_end=start + timedelta(hours=1),
        latitude="28.945000", longitude="77.105000",
    )
    fields.update(extra)
    return Report.objects.create(**fields)

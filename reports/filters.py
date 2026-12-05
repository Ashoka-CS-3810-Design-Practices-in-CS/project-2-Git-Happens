"""Search and filters (R5, FR5, algorithm A3).

One function, `search`, is used by the browse list (R6), the map pins (M1)
and the map's JSON, so they always agree. Filters: lost or found, category,
status, dates, a landmark, an area of the map and words in the title or
description.

Privacy (FR11): only reports still in play are listed, reports hidden by a
moderator are left out (except your own), and a search by landmark or area
never matches someone's hidden location (visibility.py).
"""
from datetime import datetime, time
from decimal import Decimal

from django import forms
from django.db.models import Q
from django.utils import timezone

from maps.models import Landmark

from . import visibility
from .models import Category, Report
from .services import ACTIVE

S = Report.Status


class FilterForm(forms.Form):
    """Reads filters from the web address (?type=LOST&category=3...).

    Anything that doesn't make sense is shown as an error next to it and
    ignored, so a bad filter never breaks the page.
    """
    q = forms.CharField(label="Words", required=False, max_length=100,
                        widget=forms.TextInput(attrs={"placeholder": "e.g. blue bottle"}))
    type = forms.ChoiceField(label="Lost or found", required=False,
                             choices=[("", "Lost and found")] + list(Report.Type.choices))
    category = forms.ModelChoiceField(label="Category", required=False,
                                      queryset=Category.objects.order_by("name"),
                                      empty_label="All")
    status = forms.ChoiceField(label="Status", required=False,
                               choices=[("", "Any active")] + [(s.value, s.label) for s in S
                                                               if s in ACTIVE])
    date_from = forms.DateField(label="From", required=False,
                                widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(label="To", required=False,
                              widget=forms.DateInput(attrs={"type": "date"}))
    landmark = forms.ModelChoiceField(label="Near", required=False,
                                      queryset=Landmark.objects.order_by("name"),
                                      empty_label="Anywhere on campus")
    bbox = forms.CharField(required=False, widget=forms.HiddenInput)

    def clean(self):
        data = super().clean()
        a, b = data.get("date_from"), data.get("date_to")
        if a and b and a > b:
            self.add_error("date_to", "The end date must be on or after the start date.")
        if data.get("bbox"):
            try:
                data["box"] = parse_box(data["bbox"])
            except ValueError as e:
                self.add_error("bbox", str(e))
        return data

    def filters(self):
        """The filters that are valid, as a dict for `search`."""
        if not self.is_bound:
            return {}
        self.is_valid()
        data = getattr(self, "cleaned_data", {})
        return {k: v for k, v in data.items() if v not in (None, "", [])}


def parse_box(text):
    """'south,west,north,east' -> four Decimals."""
    try:
        s, w, n, e = (Decimal(x) for x in text.split(","))
    except Exception:
        raise ValueError("bbox must be south,west,north,east")
    if not (-90 <= s <= n <= 90 and -180 <= w <= e <= 180):
        raise ValueError("bbox is out of range")
    return s, w, n, e


def _day_start(d):
    return timezone.make_aware(datetime.combine(d, time.min))


def _day_end(d):
    return timezone.make_aware(datetime.combine(d, time.max))


def search(user, q="", type="", category=None, status="", date_from=None, date_to=None,
           landmark=None, box=None, **_ignored):
    """Reports this person may see that match the filters, newest first."""
    qs = (Report.objects.filter(status__in=ACTIVE)
          .filter(Q(is_hidden=False) | Q(owner_id=user.pk))
          .select_related("category", "landmark", "owner"))
    if type in (Report.Type.LOST, Report.Type.FOUND):
        qs = qs.filter(report_type=type)
    if category:
        qs = qs.filter(category=category)
    if status in ACTIVE:
        qs = qs.filter(status=status)
    # Dates: the time window it was lost or found overlaps the chosen days
    if date_from:
        qs = qs.filter(event_end__gte=_day_start(date_from))
    if date_to:
        qs = qs.filter(event_start__lte=_day_end(date_to))
    if landmark:
        qs = qs.filter(visibility.near_landmark_q(user, getattr(landmark, "pk", landmark)))
    if box:
        qs = qs.filter(visibility.located_in_box_q(user, *box))
    words = [w for w in (q or "").split() if w][:6]
    for w in words:
        qs = qs.filter(Q(title__icontains=w) | Q(description__icontains=w))
    return qs.order_by("-created_at")

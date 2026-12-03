"""Map data (the part of M1 the map needs).

Sends only what the map on screen needs: open reports inside the visible
box, matching the filters, at most 500, and never more of a location than
the owner allows (FR11). Hidden locations are left out completely.
"""
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.urls import reverse

from reports.models import Report
from reports.services import ACTIVE, visible_location

from .models import CampusBoundary, Landmark

MAX_PINS = 500


class BadBox(ValueError):
    pass


def parse_box(text):
    """'south,west,north,east' -> four Decimals, or BadBox."""
    try:
        s, w, n, e = (Decimal(x) for x in text.split(","))
    except (ValueError, InvalidOperation, AttributeError):
        raise BadBox("bbox must be south,west,north,east")
    if not (-90 <= s <= n <= 90 and -180 <= w <= e <= 180):
        raise BadBox("bbox is out of range")
    return s, w, n, e


def reports_for_map(user, box=None, report_type=None, category_id=None):
    qs = (Report.objects.filter(status__in=ACTIVE)
          .filter(Q(is_hidden=False) | Q(owner_id=user.pk))
          .select_related("category", "landmark", "owner"))
    if report_type in ("LOST", "FOUND"):
        qs = qs.filter(report_type=report_type)
    if category_id:
        qs = qs.filter(category_id=category_id)
    if box:
        s, w, n, e = box
        # Uses the (latitude, longitude) index. A report shown at its landmark
        # (Landmark only) may sit just outside the box; that's fine at campus size.
        qs = qs.filter(latitude__range=(s, n), longitude__range=(w, e))

    pins = []
    for r in qs.order_by("-created_at")[:MAX_PINS]:
        loc = visible_location(user, r)
        if loc["lat"] is None:
            continue
        pins.append({
            "id": r.pk,
            "type": r.report_type,
            "title": r.title,
            "category": r.category.name,
            "status": r.get_status_display(),
            "lat": float(loc["lat"]),
            "lng": float(loc["lng"]),
            "landmark": loc["landmark"],
            "approximate": loc["lat"] != r.latitude,
            "when": r.event_start.isoformat(),
            "url": reverse("reports:detail", args=[r.pk]),
            "mine": r.owner_id == user.pk,
        })
    return pins


def campus_data():
    return {
        "boundaries": [{"name": b.name, "points": b.points}
                       for b in CampusBoundary.objects.all()],
        "landmarks": [{"id": l.pk, "name": l.name, "kind": l.get_kind_display(),
                       "lat": float(l.latitude), "lng": float(l.longitude)}
                      for l in Landmark.objects.order_by("name")],
    }

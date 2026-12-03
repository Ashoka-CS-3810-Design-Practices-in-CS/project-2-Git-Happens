"""Visited path rules (the part of P1 the path editor needs, FR6).

- only the owner of a LOST report can change its path (ER4)
- only while the report is still open (ER8)
- every place must be on campus (ER3)
- places keep their visit order; positions are spaced 1000 apart (A4, DS1)
"""
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from reports.models import Report
from reports.services import EDITABLE, is_owner

from .models import PATH_STEP, Landmark, PathPoint, is_on_campus

MAX_POINTS = 30


class PathError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def can_edit_path(user, report):
    return (is_owner(user, report) and report.report_type == Report.Type.LOST
            and report.status in EDITABLE)


def can_view_path(user, report):
    return is_owner(user, report) or (
        report.report_type == Report.Type.LOST
        and report.path_visibility == Report.PathVisibility.PUBLIC)


def serialize(report):
    return [{"id": p.pk, "step": i + 1, "lat": float(p.latitude), "lng": float(p.longitude),
             "landmark": p.landmark.name if p.landmark else None}
            for i, p in enumerate(report.path_points.select_related("landmark")
                                  .order_by("position"))]


def _locked_report(user, report):
    report = Report.objects.select_for_update().get(pk=report.pk)
    if not is_owner(user, report):
        raise PathError("ER4", "Only the person who lost this item can change its path.")
    if report.report_type != Report.Type.LOST:
        raise PathError("ER8", "Only lost reports have visited places.")
    if report.status not in EDITABLE:
        raise PathError("ER8", "This report is no longer open, so its path can't change.")
    return report


def _check_spot(lat, lng):
    if not is_on_campus(lat, lng):
        raise PathError("ER3", "That spot is outside campus. Please pick a place on campus.")


def _touched(report):
    report.last_activity_at = timezone.now()
    report.save(update_fields=["last_activity_at"])
    # Matching (X3) will be re-run here once it exists (FR6).


def _round(x):
    return round(float(x), 6)


@transaction.atomic
def add_point(user, report, lat=None, lng=None, landmark_id=None):
    report = _locked_report(user, report)
    landmark = None
    if landmark_id:
        landmark = Landmark.objects.filter(pk=landmark_id).first()
        if not landmark:
            raise PathError("BAD", "That place wasn't found.")
        if lat is None or lng is None:
            lat, lng = landmark.latitude, landmark.longitude
    if lat is None or lng is None:
        raise PathError("BAD", "Click the map or choose a place.")
    _check_spot(lat, lng)
    if report.path_points.count() >= MAX_POINTS:
        raise PathError("BAD", f"A path can have at most {MAX_POINTS} places.")
    last = report.path_points.aggregate(m=Max("position"))["m"] or 0
    PathPoint.objects.create(report=report, position=last + PATH_STEP,
                             latitude=_round(lat), longitude=_round(lng), landmark=landmark)
    _touched(report)
    return report


@transaction.atomic
def move_point(user, report, point_id, lat, lng):
    report = _locked_report(user, report)
    point = report.path_points.filter(pk=point_id).first()
    if not point:
        raise PathError("BAD", "That place is no longer on the path.")
    _check_spot(lat, lng)
    point.latitude, point.longitude = _round(lat), _round(lng)
    point.landmark = None  # it was moved away from the named place
    point.save(update_fields=["latitude", "longitude", "landmark"])
    _touched(report)
    return report


@transaction.atomic
def remove_point(user, report, point_id):
    report = _locked_report(user, report)
    report.path_points.filter(pk=point_id).delete()
    _touched(report)
    return report


@transaction.atomic
def reorder(user, report, ordered_ids):
    """Put the places in the given order (a list of all their ids)."""
    report = _locked_report(user, report)
    points = {p.pk: p for p in report.path_points.all()}
    try:
        ordered_ids = [int(i) for i in ordered_ids]
    except (TypeError, ValueError):
        raise PathError("BAD", "The new order wasn't understood.")
    if sorted(ordered_ids) != sorted(points):
        raise PathError("BAD", "The path changed while you were editing. Please reload.")
    # Two steps so no two places ever share a position (unique rule)
    offset = (len(points) + 1) * PATH_STEP * 10
    for i, pid in enumerate(ordered_ids):
        PathPoint.objects.filter(pk=pid).update(position=offset + (i + 1) * PATH_STEP)
    for i, pid in enumerate(ordered_ids):
        PathPoint.objects.filter(pk=pid).update(position=(i + 1) * PATH_STEP)
    _touched(report)
    return report

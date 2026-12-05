"""Run matching for one report (X3, A1 steps A and E).

    request_matching(report)   (reports.services) marks the report and, once
          |                     the save is committed, calls run_safely
          v
    run_safely(id)  ->  run_matching(id)
                          A. candidates: opposite type, same category,
                             still open, not mine, not hidden, time and
                             place close enough (indexed query)
                          B-D. score each (scoring.py), keep the top 5
                          E. save the suggestions, move reports to
                             MATCH_PENDING, clear the mark - all in one go

If anything fails, nothing from that run is saved, the error is logged and
the report stays marked; `python manage.py retry_matching` (every 15
minutes on the live site) runs it again (ER5). The report itself is never
lost or blocked by a matching failure.
"""
import logging
import math
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q

from reports.models import Report
from reports.services import EDITABLE

from . import scoring
from .models import MatchSuggestion
from .services import mark_pending

log = logging.getLogger(__name__)
S = Report.Status
M = MatchSuggestion.Status

M_PER_DEG_LAT = 111_320.0


def _side(report, path=()):
    return scoring.Side(
        id=report.pk, lat=float(report.latitude), lng=float(report.longitude),
        words=scoring.keywords(report.title, report.description),
        start=report.event_start, end=report.event_end, path=tuple(path))


def _path_of(report):
    if report.report_type != Report.Type.LOST:
        return ()
    # .all() uses the prefetched places when candidates() loaded them
    points = sorted(report.path_points.all(), key=lambda p: p.position)
    return tuple((float(p.latitude), float(p.longitude)) for p in points)


def _box(points, metres=scoring.DISTANCE_LIMIT_M):
    """South, west, north, east around some points, widened by `metres`."""
    lats = [p[0] for p in points]
    lngs = [p[1] for p in points]
    dlat = metres / M_PER_DEG_LAT
    dlng = metres / (M_PER_DEG_LAT * max(0.01, math.cos(math.radians(sum(lats) / len(lats)))))
    return (Decimal(str(round(min(lats) - dlat, 6))), Decimal(str(round(min(lngs) - dlng, 6))),
            Decimal(str(round(max(lats) + dlat, 6))), Decimal(str(round(max(lngs) + dlng, 6))))


def candidates(report, path=()):
    """Step A: only pairs worth scoring, found with the indexes (A3)."""
    tolerance = scoring.TIME_TOLERANCE_DAYS
    from datetime import timedelta
    t = timedelta(days=tolerance)
    qs = (Report.objects.filter(category_id=report.category_id, status__in=EDITABLE,
                                is_hidden=False)
          .exclude(owner_id=report.owner_id)
          .exclude(pk=report.pk))
    if report.report_type == Report.Type.LOST:
        # it can't have been found long before it was lost
        qs = qs.filter(report_type=Report.Type.FOUND, event_end__gte=report.event_start - t)
        s, w, n, e = _box([(float(report.latitude), float(report.longitude)), *path])
        qs = qs.filter(latitude__range=(s, n), longitude__range=(w, e))
    else:
        qs = qs.filter(report_type=Report.Type.LOST, event_start__lte=report.event_end + t)
        s, w, n, e = _box([(float(report.latitude), float(report.longitude))])
        near_pin = Q(latitude__range=(s, n), longitude__range=(w, e))
        near_path = Q(path_points__latitude__range=(s, n),
                      path_points__longitude__range=(w, e))
        qs = qs.filter(near_pin | near_path).distinct().prefetch_related("path_points")
    return qs.select_related("category")


def find_matches(report):
    """Steps A-D: [(breakdown, other report)] best first, at most 5."""
    is_lost = report.report_type == Report.Type.LOST
    my_path = _path_of(report)
    me = _side(report, my_path)
    scored = []
    for other in candidates(report, my_path):
        them = _side(other, () if is_lost else _path_of(other))
        lost, found = (me, them) if is_lost else (them, me)
        b = scoring.score_pair(lost, found)
        scored.append((b.score, other.pk, (b, other)))
    return [item for _score, _id, item in scoring.top_k(scored)]


@transaction.atomic
def run_matching(report_id):
    """Find and save the best matches for one report. Returns how many are new."""
    report = Report.objects.select_for_update().filter(pk=report_id).first()
    if report is None:
        return 0
    if report.status not in EDITABLE or report.is_hidden:
        Report.objects.filter(pk=report.pk).update(needs_matching=False)
        return 0

    created = 0
    touched = []
    for b, other in find_matches(report):
        lost, found = (report, other) if report.report_type == Report.Type.LOST else (other, report)
        fields = {"score": Decimal(str(round(b.score, 3))), "reasons": scoring.reasons(b)}
        existing = MatchSuggestion.objects.filter(lost_report=lost, found_report=found).first()
        if existing:
            # Re-scored after an edit. A crossed-out, accepted or flagged
            # pair is never changed or suggested again.
            if existing.status == M.SUGGESTED and existing.source == MatchSuggestion.Source.SYSTEM:
                MatchSuggestion.objects.filter(pk=existing.pk).update(**fields)
            continue
        try:
            with transaction.atomic():
                MatchSuggestion.objects.create(lost_report=lost, found_report=found,
                                               source=MatchSuggestion.Source.SYSTEM, **fields)
        except IntegrityError:
            continue   # another run saved the same pair a moment ago
        created += 1
        touched.append(other.pk)

    if created:
        mark_pending(report, None, note="Possible match suggested by the app")
        for other in Report.objects.select_for_update().filter(pk__in=touched).order_by("pk"):
            mark_pending(other, None, note="Possible match suggested by the app")
    Report.objects.filter(pk=report.pk).update(needs_matching=False)
    return created


def run_safely(report_id):
    """Run matching, but never let a failure reach the person who saved (ER5)."""
    try:
        return run_matching(report_id)
    except Exception:
        log.exception("Matching failed for report %s; the retry job will run it again", report_id)
        return None


def retry_pending(limit=500):
    """Run matching again for every report still marked. Returns (done, failed)."""
    done = failed = 0
    ids = list(Report.objects.filter(needs_matching=True).order_by("updated_at")
               .values_list("pk", flat=True)[:limit])
    for pk in ids:
        if run_safely(pk) is None:
            failed += 1
        else:
            done += 1
    return done, failed

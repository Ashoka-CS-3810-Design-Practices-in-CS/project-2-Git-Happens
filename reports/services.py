"""Rules for reports (the part of R1 the report pages need).

The pages only collect input and show results; every rule lives here so it
can be tested without a browser:

- only the owner can edit, close or mark a report recovered (ER4)
- a report can only be edited while it is OPEN or MATCH_PENDING (ER8)
- the time it was lost or found cannot be in the future
- the pin must be on campus (ER3)
- every status change is saved in ReportStatusHistory
"""
from django.db import transaction
from django.utils import timezone

from maps.models import is_on_campus
from messaging.models import Conversation

from .models import Report, ReportStatusHistory

S = Report.Status

EDITABLE = {S.OPEN, S.MATCH_PENDING}
ACTIVE = {S.OPEN, S.MATCH_PENDING, S.RECOVERY_IN_PROGRESS}
FINISHED = {S.RECOVERED, S.CLOSED, S.EXPIRED}


class ReportError(Exception):
    """A rule was broken. `code` says which (ER3, ER4, ER8, TIME)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# who may do what -----------------------------------------------------------

def is_owner(user, report):
    return user.is_authenticated and report.owner_id == user.pk


def can_edit(user, report):
    return is_owner(user, report) and report.status in EDITABLE


def can_close(user, report):
    return is_owner(user, report) and report.status in ACTIVE


def can_mark_recovered(user, report):
    return (is_owner(user, report) and report.report_type == Report.Type.LOST
            and report.status in ACTIVE)


def can_view(user, report):
    """Owners always see their reports; others only see ones still in play.
    A report hidden by a moderator is seen only by its owner and moderators."""
    from accounts.services import is_moderator
    if is_owner(user, report) or is_moderator(user):
        return True
    return not report.is_hidden and report.status not in {S.CLOSED, S.EXPIRED}


def visible_location(user, report):
    """What this person may see of the location (FR11).

    Returns a dict with lat/lng (or None) and the landmark name (or None).
    """
    exact = {"lat": report.latitude, "lng": report.longitude,
             "landmark": report.landmark.name if report.landmark else None}
    if is_owner(user, report):
        return exact
    vis = report.location_visibility
    if vis == Report.LocationVisibility.EXACT:
        return exact
    if vis == Report.LocationVisibility.LANDMARK and report.landmark:
        return {"lat": report.landmark.latitude, "lng": report.landmark.longitude,
                "landmark": report.landmark.name}
    return {"lat": None, "lng": None, "landmark": None}


# checks ---------------------------------------------------------------------

def check_fields(data):
    """Rules that apply to both creating and editing."""
    now = timezone.now()
    if data["event_start"] > now or data["event_end"] > now:
        raise ReportError("TIME", "The time can't be in the future.")
    if data["event_start"] > data["event_end"]:
        raise ReportError("TIME", "The start time must be before the end time.")
    if not is_on_campus(data["latitude"], data["longitude"]):
        raise ReportError("ER3", "That spot is outside campus. Please pick a place on campus.")


def _require(ok, code, message):
    if not ok:
        raise ReportError(code, message)


def _set_status(report, new_status, user, note=""):
    old = report.status
    report.status = new_status
    report.last_activity_at = timezone.now()
    report.save(update_fields=["status", "last_activity_at", "updated_at"])
    ReportStatusHistory.objects.create(report=report, from_status=old,
                                       to_status=new_status, changed_by=user, note=note)
    if new_status in FINISHED:
        # Chats about a finished report become read-only (ER7)
        Conversation.objects.filter(report=report).update(status=Conversation.Status.READ_ONLY)


# actions --------------------------------------------------------------------

FIELDS = ["report_type", "title", "description", "category", "event_start", "event_end",
          "latitude", "longitude", "landmark", "held_at",
          "location_visibility", "path_visibility"]


@transaction.atomic
def create_report(user, data):
    check_fields(data)
    report = Report.objects.create(owner=user, **{f: data[f] for f in FIELDS if f in data})
    ReportStatusHistory.objects.create(report=report, to_status=S.OPEN, changed_by=user,
                                       note="Report created")
    # Matching (X3) will be started here once it exists.
    return report


@transaction.atomic
def edit_report(user, report, data):
    report = Report.objects.select_for_update().get(pk=report.pk)
    _require(is_owner(user, report), "ER4", "Only the person who posted this can change it.")
    _require(report.status in EDITABLE, "ER8",
             "This report can't be edited any more because it is "
             f"{report.get_status_display().lower()}.")
    check_fields(data)
    for f in FIELDS:
        if f in data and f != "report_type":   # lost/found can't be switched later
            setattr(report, f, data[f])
    report.last_activity_at = timezone.now()
    report.save()
    return report


@transaction.atomic
def close_report(user, report):
    report = Report.objects.select_for_update().get(pk=report.pk)
    _require(is_owner(user, report), "ER4", "Only the person who posted this can close it.")
    _require(report.status in ACTIVE, "ER8", "This report is already finished.")
    _set_status(report, S.CLOSED, user, note="Closed by owner")
    return report


@transaction.atomic
def mark_recovered(user, report):
    """The owner got the item back themselves. (The two-person handover is L3.)"""
    report = Report.objects.select_for_update().get(pk=report.pk)
    _require(is_owner(user, report), "ER4", "Only the person who lost this can mark it recovered.")
    _require(report.report_type == Report.Type.LOST, "ER8",
             "Only lost reports can be marked recovered. Close a found report instead.")
    _require(report.status in ACTIVE, "ER8", "This report is already finished.")
    _set_status(report, S.RECOVERED, user, note="Marked recovered by owner")
    return report


def change_status(report, new_status, user, note=""):
    """Public name for other apps (matching, recovery) to change a status with history."""
    _set_status(report, new_status, user, note)

"""Rules for reports (R1, L1).

The pages only collect input and show results; every rule lives here so it
can be tested without a browser:

- only the owner can edit, close, reopen or mark a report recovered (ER4)
- a report can only be edited while it is OPEN or MATCH_PENDING (ER8)
- the time it was lost or found cannot be in the future
- the pin must be on campus (ER3)
- a status can only move along the arrows of the A4 state diagram (L1, ER8);
  every change is saved in ReportStatusHistory
- when a report finishes, its open matches are withdrawn and its chats
  become read-only (ER7)
- matching runs right after a report is saved or changed (X3)
"""
from django.db import transaction
from django.utils import timezone

from config.errors import AppError
from maps.models import is_on_campus
from messaging.models import Conversation

from . import visibility
from .models import Report, ReportStatusHistory

S = Report.Status

EDITABLE = {S.OPEN, S.MATCH_PENDING}
ACTIVE = {S.OPEN, S.MATCH_PENDING, S.RECOVERY_IN_PROGRESS}
FINISHED = {S.RECOVERED, S.CLOSED, S.EXPIRED}

# The arrows of the report state diagram (A4 8.1 Q9, A5 7.4). Anything else
# is refused with ER8. OPEN -> RECOVERY_IN_PROGRESS is there because a found
# report can be accepted straight from OPEN when the owner flagged it.
ALLOWED_MOVES = {
    S.OPEN: {S.MATCH_PENDING, S.RECOVERY_IN_PROGRESS, S.RECOVERED, S.CLOSED, S.EXPIRED},
    S.MATCH_PENDING: {S.OPEN, S.RECOVERY_IN_PROGRESS, S.RECOVERED, S.CLOSED, S.EXPIRED},
    S.RECOVERY_IN_PROGRESS: {S.OPEN, S.RECOVERED, S.CLOSED},
    S.EXPIRED: {S.OPEN},
    S.RECOVERED: set(),
    S.CLOSED: set(),
}


class ReportError(AppError):
    """A rule was broken. `code` says which (ER3, ER4, ER8, TIME)."""


def can_move(old, new):
    return new in ALLOWED_MOVES.get(old, set())


# who may do what -----------------------------------------------------------

def is_owner(user, report):
    return user.is_authenticated and report.owner_id == user.pk


def can_edit(user, report):
    return is_owner(user, report) and report.status in EDITABLE


def can_close(user, report):
    return is_owner(user, report) and report.status in ACTIVE


def can_mark_recovered(user, report):
    """The owner got it back without the app (OPEN or MATCH_PENDING only).
    During a handover the recovery buttons are used instead (L3)."""
    return (is_owner(user, report) and report.report_type == Report.Type.LOST
            and report.status in EDITABLE)


def can_reopen(user, report):
    return is_owner(user, report) and report.status == S.EXPIRED


# Privacy lives in one place (V1); these names stay for the existing pages.
can_view = visibility.can_see_report
visible_location = visibility.location_for


# checks ---------------------------------------------------------------------

def check_fields(data):
    """Rules that apply to both creating and editing."""
    now = timezone.now()
    if data["event_start"] > now or data["event_end"] > now:
        raise ReportError("TIME", "The time can't be in the future.")
    data.setdefault("event_end", data["event_start"])
    if data["event_start"] > data["event_end"]:
        raise ReportError("TIME", "The start time must be before the end time.")
    if not is_on_campus(data["latitude"], data["longitude"]):
        raise ReportError("ER3", "That spot is outside campus. Please pick a place on campus.")


def _require(ok, code, message):
    if not ok:
        raise ReportError(code, message)


def _set_status(report, new_status, user, note=""):
    old = report.status
    if not can_move(old, new_status):
        raise ReportError("ER8", "This report has changed, so that can't be done now. "
                                 "Please reload the page.")
    report.status = new_status
    report.last_activity_at = timezone.now()
    report.save(update_fields=["status", "last_activity_at", "updated_at"])
    ReportStatusHistory.objects.create(report=report, from_status=old,
                                       to_status=new_status, changed_by=user, note=note)
    if new_status in FINISHED:
        # Chats about a finished report become read-only (ER7)
        Conversation.objects.filter(report=report).update(status=Conversation.Status.READ_ONLY)
        # Open suggestions for it can't go anywhere now
        from matching.services import withdraw_open_matches
        withdraw_open_matches(report, user)


def request_matching(report):
    """Mark the report for matching and run it once this save is committed (X3).

    The mark is saved with the report, so if matching fails (ER5) or the
    server stops first, the retry job still finds it.
    """
    Report.objects.filter(pk=report.pk).update(needs_matching=True)
    from matching.runner import run_safely
    transaction.on_commit(lambda: run_safely(report.pk))


# actions --------------------------------------------------------------------

FIELDS = ["report_type", "title", "description", "category", "event_start", "event_end",
          "latitude", "longitude", "landmark", "held_at",
          "location_visibility", "path_visibility"]

# Changing any of these can change the matches (A4, A1 "where used")
MATCH_FIELDS = {"title", "description", "category", "event_start", "event_end",
                "latitude", "longitude", "landmark"}


@transaction.atomic
def create_report(user, data):
    check_fields(data)
    report = Report.objects.create(owner=user, **{f: data[f] for f in FIELDS if f in data})
    ReportStatusHistory.objects.create(report=report, to_status=S.OPEN, changed_by=user,
                                       note="Report created")
    request_matching(report)
    return report


@transaction.atomic
def edit_report(user, report, data):
    report = Report.objects.select_for_update().get(pk=report.pk)
    _require(is_owner(user, report), "ER4", "Only the person who posted this can change it.")
    _require(report.status in EDITABLE, "ER8",
             "This report can't be edited any more because it is "
             f"{report.get_status_display().lower()}.")
    check_fields(data)
    changed = False
    for f in FIELDS:
        if f in data and f != "report_type":   # lost/found can't be switched later
            if f in MATCH_FIELDS and getattr(report, f) != data[f]:
                changed = True
            setattr(report, f, data[f])
    report.last_activity_at = timezone.now()
    report.save()
    if changed:
        request_matching(report)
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
    """The owner got the item back.

    While a match is accepted (RECOVERY_IN_PROGRESS) this is the owner's half
    of the handover, and the finder confirms the other half (L3). Otherwise
    the owner found it without the app, and the report is RECOVERED at once.
    """
    report = Report.objects.select_for_update().get(pk=report.pk)
    _require(is_owner(user, report), "ER4", "Only the person who lost this can mark it recovered.")
    _require(report.report_type == Report.Type.LOST, "ER8",
             "Only lost reports can be marked recovered. Close a found report instead.")
    _require(report.status in ACTIVE, "ER8", "This report is already finished.")
    if report.status == S.RECOVERY_IN_PROGRESS:
        from recovery import services as recovery
        recovery.owner_confirms(user, report.pk)
        report.refresh_from_db()
        return report
    from recovery.models import RecoveryRecord
    _set_status(report, S.RECOVERED, user, note="Marked recovered by owner")
    now = timezone.now()
    RecoveryRecord.objects.get_or_create(
        lost_report=report,
        defaults={"owner_confirmed_at": now, "finder_confirmed_at": now,
                  "handover_place": "Recovered without the app"})
    return report


@transaction.atomic
def reopen_report(user, report):
    """EXPIRED -> OPEN: the owner is still looking (A4 state diagram)."""
    report = Report.objects.select_for_update().get(pk=report.pk)
    _require(is_owner(user, report), "ER4", "Only the person who posted this can reopen it.")
    _require(report.status == S.EXPIRED, "ER8", "Only expired reports can be reopened.")
    _set_status(report, S.OPEN, user, note="Reopened by owner")
    # "Contact reporter" chats open again; chats of withdrawn matches stay closed
    Conversation.objects.filter(report=report, match__isnull=True).update(
        status=Conversation.Status.OPEN)
    request_matching(report)
    return report


def change_status(report, new_status, user, note=""):
    """Public name for other apps (matching, recovery) to change a status with history."""
    _set_status(report, new_status, user, note)

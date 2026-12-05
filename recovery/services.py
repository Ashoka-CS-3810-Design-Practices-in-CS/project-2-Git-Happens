"""The handover of a lost item (L3, FR10, UC4).

After the owner accepts a match, both reports are RECOVERY_IN_PROGRESS.

- the owner taps "I got it back" and the finder taps "I handed it over",
  in either order; the first tap starts a RecoveryRecord
- when both have confirmed, the match is CONFIRMED and both reports are
  RECOVERED; their chat becomes read-only
- either person can cancel before that ("It wasn't the right item"): the
  match is WITHDRAWN, both reports go back to OPEN and that chat closes
- two people acting at once: the reports are locked, so the first action
  wins and the second gets "this has changed" (ER8)
"""
from django.db import transaction
from django.utils import timezone

from config.errors import AppError
from matching.models import MatchSuggestion
from matching.services import lock_pair, mark_pending, set_match_status, waiting_count
from messaging.models import Conversation
from reports.models import Report
from reports.services import change_status

from .models import RecoveryRecord

S = Report.Status
M = MatchSuggestion.Status


class RecoveryError(AppError):
    pass


def handover_for(report):
    """The accepted match a report is in the middle of, or None."""
    if report.status != S.RECOVERY_IN_PROGRESS:
        return None
    field = "lost_report" if report.report_type == Report.Type.LOST else "found_report"
    return (MatchSuggestion.objects.filter(**{field: report}, status=M.ACCEPTED)
            .select_related("lost_report__owner", "found_report__owner").first())


def panel_for(user, report):
    """What the report page shows about the handover for this person, or None."""
    match = handover_for(report)
    if match is None or not user.is_authenticated:
        return None
    is_owner = match.lost_report.owner_id == user.pk
    is_finder = match.found_report.owner_id == user.pk
    if not (is_owner or is_finder):
        return None
    record = RecoveryRecord.objects.filter(lost_report_id=match.lost_report_id).first()
    owner_done = bool(record and record.owner_confirmed_at)
    finder_done = bool(record and record.finder_confirmed_at)
    return {
        "match": match, "is_owner": is_owner, "is_finder": is_finder,
        "owner_done": owner_done, "finder_done": finder_done,
        "i_confirmed": owner_done if is_owner else finder_done,
        "chat": Conversation.objects.filter(match=match).first(),
    }


def _locked_handover(user, report_id):
    report = Report.objects.filter(pk=report_id).first()
    match = handover_for(report) if report else None
    if match is None:
        raise RecoveryError("ER8", "There is no handover in progress for this report any more. "
                                   "Please reload the page.")
    match, lost, found = lock_pair(match.pk)
    if match.status != M.ACCEPTED or S.RECOVERY_IN_PROGRESS not in (lost.status, found.status):
        raise RecoveryError("ER8", "This handover has already changed. Please reload the page.")
    if user.pk not in (lost.owner_id, found.owner_id):
        raise RecoveryError("ER4", "Only the owner and the finder can do this.")
    record, _ = RecoveryRecord.objects.select_for_update().get_or_create(
        lost_report=lost, defaults={"found_report": found, "match": match})
    return match, lost, found, record


def _finish_if_both(user, match, lost, found, record):
    if not record.is_complete:
        return False
    set_match_status(match, M.CONFIRMED)
    for r in (lost, found):
        change_status(r, S.RECOVERED, user, note="Handover confirmed by owner and finder")
    return True


@transaction.atomic
def owner_confirms(user, report_id):
    """ "I got it back" (owner of the lost item). Returns True when finished."""
    match, lost, found, record = _locked_handover(user, report_id)
    if user.pk != lost.owner_id:
        raise RecoveryError("ER4", "Only the person who lost the item can say they got it back.")
    if not record.owner_confirmed_at:
        record.owner_confirmed_at = timezone.now()
        record.save(update_fields=["owner_confirmed_at"])
    return _finish_if_both(user, match, lost, found, record)


@transaction.atomic
def finder_confirms(user, report_id, handover_place=""):
    """ "I handed it over" (the finder). Returns True when finished."""
    match, lost, found, record = _locked_handover(user, report_id)
    if user.pk != found.owner_id:
        raise RecoveryError("ER4", "Only the person who found the item can confirm the handover.")
    if not record.finder_confirmed_at:
        record.finder_confirmed_at = timezone.now()
        if handover_place:
            record.handover_place = handover_place.strip()[:200]
        record.save(update_fields=["finder_confirmed_at", "handover_place"])
    return _finish_if_both(user, match, lost, found, record)


@transaction.atomic
def cancel(user, report_id):
    """Either person: it wasn't the right item, or the handover is off."""
    match, lost, found, record = _locked_handover(user, report_id)
    set_match_status(match, M.WITHDRAWN)
    record.delete()   # one record per lost report; a later handover starts fresh
    Conversation.objects.filter(match=match).update(status=Conversation.Status.READ_ONLY)
    who = "owner" if user.pk == lost.owner_id else "finder"
    for r in (lost, found):
        change_status(r, S.OPEN, user, note=f"Handover cancelled by the {who}")
        if waiting_count(r):
            mark_pending(r, user, note="Other suggestions are still waiting")
    return match

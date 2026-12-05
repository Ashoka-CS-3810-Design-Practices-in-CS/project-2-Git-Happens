"""Match rules (FR7, FR8, L1, L2, X4).

- the owner of the LOST report reviews suggestions: tick (accept) or cross (reject)
- accepting moves both reports to RECOVERY_IN_PROGRESS and opens a chat, all
  in one go; if either report has moved on already, nothing changes (ER8)
- a crossed-out suggestion is not shown again
- anyone with an open FOUND report can say "This may be your item" (FR7);
  the same pair can only be suggested once (ER6)
- a match only moves along the arrows of its state diagram (L1):
  SUGGESTED -> ACCEPTED / REJECTED / WITHDRAWN, ACCEPTED -> CONFIRMED / WITHDRAWN
- a report is MATCH_PENDING while it has a suggestion waiting, and goes back
  to OPEN when none are left, on both sides of the pair

The automatic scoring is in scoring.py (X1, X2) and runner.py (X3).
"""
from decimal import Decimal

from django.db import IntegrityError, transaction

from config.errors import AppError
from messaging.models import Conversation, ConversationParticipant
from reports.models import Report
from reports.services import EDITABLE, change_status

from .models import MatchSuggestion

MAX_SHOWN = 5
S = Report.Status
M = MatchSuggestion.Status

ALLOWED_MOVES = {
    M.SUGGESTED: {M.ACCEPTED, M.REJECTED, M.WITHDRAWN},
    M.ACCEPTED: {M.CONFIRMED, M.WITHDRAWN},
    M.REJECTED: set(),
    M.CONFIRMED: set(),
    M.WITHDRAWN: set(),
}


class MatchError(AppError):
    pass


def set_match_status(match, new_status):
    if new_status not in ALLOWED_MOVES.get(match.status, set()):
        raise MatchError("ER8", "This match is no longer available. Please reload the page.")
    match.status = new_status
    match.save(update_fields=["status", "updated_at"])
    return match


def _side(report):
    return "lost_report" if report.report_type == Report.Type.LOST else "found_report"


def waiting_count(report):
    return MatchSuggestion.objects.filter(**{_side(report): report}, status=M.SUGGESTED).count()


def mark_pending(report, user, note):
    """OPEN -> MATCH_PENDING when a suggestion involving the report appears."""
    if report.status == S.OPEN:
        change_status(report, S.MATCH_PENDING, user, note=note)


def settle(report, user, note="No suggestions left"):
    """MATCH_PENDING -> OPEN once nothing is waiting any more."""
    if report.status == S.MATCH_PENDING and not waiting_count(report):
        change_status(report, S.OPEN, user, note=note)


def suggestions_for(report):
    """Up to 5 open suggestions for a report, best first."""
    return (MatchSuggestion.objects.filter(**{_side(report): report}, status=M.SUGGESTED,
                                           lost_report__is_hidden=False,
                                           found_report__is_hidden=False)
            .select_related("lost_report__category", "found_report__category",
                            "lost_report__landmark", "found_report__landmark")
            .order_by("-score", "-created_at")[:MAX_SHOWN])


def accepted_for(report):
    return (MatchSuggestion.objects.filter(**{_side(report): report}, status=M.ACCEPTED)
            .select_related("lost_report", "found_report").first())


def can_review(user, match):
    return user.is_authenticated and match.lost_report.owner_id == user.pk


def lock_pair(match_id):
    """Lock a match and both its reports, always in the same order, so two
    people acting at once are handled one after the other (first wins, ER8)."""
    match = MatchSuggestion.objects.select_for_update().get(pk=match_id)
    ids = sorted([match.lost_report_id, match.found_report_id])
    reports = {r.pk: r for r in Report.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    return match, reports[match.lost_report_id], reports[match.found_report_id]


_lock = lock_pair   # older name


@transaction.atomic
def accept(user, match_id):
    match, lost, found = lock_pair(match_id)
    if lost.owner_id != user.pk:
        raise MatchError("ER4", "Only the person who lost the item can accept a match.")
    if match.status != M.SUGGESTED:
        raise MatchError("ER8", "This suggestion has already been answered.")
    if lost.status not in EDITABLE or found.status not in EDITABLE:
        raise MatchError("ER8", "One of these reports has moved on, so this match can't be accepted.")
    set_match_status(match, M.ACCEPTED)
    for r in (lost, found):
        change_status(r, S.RECOVERY_IN_PROGRESS, user, note=f"Match {match.pk} accepted")
    chat = Conversation.objects.create(report=lost, match=match)
    for person in {lost.owner, found.owner}:
        ConversationParticipant.objects.create(conversation=chat, user=person)
    return match, chat


@transaction.atomic
def reject(user, match_id):
    match, lost, found = lock_pair(match_id)
    if lost.owner_id != user.pk:
        raise MatchError("ER4", "Only the person who lost the item can turn down a match.")
    if match.status != M.SUGGESTED:
        raise MatchError("ER8", "This suggestion has already been answered.")
    set_match_status(match, M.REJECTED)
    settle(lost, user)
    settle(found, user)
    return match


def open_found_reports(user):
    return Report.objects.filter(owner=user, report_type=Report.Type.FOUND,
                                 status__in=EDITABLE).order_by("-created_at")


@transaction.atomic
def flag_as_possible_match(user, lost_id, found_id):
    """ "This may be your item": a finder links their found report to a lost one (X4)."""
    ids = sorted({int(lost_id), int(found_id)})
    locked = {r.pk: r for r in Report.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    lost, found = locked.get(int(lost_id)), locked.get(int(found_id))
    if lost is None:
        raise Report.DoesNotExist
    if lost.report_type != Report.Type.LOST:
        raise MatchError("BAD", "You can only do this on a lost report.")
    if not found or found.owner_id != user.pk or found.report_type != Report.Type.FOUND:
        raise MatchError("ER4", "Choose one of your own found reports.")
    if lost.owner_id == user.pk:
        raise MatchError("BAD", "This is your own report.")
    if lost.status not in EDITABLE or found.status not in EDITABLE:
        raise MatchError("ER8", "One of these reports is no longer open.")
    try:
        with transaction.atomic():
            match = MatchSuggestion.objects.create(
                lost_report=lost, found_report=found, source=MatchSuggestion.Source.USER,
                suggested_by=user, score=Decimal("0"),
                reasons=["The finder thinks this is your item"])
    except IntegrityError:
        raise MatchError("ER6", "These two reports have already been suggested as a match. "
                                "The owner can see it on their Possible matches page.")
    mark_pending(lost, user, note="Finder said: this may be your item")
    mark_pending(found, user, note="Suggested to the owner of a lost report")
    return match


def withdraw_open_matches(report, user):
    """A report finished (recovered, closed or expired): its waiting and
    accepted matches are withdrawn, and the other report in each pair goes
    back to looking (OPEN) if nothing else is waiting for it.

    Called by reports.services inside the same transaction.
    """
    side = _side(report)
    other_side = "found_report" if side == "lost_report" else "lost_report"
    live = (MatchSuggestion.objects.select_for_update()
            .filter(**{side: report}, status__in=[M.SUGGESTED, M.ACCEPTED]))
    for match in live:
        was_accepted = match.status == M.ACCEPTED
        set_match_status(match, M.WITHDRAWN)
        other = Report.objects.select_for_update().get(pk=getattr(match, other_side + "_id"))
        if was_accepted:
            Conversation.objects.filter(match=match).update(status=Conversation.Status.READ_ONLY)
            if other.status == S.RECOVERY_IN_PROGRESS:
                change_status(other, S.OPEN, user,
                              note="The other report was closed, so the handover was cancelled")
        settle(other, user)
        if other.status == S.OPEN and waiting_count(other):
            mark_pending(other, user, note="Other suggestions are still waiting")

"""Match rules the Possible matches page needs (FR7, FR8).

- the owner of the LOST report reviews suggestions: tick (accept) or cross (reject)
- accepting moves both reports to RECOVERY_IN_PROGRESS and opens a chat, all
  in one go; if either report has moved on already, nothing changes (ER8)
- a crossed-out suggestion is not shown again
- anyone with an open FOUND report can say "This may be your item" (FR7);
  the same pair can only be suggested once (ER6)

The automatic scoring (X2) and running it after a save (X3) are separate.
"""
from decimal import Decimal

from django.db import IntegrityError, transaction

from messaging.models import Conversation, ConversationParticipant
from reports.models import Report
from reports.services import EDITABLE, change_status

from .models import MatchSuggestion

MAX_SHOWN = 5
S = Report.Status
M = MatchSuggestion.Status


class MatchError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def suggestions_for(report):
    """Up to 5 open suggestions for a report, best first."""
    field = "lost_report" if report.report_type == Report.Type.LOST else "found_report"
    return (MatchSuggestion.objects.filter(**{field: report}, status=M.SUGGESTED,
                                           lost_report__is_hidden=False,
                                           found_report__is_hidden=False)
            .select_related("lost_report__category", "found_report__category",
                            "lost_report__landmark", "found_report__landmark")
            .order_by("-score", "-created_at")[:MAX_SHOWN])


def accepted_for(report):
    field = "lost_report" if report.report_type == Report.Type.LOST else "found_report"
    return (MatchSuggestion.objects.filter(**{field: report}, status=M.ACCEPTED)
            .select_related("lost_report", "found_report").first())


def can_review(user, match):
    return user.is_authenticated and match.lost_report.owner_id == user.pk


def _lock(match_id):
    match = MatchSuggestion.objects.select_for_update().get(pk=match_id)
    # lock both reports in a fixed order so two people acting at once can't clash
    ids = sorted([match.lost_report_id, match.found_report_id])
    reports = {r.pk: r for r in Report.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    return match, reports[match.lost_report_id], reports[match.found_report_id]


@transaction.atomic
def accept(user, match_id):
    match, lost, found = _lock(match_id)
    if lost.owner_id != user.pk:
        raise MatchError("ER4", "Only the person who lost the item can accept a match.")
    if match.status != M.SUGGESTED:
        raise MatchError("ER8", "This suggestion has already been answered.")
    if lost.status not in EDITABLE or found.status not in EDITABLE:
        raise MatchError("ER8", "One of these reports has moved on, so this match can't be accepted.")
    match.status = M.ACCEPTED
    match.save(update_fields=["status", "updated_at"])
    for r in (lost, found):
        change_status(r, S.RECOVERY_IN_PROGRESS, user, note=f"Match {match.pk} accepted")
    chat = Conversation.objects.create(report=lost, match=match)
    for person in {lost.owner, found.owner}:
        ConversationParticipant.objects.create(conversation=chat, user=person)
    return match, chat


@transaction.atomic
def reject(user, match_id):
    match, lost, _found = _lock(match_id)
    if lost.owner_id != user.pk:
        raise MatchError("ER4", "Only the person who lost the item can turn down a match.")
    if match.status != M.SUGGESTED:
        raise MatchError("ER8", "This suggestion has already been answered.")
    match.status = M.REJECTED
    match.save(update_fields=["status", "updated_at"])
    still_waiting = MatchSuggestion.objects.filter(lost_report=lost, status=M.SUGGESTED).exists()
    if lost.status == S.MATCH_PENDING and not still_waiting:
        change_status(lost, S.OPEN, user, note="No suggestions left")
    return match


def open_found_reports(user):
    return Report.objects.filter(owner=user, report_type=Report.Type.FOUND,
                                 status__in=EDITABLE).order_by("-created_at")


@transaction.atomic
def flag_as_possible_match(user, lost_id, found_id):
    """ "This may be your item": a finder links their found report to a lost one."""
    lost = Report.objects.select_for_update().get(pk=lost_id)
    found = Report.objects.select_for_update().filter(pk=found_id).first()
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
        raise MatchError("ER6", "These two reports have already been suggested as a match.")
    if lost.status == S.OPEN:
        change_status(lost, S.MATCH_PENDING, user, note="Finder said: this may be your item")
    return match

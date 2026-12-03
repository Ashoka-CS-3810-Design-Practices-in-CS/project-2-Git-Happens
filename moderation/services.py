"""Flags and moderation (MO1, MO2, FR12).

- anyone logged in can flag a report or a chat message they can see
- the same person can't flag the same thing twice while it waits
- moderators keep, hide or remove it, with a reason; every decision is saved
  on the flag, and the person who posted it is told by email
- removing a report also closes it (CLOSED) and takes it off the map
"""
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from accounts.services import is_moderator
from messaging.services import is_participant
from reports.models import Report
from reports.services import ACTIVE, can_view, change_status

from .models import Flag

F = Flag.Status


class ModerationError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _already(user, **target):
    return Flag.objects.filter(reporter=user, status=F.PENDING, **target).exists()


def flag_report(user, report, reason, details=""):
    if not can_view(user, report):
        raise ModerationError("ER4", "You can't see this report.")
    if report.owner_id == user.pk:
        raise ModerationError("BAD", "You can't flag your own report. Edit or close it instead.")
    if _already(user, report=report):
        raise ModerationError("DUP", "You've already flagged this. A moderator will look at it.")
    return Flag.objects.create(reporter=user, report=report, reason=reason, details=details)


def flag_message(user, message, reason, details=""):
    if not is_participant(user, message.conversation):
        raise ModerationError("ER4", "You can only flag messages in your own chats.")
    if message.sender_id == user.pk:
        raise ModerationError("BAD", "You can't flag your own message.")
    if _already(user, message=message):
        raise ModerationError("DUP", "You've already flagged this. A moderator will look at it.")
    return Flag.objects.create(reporter=user, message=message, reason=reason, details=details)


def queue():
    """Waiting flags, oldest first (the moderator queue)."""
    return (Flag.objects.filter(status=F.PENDING)
            .select_related("reporter", "report__owner", "message__sender",
                            "message__conversation__report")
            .order_by("created_at"))


def recent_decisions(limit=20):
    return (Flag.objects.exclude(status=F.PENDING)
            .select_related("reviewed_by", "report", "message")
            .order_by("-reviewed_at")[:limit])


def _tell_poster(flag, decision, reason):
    if decision == F.KEPT:
        return
    if flag.report_id:
        who, what = flag.report.owner, f'your report "{flag.report.title}"'
    else:
        who, what = flag.message.sender, "one of your chat messages"
    action = "hidden" if decision == F.HIDDEN else "removed"
    send_mail(f"A moderator {action} {what}",
              f"Hi {who.first_name or 'there'},\n\nA moderator {action} {what} on Ashoka Lost "
              f"and Found.\n\nReason: {reason}\n\nIf you think this is a mistake, reply to the "
              f"campus lost and found team.\n",
              settings.DEFAULT_FROM_EMAIL, [who.email], fail_silently=True)


@transaction.atomic
def decide(moderator, flag_id, decision, reason):
    if not is_moderator(moderator):
        raise ModerationError("ER4", "Only moderators can do this.")
    reason = (reason or "").strip()
    if decision not in (F.KEPT, F.HIDDEN, F.REMOVED):
        raise ModerationError("BAD", "Choose keep, hide or remove.")
    if decision != F.KEPT and not reason:
        raise ModerationError("BAD", "Please give a reason. The person who posted it will see it.")
    flag = Flag.objects.select_for_update().get(pk=flag_id)
    if flag.status != F.PENDING:
        raise ModerationError("ER8", "Another moderator has already dealt with this flag.")

    if flag.report_id:
        target = Report.objects.select_for_update().get(pk=flag.report_id)
        if decision in (F.HIDDEN, F.REMOVED):
            target.is_hidden = True
            target.save(update_fields=["is_hidden"])
        if decision == F.REMOVED and target.status in ACTIVE:
            change_status(target, Report.Status.CLOSED, moderator,
                          note=f"Removed by a moderator: {reason}"[:200])
        same_target = Flag.objects.filter(report=target, status=F.PENDING)
    else:
        target = flag.message
        if decision in (F.HIDDEN, F.REMOVED):
            target.is_hidden = True
            target.save(update_fields=["is_hidden"])
        same_target = Flag.objects.filter(message=target, status=F.PENDING)

    # One decision answers every waiting flag on the same thing
    same_target.update(status=decision, reviewed_by=moderator,
                       decision_reason=reason, reviewed_at=timezone.now())
    flag.refresh_from_db()
    _tell_poster(flag, decision, reason)
    return flag

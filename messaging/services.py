"""Chat rules (the part of C1 the chat page needs, FR9, ER7).

- only the two people in a chat can read it or write in it
- either person can start a chat about an open report ("Contact reporter")
- a chat becomes read-only once its report is recovered, closed or expired
- people are shown by their display name only; email and phone never appear
"""
from django.db import transaction
from django.utils import timezone

from reports.models import Report
from reports.services import ACTIVE, FINISHED

from .models import Conversation, ConversationParticipant, Message

MAX_LENGTH = 2000


class ChatError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def display_name(user):
    """What other people see. Never the email address."""
    return user.first_name or "Member"


def is_participant(user, chat):
    return user.is_authenticated and chat.memberships.filter(user=user).exists()


def is_read_only(chat):
    return chat.status == Conversation.Status.READ_ONLY or chat.report.status in FINISHED


def other_person(user, chat):
    m = chat.memberships.exclude(user=user).select_related("user").first()
    return m.user if m else None


def chats_for(user):
    return (Conversation.objects.filter(memberships__user=user)
            .select_related("report").prefetch_related("memberships__user")
            .order_by("-created_at").distinct())


@transaction.atomic
def start_chat(user, report):
    """Open (or reuse) the chat between this person and the report's owner."""
    report = Report.objects.select_for_update().get(pk=report.pk)
    if report.owner_id == user.pk:
        raise ChatError("BAD", "This is your own report.")
    if report.status not in ACTIVE:
        raise ChatError("ER7", "This report is finished, so new chats can't be started.")
    existing = (Conversation.objects.filter(report=report, memberships__user=user)
                .filter(memberships__user=report.owner).first())
    if existing:
        return existing
    chat = Conversation.objects.create(report=report)
    for person in (report.owner, user):
        ConversationParticipant.objects.create(conversation=chat, user=person)
    return chat


def send(user, chat, body):
    body = (body or "").strip()
    if not is_participant(user, chat):
        raise ChatError("ER4", "You're not part of this chat.")
    if is_read_only(chat):
        raise ChatError("ER7", "This chat is read-only because the report is finished.")
    if not body:
        raise ChatError("BAD", "Type a message first.")
    if len(body) > MAX_LENGTH:
        raise ChatError("BAD", f"Messages can be at most {MAX_LENGTH} characters.")
    return Message.objects.create(conversation=chat, sender=user, body=body)


def messages_after(chat, after_id=0):
    return (chat.messages.filter(pk__gt=after_id or 0)
            .select_related("sender").order_by("sent_at", "pk"))


def serialize(user, message):
    body = "This message was hidden by a moderator." if message.is_hidden else message.body
    return {"id": message.pk, "body": body, "mine": message.sender_id == user.pk,
            "hidden": message.is_hidden,
            "sender": display_name(message.sender),
            "sentAt": timezone.localtime(message.sent_at).strftime("%-d %b, %-I:%M %p")}


def mark_read(user, chat):
    chat.memberships.filter(user=user).update(last_read_at=timezone.now())


def unread_count(user, chat):
    m = chat.memberships.filter(user=user).first()
    qs = chat.messages.exclude(sender=user)
    if m and m.last_read_at:
        qs = qs.filter(sent_at__gt=m.last_read_at)
    return qs.count()

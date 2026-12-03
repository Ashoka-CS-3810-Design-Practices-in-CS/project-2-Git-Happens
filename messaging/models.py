from django.conf import settings
from django.db import models


class Conversation(models.Model):
    """A private chat about one report (D7, FR9).

    Only the people in ConversationParticipant can read it. It becomes
    read-only once the report is recovered, closed or expired (ER7).
    """

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        READ_ONLY = "READ_ONLY", "Read-only"

    report = models.ForeignKey("reports.Report", on_delete=models.CASCADE,
                               related_name="conversations")
    match = models.OneToOneField("matching.MatchSuggestion", on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="conversation",
                                 help_text="Set when the chat opened from an accepted match")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL,
                                          through="ConversationParticipant",
                                          related_name="conversations")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Chat {self.pk} about report {self.report_id}"


class ConversationParticipant(models.Model):
    """Who is in a chat. Always exactly two people: owner and finder."""
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE,
                                     related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="chat_memberships")
    joined_at = models.DateTimeField(auto_now_add=True)
    last_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conversation", "user"],
                                    name="participant_once_per_chat"),
        ]

    def __str__(self):
        return f"{self.user} in chat {self.conversation_id}"


class Message(models.Model):
    """One message in a chat. The page asks for new ones every 10 to 15 seconds."""
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE,
                                     related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name="messages_sent")
    body = models.TextField(max_length=2000)
    is_hidden = models.BooleanField(default=False, help_text="Hidden by a moderator (FR12)")
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sent_at"]
        indexes = [
            models.Index(fields=["conversation", "sent_at"]),  # load chat, fetch new ones
        ]

    def __str__(self):
        return f"{self.sender}: {self.body[:40]}"

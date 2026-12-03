from django.conf import settings
from django.db import models
from django.db.models import Q


class Flag(models.Model):
    """Someone says a report or a message is inappropriate (D9, FR12).

    A flag points at exactly one thing: a report OR a message, never both.
    It starts PENDING; a moderator then keeps, hides or removes the item and
    the decision and its reason are saved here.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for a moderator"
        KEPT = "KEPT", "Kept (nothing wrong)"
        HIDDEN = "HIDDEN", "Hidden"
        REMOVED = "REMOVED", "Removed"

    class Reason(models.TextChoices):
        SPAM = "SPAM", "Spam or advertising"
        OFFENSIVE = "OFFENSIVE", "Offensive or abusive"
        FALSE = "FALSE", "False or misleading"
        PERSONAL = "PERSONAL", "Shares personal information"
        OTHER = "OTHER", "Other"

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="flags_raised")
    report = models.ForeignKey("reports.Report", on_delete=models.CASCADE,
                               null=True, blank=True, related_name="flags")
    message = models.ForeignKey("messaging.Message", on_delete=models.CASCADE,
                                null=True, blank=True, related_name="flags")
    reason = models.CharField(max_length=10, choices=Reason.choices)
    details = models.TextField(blank=True, max_length=1000)
    status = models.CharField(max_length=10, choices=Status.choices,
                              default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    # Filled in by the moderator
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="flags_reviewed")
    decision_reason = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            # exactly one target: a report or a message
            models.CheckConstraint(
                condition=(Q(report__isnull=False) & Q(message__isnull=True))
                | (Q(report__isnull=True) & Q(message__isnull=False)),
                name="flag_exactly_one_target",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"]),  # the moderator queue
        ]

    def __str__(self):
        target = f"report {self.report_id}" if self.report_id else f"message {self.message_id}"
        return f"Flag on {target} ({self.status})"

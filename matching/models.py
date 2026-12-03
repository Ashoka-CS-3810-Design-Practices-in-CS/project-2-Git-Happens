from django.conf import settings
from django.db import models
from django.db.models import F, Q


class MatchSuggestion(models.Model):
    """A possible match between one LOST and one FOUND report (D6, FR7, FR8).

    The app makes these after a report is saved (source SYSTEM), or a person
    taps "This may be your item" (source USER). The same pair can only be
    saved once (ER6).
    """

    class Source(models.TextChoices):
        SYSTEM = "SYSTEM", "Suggested by the app"
        USER = "USER", "Flagged by a person"

    class Status(models.TextChoices):
        SUGGESTED = "SUGGESTED", "Suggested"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        CONFIRMED = "CONFIRMED", "Confirmed"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    lost_report = models.ForeignKey("reports.Report", on_delete=models.CASCADE,
                                    related_name="matches_as_lost",
                                    limit_choices_to={"report_type": "LOST"})
    found_report = models.ForeignKey("reports.Report", on_delete=models.CASCADE,
                                     related_name="matches_as_found",
                                     limit_choices_to={"report_type": "FOUND"})
    source = models.CharField(max_length=10, choices=Source.choices,
                              default=Source.SYSTEM)
    suggested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name="match_flags",
                                     help_text="Only for USER suggestions")
    score = models.DecimalField(max_digits=4, decimal_places=3,
                                help_text="0 to 1. User suggestions can be 0")
    reasons = models.JSONField(default=list, blank=True,
                               help_text='Short reasons, e.g. ["Same category", "120 m apart"]')
    status = models.CharField(max_length=10, choices=Status.choices,
                              default=Status.SUGGESTED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["lost_report", "found_report"],
                                    name="match_unique_pair"),
            models.CheckConstraint(condition=~Q(lost_report=F("found_report")),
                                   name="match_two_different_reports"),
            models.CheckConstraint(condition=Q(score__gte=0) & Q(score__lte=1),
                                   name="match_score_between_0_and_1"),
        ]
        indexes = [
            models.Index(fields=["found_report", "status"]),
            models.Index(fields=["lost_report", "status"]),
        ]

    def __str__(self):
        return f"{self.lost_report_id} <-> {self.found_report_id} ({self.score})"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.lost_report_id and self.lost_report.report_type != "LOST":
            raise ValidationError("The first report must be a lost report.")
        if self.found_report_id and self.found_report.report_type != "FOUND":
            raise ValidationError("The second report must be a found report.")

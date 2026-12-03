from django.db import models


class RecoveryRecord(models.Model):
    """The handover of a lost item (D8, FR10).

    The owner taps "I got it back" and the finder confirms. When both have
    confirmed, the lost report becomes RECOVERED. One record per lost report.
    """
    lost_report = models.OneToOneField("reports.Report", on_delete=models.CASCADE,
                                       related_name="recovery",
                                       limit_choices_to={"report_type": "LOST"})
    found_report = models.ForeignKey("reports.Report", on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name="recoveries_as_found",
                                     limit_choices_to={"report_type": "FOUND"})
    match = models.OneToOneField("matching.MatchSuggestion", on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="recovery")
    handover_place = models.CharField(max_length=200, blank=True)
    owner_confirmed_at = models.DateTimeField(null=True, blank=True)
    finder_confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Recovery of report {self.lost_report_id}"

    @property
    def is_complete(self):
        """True once both people have confirmed the handover."""
        return bool(self.owner_confirmed_at and self.finder_confirmed_at)

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Category(models.Model):
    """Fixed list managed by the admin: Electronics, ID cards, Keys, Bags..."""
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name_plural = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Report(models.Model):
    class Type(models.TextChoices):
        LOST = "LOST", "Lost"
        FOUND = "FOUND", "Found"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        MATCH_PENDING = "MATCH_PENDING", "Match pending"
        RECOVERY_IN_PROGRESS = "RECOVERY_IN_PROGRESS", "Recovery in progress"
        RECOVERED = "RECOVERED", "Recovered"
        CLOSED = "CLOSED", "Closed"
        EXPIRED = "EXPIRED", "Expired"

    class LocationVisibility(models.TextChoices):
        EXACT = "EXACT", "Exact"
        LANDMARK = "LANDMARK", "Landmark only"
        HIDDEN = "HIDDEN", "Hidden"

    class PathVisibility(models.TextChoices):
        PRIVATE = "PRIVATE", "Private"
        PUBLIC = "PUBLIC", "Public"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="reports")
    report_type = models.CharField(max_length=5, choices=Type.choices)
    title = models.CharField(max_length=120)
    description = models.TextField()
    category = models.ForeignKey(Category, on_delete=models.PROTECT,
                                 related_name="reports")

    # When it was lost or found (a time window)
    event_start = models.DateTimeField()
    event_end = models.DateTimeField()

    # Where: one point, plus an optional named landmark
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    landmark = models.ForeignKey("maps.Landmark", on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="reports")
    held_at = models.CharField(max_length=200, blank=True,
                               help_text="FOUND only: where the item is kept now")

    # Privacy (FR11)
    location_visibility = models.CharField(max_length=10,
        choices=LocationVisibility.choices, default=LocationVisibility.EXACT)
    path_visibility = models.CharField(max_length=10,
        choices=PathVisibility.choices, default=PathVisibility.PRIVATE)

    status = models.CharField(max_length=25, choices=Status.choices,
                              default=Status.OPEN)
    is_hidden = models.BooleanField(default=False,
                                    help_text="Hidden by a moderator (FR12): only the owner sees it")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_activity_at = models.DateTimeField(auto_now_add=True)  # for 90-day expiry
    needs_matching = models.BooleanField(default=False,
        help_text="Matching still has to run for this report (X3, ER5)")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(event_start__lte=F("event_end")),
                                   name="report_start_before_end"),
        ]
        indexes = [
            models.Index(fields=["status", "report_type", "category", "event_start"]),
            models.Index(fields=["latitude", "longitude"]),
            models.Index(fields=["status", "last_activity_at"]),  # 90-day expiry job
        ]

    def __str__(self):
        return f"{self.get_report_type_display()}: {self.title}"


class ReportStatusHistory(models.Model):
    """Every change of a report's status, with who made it and when (D8).

    from_status is blank for the first row, when the report is created.
    """
    report = models.ForeignKey(Report, on_delete=models.CASCADE,
                               related_name="status_history")
    from_status = models.CharField(max_length=25, choices=Report.Status.choices, blank=True)
    to_status = models.CharField(max_length=25, choices=Report.Status.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="status_changes",
                                   help_text="Empty when the app changed it (e.g. expiry)")
    note = models.CharField(max_length=200, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["report", "changed_at"]
        verbose_name_plural = "report status history"
        indexes = [models.Index(fields=["report", "changed_at"])]

    def __str__(self):
        return f"Report {self.report_id}: {self.from_status or '-'} -> {self.to_status}"

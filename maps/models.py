from django.db import models


class Landmark(models.Model):
    class Kind(models.TextChoices):
        HOSTEL = "HOSTEL", "Hostel"
        ACADEMIC = "ACADEMIC", "Academic block"
        MESS = "MESS", "Mess"
        SPORTS = "SPORTS", "Sports"
        LIBRARY = "LIBRARY", "Library"
        GATE = "GATE", "Gate"
        OTHER = "OTHER", "Other"

    name = models.CharField(max_length=100, unique=True)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)

    def __str__(self):
        return self.name


class CampusBoundary(models.Model):
    """The outline of one campus area, as a list of [latitude, longitude] corners.

    There can be several rows (main campus, new campus...). A point is on
    campus if it is inside any of them; anything else is refused (ER3).
    """
    name = models.CharField(max_length=100, unique=True)
    points = models.JSONField(help_text="List of [latitude, longitude] corners, in order")

    class Meta:
        verbose_name_plural = "campus boundaries"

    def __str__(self):
        return f"{self.name} ({len(self.points)} corners)"

    def contains(self, lat, lng):
        """True if the point is inside the outline (ray casting)."""
        lat, lng = float(lat), float(lng)
        inside = False
        pts = self.points
        j = len(pts) - 1
        for i in range(len(pts)):
            yi, xi = pts[i]
            yj, xj = pts[j]
            if (yi > lat) != (yj > lat):
                x_cross = xi + (lat - yi) * (xj - xi) / (yj - yi)
                if lng < x_cross:
                    inside = not inside
            j = i
        return inside


def is_on_campus(lat, lng):
    """Used by the report and path logic (R1, P1) to apply ER3.

    If no boundary has been loaded yet, every point is allowed, so
    nothing breaks while we are still building.
    """
    boundaries = list(CampusBoundary.objects.all())
    if not boundaries:
        return True
    return any(b.contains(lat, lng) for b in boundaries)


PATH_STEP = 1000  # gap between positions, so a place can be put in between


class PathPoint(models.Model):
    """One place on the visited path of a LOST report (D5, FR6).

    Positions are spaced 1000, 2000, 3000... so a new place can go between
    two others (position 1500) without renumbering the whole path (A4, DS1).
    """
    report = models.ForeignKey("reports.Report", on_delete=models.CASCADE,
                               related_name="path_points")
    position = models.PositiveIntegerField()
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    landmark = models.ForeignKey(Landmark, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="path_points")
    visited_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["report", "position"]
        constraints = [
            models.UniqueConstraint(fields=["report", "position"],
                                    name="pathpoint_unique_position"),
        ]

    def __str__(self):
        return f"Report {self.report_id}, stop {self.position}"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.report_id and self.report.report_type != "LOST":
            raise ValidationError("Only lost reports have a visited path.")
        if self.latitude is not None and self.longitude is not None \
                and not is_on_campus(self.latitude, self.longitude):
            raise ValidationError("This place is outside campus.")  # ER3

    @staticmethod
    def next_position(report):
        """Position for a new place added at the end of the path."""
        last = PathPoint.objects.filter(report=report).order_by("-position").first()
        return (last.position if last else 0) + PATH_STEP

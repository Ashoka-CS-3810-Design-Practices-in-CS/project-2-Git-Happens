from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

MAX_PHOTOS_PER_REPORT = 5
MAX_PHOTO_BYTES = 10 * 1024 * 1024  # 10 MB (ER1)


class Photo(models.Model):
    """One picture on a report (D4, FR2).

    The file itself lives in the private S3 bucket. This table only keeps
    where it is (s3_key) and what kind of file it is, so the app can check
    who may see it and hand out a link that stops working after 15 minutes.
    """

    class ContentType(models.TextChoices):
        JPEG = "image/jpeg", "JPEG"
        PNG = "image/png", "PNG"
        WEBP = "image/webp", "WebP"
        HEIC = "image/heic", "HEIC (iPhone)"

    report = models.ForeignKey("reports.Report", on_delete=models.CASCADE,
                               related_name="photos")
    s3_key = models.CharField(max_length=300, unique=True,
                              help_text="Where the file is in the S3 bucket")
    content_type = models.CharField(max_length=20, choices=ContentType.choices)
    size_bytes = models.PositiveIntegerField()
    original_name = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(size_bytes__gt=0) & Q(size_bytes__lte=MAX_PHOTO_BYTES),
                name="photo_size_up_to_10mb",
            ),
        ]

    def __str__(self):
        return f"Photo {self.pk} on report {self.report_id}"

    def clean(self):
        # At most 5 photos per report (ER1). The database cannot count rows
        # in a constraint, so this check lives here and in the upload logic (F1).
        if self.report_id and not self.pk:
            if Photo.objects.filter(report_id=self.report_id).count() >= MAX_PHOTOS_PER_REPORT:
                raise ValidationError(
                    f"A report can have at most {MAX_PHOTOS_PER_REPORT} photos.")

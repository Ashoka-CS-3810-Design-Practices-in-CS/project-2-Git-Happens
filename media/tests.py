from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from media.models import MAX_PHOTO_BYTES, Photo
from reports.testing import make_report


class PhotoTableTests(TestCase):
    def setUp(self):
        self.report = make_report()

    def photo(self, n, size=1000):
        return Photo(report=self.report, s3_key=f"reports/{self.report.pk}/{n}.jpg",
                     content_type=Photo.ContentType.JPEG, size_bytes=size)

    def test_photo_of_exactly_10mb_is_allowed(self):
        self.photo(1, size=MAX_PHOTO_BYTES).save()
        self.assertEqual(self.report.photos.count(), 1)

    def test_photo_over_10mb_is_refused_by_the_database(self):  # ER1
        with self.assertRaises(IntegrityError):
            self.photo(1, size=MAX_PHOTO_BYTES + 1).save()

    def test_sixth_photo_is_refused(self):  # ER1
        for n in range(5):
            self.photo(n).save()
        with self.assertRaises(ValidationError):
            self.photo(6).full_clean()

    def test_photos_go_when_the_report_is_deleted(self):
        self.photo(1).save()
        self.report.delete()
        self.assertEqual(Photo.objects.count(), 0)

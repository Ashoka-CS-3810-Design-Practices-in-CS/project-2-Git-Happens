"""Photo upload and viewing through the pages (T1/T2: F1-F3, ER1, ER2, ER4, NFR5).

Photos go to a temporary folder instead of S3; the S3 code path is the same
three calls (save, delete, read) and is checked on the live site (E4).
"""
import io
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from media import storage
from media.models import Photo
from reports.models import Category, Report
from reports.testing import make_report, make_user


def jpeg(name="photo.jpg"):
    out = io.BytesIO()
    Image.new("RGB", (30, 20), "green").save(out, format="JPEG")
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


class PhotoTestCase(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patcher = override_settings(PRIVATE_MEDIA_ROOT=Path(self.tmp), AWS_STORAGE_BUCKET_NAME="")
        patcher.enable()
        self.addCleanup(patcher.disable)
        self.owner = make_user()
        self.client.force_login(self.owner)

    def files_saved(self):
        return [p for p in Path(self.tmp).rglob("*") if p.is_file()]

    def form_data(self, **changes):
        start = timezone.localtime() - timedelta(hours=3)
        d = {"report_type": "LOST", "title": "Red umbrella",
             "category": Category.objects.get_or_create(name="Other")[0].pk,
             "description": "Folding umbrella", "event_start": start.strftime("%Y-%m-%dT%H:%M"),
             "event_end": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
             "latitude": "28.945000", "longitude": "77.105000",
             "location_visibility": "EXACT", "path_visibility": "PRIVATE"}
        d.update(changes)
        return d


class UploadTests(PhotoTestCase):
    def test_report_with_two_photos(self):  # F1, F3
        r = self.client.post(reverse("reports:create"),
                             self.form_data(photos=[jpeg("a.jpg"), jpeg("b.jpg")]))
        report = Report.objects.get(title="Red umbrella")
        self.assertRedirects(r, reverse("reports:detail", args=[report.pk]))
        photos = list(report.photos.all())
        self.assertEqual(len(photos), 2)
        self.assertEqual(len(self.files_saved()), 2)
        self.assertTrue(photos[0].s3_key.startswith(f"reports/{report.pk}/"))
        self.assertNotIn("a.jpg", photos[0].s3_key)     # random file names
        self.assertEqual(photos[0].original_name, "a.jpg")

    def test_wrong_type_saves_nothing_and_keeps_the_form(self):  # ER1
        bad = SimpleUploadedFile("cv.jpg", b"%PDF-1.4 not a picture", content_type="image/jpeg")
        r = self.client.post(reverse("reports:create"), self.form_data(photos=[jpeg(), bad]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "JPEG, PNG or WebP")
        self.assertContains(r, "Red umbrella")            # what was typed is kept
        self.assertFalse(Report.objects.filter(title="Red umbrella").exists())
        self.assertEqual(self.files_saved(), [])

    def test_six_photos_are_refused(self):  # ER1
        r = self.client.post(reverse("reports:create"),
                             self.form_data(photos=[jpeg(f"{i}.jpg") for i in range(6)]))
        self.assertContains(r, "at most 5 photos")
        self.assertFalse(Report.objects.exists())

    def test_failed_upload_undoes_everything(self):  # ER2
        real_save = storage.LocalStorage.save
        calls = []

        def flaky(self, key, data, content_type):
            calls.append(key)
            if len(calls) == 2:
                raise storage.StorageFailed("S3 timed out")
            return real_save(self, key, data, content_type)

        with mock.patch.object(storage.LocalStorage, "save", flaky), \
                self.assertLogs("media.services", level="ERROR"):
            r = self.client.post(reverse("reports:create"),
                                 self.form_data(photos=[jpeg("a.jpg"), jpeg("b.jpg")]))
        self.assertContains(r, "upload failed")
        self.assertFalse(Report.objects.exists())          # the report wasn't saved either
        self.assertFalse(Photo.objects.exists())
        self.assertEqual(self.files_saved(), [])          # the first file was deleted again

    def test_add_more_photos_when_editing(self):
        report = make_report(owner=self.owner)
        data = self.form_data(photos=[jpeg()])
        del data["report_type"]
        self.client.post(reverse("reports:edit", args=[report.pk]), data)
        self.assertEqual(report.photos.count(), 1)

    def test_owner_can_remove_a_photo(self):
        self.client.post(reverse("reports:create"), self.form_data(photos=[jpeg()]))
        photo = Photo.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("media:remove", args=[photo.pk]))
        self.assertFalse(Photo.objects.exists())
        self.assertEqual(self.files_saved(), [])

    def test_someone_else_cannot_remove_it(self):  # ER4
        self.client.post(reverse("reports:create"), self.form_data(photos=[jpeg()]))
        self.client.force_login(make_user())
        self.client.post(reverse("media:remove", args=[Photo.objects.get().pk]))
        self.assertTrue(Photo.objects.exists())


class ViewingTests(PhotoTestCase):  # F2
    def setUp(self):
        super().setUp()
        self.client.post(reverse("reports:create"), self.form_data(photos=[jpeg()]))
        self.photo = Photo.objects.get()
        self.report = self.photo.report

    def test_photo_is_sent_by_our_own_page(self):
        r = self.client.get(reverse("media:view", args=[self.photo.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertTrue(r.content.startswith(b"\xff\xd8\xff"))

    def test_copied_photo_address_does_not_open_when_logged_out(self):  # incognito
        url = reverse("media:view", args=[self.photo.pk])
        self.client.logout()
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r.url)
        self.assertNotEqual(r.get("Content-Type"), "image/jpeg")

    def test_no_page_links_straight_to_storage(self):
        r = self.client.get(reverse("reports:detail", args=[self.report.pk]))
        self.assertNotContains(r, "amazonaws.com")
        self.assertNotContains(r, "X-Amz-Signature")

    def test_hidden_report_photos_are_not_shown_to_others(self):  # FR11, FR12
        Report.objects.filter(pk=self.report.pk).update(is_hidden=True)
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse("media:view", args=[self.photo.pk])).status_code, 404)

    def test_others_see_photos_of_a_visible_report(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("reports:detail", args=[self.report.pk]))
        self.assertContains(r, reverse("media:view", args=[self.photo.pk]))

    def test_needs_log_in(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("media:view", args=[self.photo.pk])).status_code, 302)

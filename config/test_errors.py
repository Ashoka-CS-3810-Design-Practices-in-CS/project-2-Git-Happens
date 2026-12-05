"""Black-box tests from the requirements (T2): at least one per error case
ER1 to ER8 from A4, each through the web pages as a person would hit it.
Also the health check (E3) and the speed check (T5).

    ER1  wrong photo type, over 10 MB or over 5 photos
    ER2  photo upload to S3 fails
    ER3  pin or path point outside campus
    ER4  changing someone else's report
    ER5  matching fails after a save
    ER6  the same match pair twice
    ER7  message to a finished report
    ER8  two people act on one match at once / a move that isn't allowed
"""
import io
import json
import shutil
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from maps.models import CampusBoundary
from matching.models import MatchSuggestion
from messaging import services as chat
from reports import services as reports
from reports.models import Category, Report
from reports.testing import make_report, make_user


def form_data(**changes):
    start = timezone.localtime() - timedelta(hours=3)
    d = {"report_type": "FOUND", "title": "Black umbrella",
         "category": Category.objects.get_or_create(name="Other")[0].pk,
         "description": "Folding umbrella", "event_start": start.strftime("%Y-%m-%dT%H:%M"),
         "event_end": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
         "latitude": "28.945000", "longitude": "77.105000", "held_at": "Security desk",
         "location_visibility": "EXACT", "path_visibility": "PRIVATE"}
    d.update(changes)
    return d


def jpeg(name="photo.jpg"):
    out = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(out, format="JPEG")
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


class RequirementErrorTests(TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        s = override_settings(PRIVATE_MEDIA_ROOT=Path(tmp), AWS_STORAGE_BUCKET_NAME="")
        s.enable()
        self.addCleanup(s.disable)
        self.owner, self.other = make_user(), make_user()
        self.client.force_login(self.owner)

    def test_er1_wrong_photo_is_refused_and_the_form_is_kept(self):
        r = self.client.post(reverse("reports:create"),
                             form_data(photos=[SimpleUploadedFile("x.png", b"hello")]))
        self.assertContains(r, "JPEG, PNG or WebP")
        self.assertContains(r, "Black umbrella")
        self.assertFalse(Report.objects.exists())

    def test_er2_failed_upload_saves_nothing_and_asks_to_retry(self):
        from media.storage import LocalStorage, StorageFailed
        with mock.patch.object(LocalStorage, "save", side_effect=StorageFailed("down")), \
                self.assertLogs("media.services", level="ERROR"):
            r = self.client.post(reverse("reports:create"), form_data(photos=[jpeg()]))
        self.assertContains(r, "The photo upload failed. Please try again.")
        self.assertFalse(Report.objects.exists())

    def test_er3_pin_outside_campus(self):
        CampusBoundary.objects.create(name="Main", points=[[28.94, 77.10], [28.94, 77.11],
                                                           [28.95, 77.11], [28.95, 77.10]])
        r = self.client.post(reverse("reports:create"), form_data(latitude="28.990000"))
        self.assertContains(r, "outside campus")
        self.assertFalse(Report.objects.exists())

    def test_er4_someone_elses_report_cannot_be_changed(self):
        lost = make_report("LOST", owner=self.other)
        r = self.client.post(reverse("maps:path_add", args=[lost.pk]),
                             data=json.dumps({"lat": 28.945, "lng": 77.105}),
                             content_type="application/json")
        self.assertIn(r.status_code, (403, 404))   # 404 when the path is private
        self.client.post(reverse("reports:close", args=[lost.pk]))
        lost.refresh_from_db()
        self.assertEqual(lost.status, "OPEN")

    def test_er5_matching_failure_still_saves_the_report(self):
        make_report("LOST", owner=self.other, title="Black umbrella",
                    description="Folding umbrella",
                    category=Category.objects.get_or_create(name="Other")[0])
        with mock.patch("matching.runner.find_matches", side_effect=RuntimeError("down")), \
                self.assertLogs("matching.runner", level="ERROR"), \
                self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("reports:create"), form_data())
        found = Report.objects.get(report_type="FOUND")
        self.assertRedirects(r, reverse("reports:detail", args=[found.pk]))
        self.assertTrue(found.needs_matching)
        from matching.runner import retry_pending
        retry_pending()
        self.assertTrue(MatchSuggestion.objects.filter(found_report=found).exists())

    def test_er6_same_pair_twice(self):
        lost = make_report("LOST", owner=self.other)
        found = make_report("FOUND", owner=self.owner)
        url = reverse("matching:flag", args=[lost.pk])
        self.client.post(url, {"found_report": found.pk})
        r = self.client.post(url, {"found_report": found.pk}, follow=True)
        self.assertContains(r, "already been suggested")
        self.assertEqual(MatchSuggestion.objects.count(), 1)

    def test_er7_finished_report_chat_is_read_only(self):
        report = make_report(owner=self.other)
        c = chat.start_chat(self.owner, report)
        reports.close_report(self.other, report)
        r = self.client.post(reverse("messaging:send", args=[c.pk]), {"body": "hi"},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], "ER7")

    def test_er8_second_answer_to_the_same_match_loses(self):
        lost = make_report("LOST", owner=self.owner, status="MATCH_PENDING")
        m = MatchSuggestion.objects.create(lost_report=lost, score="0.8",
                                           found_report=make_report("FOUND", owner=self.other))
        self.client.post(reverse("matching:accept", args=[m.pk]))
        r = self.client.post(reverse("matching:reject", args=[m.pk]), follow=True)
        self.assertContains(r, "already been answered")
        m.refresh_from_db()
        self.assertEqual(m.status, "ACCEPTED")

    def test_er8_move_that_is_not_allowed(self):
        report = make_report(owner=self.owner, status="RECOVERED")
        r = self.client.post(reverse("reports:close", args=[report.pk]), follow=True)
        self.assertContains(r, "already finished")
        report.refresh_from_db()
        self.assertEqual(report.status, "RECOVERED")


class HealthCheckTests(TestCase):  # E3
    def test_answers_on_any_address(self):
        r = self.client.get("/health/", HTTP_HOST="172.31.5.9")
        self.assertEqual((r.status_code, r.content), (200, b"ok"))


class SpeedTests(TestCase):  # T5, NFR1
    def test_map_data_with_5000_reports_in_under_1_5_s(self):
        user = make_user()
        cat = Category.objects.get_or_create(name="Other")[0]
        start = timezone.now() - timedelta(hours=5)
        rows = [Report(owner=user, report_type="LOST" if i % 2 else "FOUND", title=f"Item {i}",
                       description="test", category=cat, event_start=start, event_end=start,
                       latitude=f"{28.940 + (i % 100) * 0.0001:.6f}",
                       longitude=f"{77.100 + (i // 100) * 0.0001:.6f}")
                for i in range(5000)]
        Report.objects.bulk_create(rows, batch_size=1000)
        self.client.force_login(user)
        url = reverse("maps:reports_json") + "?bbox=28.93,77.09,28.96,77.12"
        self.client.get(url)    # warm up
        t = time.perf_counter()
        r = self.client.get(url)
        took = time.perf_counter() - t
        self.assertEqual(len(r.json()["reports"]), 500)
        self.assertLess(took, 1.5)

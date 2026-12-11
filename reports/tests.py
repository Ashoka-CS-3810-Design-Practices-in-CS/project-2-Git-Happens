from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from matching.models import MatchSuggestion
from moderation.models import Flag
from recovery.models import RecoveryRecord
from reports.models import Report, ReportStatusHistory
from reports.testing import make_report


class StatusHistoryTests(TestCase):
    def test_history_rows_come_back_in_order(self):
        r = make_report()
        ReportStatusHistory.objects.create(report=r, to_status="OPEN")
        ReportStatusHistory.objects.create(report=r, from_status="OPEN",
                                           to_status="MATCH_PENDING")
        self.assertEqual([h.to_status for h in r.status_history.all()],
                         ["OPEN", "MATCH_PENDING"])


class DemoDataTests(TestCase):
    def load(self):
        call_command("load_demo_data", password="demo-test-pw", stdout=StringIO())

    def test_demo_data_covers_each_part_of_the_app(self):
        self.load()
        self.assertEqual(get_user_model().objects.filter(email__endswith=".demo@ashoka.edu.in").count(), 3)
        self.assertEqual(Report.objects.count(), 9)
        self.assertTrue(MatchSuggestion.objects.filter(status="SUGGESTED").exists())
        self.assertTrue(MatchSuggestion.objects.filter(status="ACCEPTED").exists())
        self.assertTrue(RecoveryRecord.objects.get().is_complete)
        self.assertEqual(Flag.objects.filter(status="PENDING").count(), 1)

    def test_running_it_twice_gives_the_same_set(self):
        self.load()
        self.load()
        self.assertEqual(Report.objects.count(), 9)


# ---------------------------------------------------------------------------
# Report rules and pages (R1 part, R3, R4)
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from maps.models import CampusBoundary
from messaging.models import Conversation
from reports import services
from reports.testing import make_user


class ReportRuleTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.other = make_user()
        self.report = make_report("LOST", owner=self.owner)

    def data(self, **changes):
        start = timezone.now() - timedelta(hours=3)
        d = {"title": "Green bottle", "description": "Dented", "category": self.report.category,
             "event_start": start, "event_end": start + timedelta(hours=1),
             "latitude": self.report.latitude, "longitude": self.report.longitude}
        d.update(changes)
        return d

    def test_owner_can_edit_an_open_report(self):
        services.edit_report(self.owner, self.report, self.data())
        self.report.refresh_from_db()
        self.assertEqual(self.report.title, "Green bottle")

    def test_someone_else_cannot_edit(self):  # ER4
        with self.assertRaises(services.ReportError) as e:
            services.edit_report(self.other, self.report, self.data())
        self.assertEqual(e.exception.code, "ER4")

    def test_finished_report_cannot_be_edited(self):  # ER8
        services.close_report(self.owner, self.report)
        with self.assertRaises(services.ReportError) as e:
            services.edit_report(self.owner, self.report, self.data())
        self.assertEqual(e.exception.code, "ER8")

    def test_time_in_the_future_is_refused(self):
        later = timezone.now() + timedelta(hours=2)
        with self.assertRaises(services.ReportError) as e:
            services.edit_report(self.owner, self.report,
                                 self.data(event_start=later, event_end=later))
        self.assertEqual(e.exception.code, "TIME")

    def test_pin_outside_campus_is_refused(self):  # ER3
        CampusBoundary.objects.create(name="Main", points=[[28.94, 77.10], [28.94, 77.11],
                                                           [28.95, 77.11], [28.95, 77.10]])
        with self.assertRaises(services.ReportError) as e:
            services.edit_report(self.owner, self.report, self.data(latitude="28.990000"))
        self.assertEqual(e.exception.code, "ER3")

    def test_close_saves_history_and_locks_chats(self):  # ER7
        chat = Conversation.objects.create(report=self.report)
        services.close_report(self.owner, self.report)
        self.report.refresh_from_db()
        chat.refresh_from_db()
        self.assertEqual(self.report.status, "CLOSED")
        self.assertEqual(chat.status, "READ_ONLY")
        h = self.report.status_history.last()
        self.assertEqual((h.from_status, h.to_status, h.changed_by), ("OPEN", "CLOSED", self.owner))

    def test_found_report_cannot_be_marked_recovered(self):
        found = make_report("FOUND", owner=self.owner)
        with self.assertRaises(services.ReportError):
            services.mark_recovered(self.owner, found)

    def test_hidden_location_is_not_shown_to_others(self):  # FR11
        self.report.location_visibility = "HIDDEN"
        self.assertIsNone(services.visible_location(self.other, self.report)["lat"])
        self.assertIsNotNone(services.visible_location(self.owner, self.report)["lat"])

    def test_closed_report_is_hidden_from_others(self):
        services.close_report(self.owner, self.report)
        self.report.refresh_from_db()
        self.assertFalse(services.can_view(self.other, self.report))
        self.assertTrue(services.can_view(self.owner, self.report))


class ReportPageTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.other = make_user()
        self.report = make_report("LOST", owner=self.owner, title="Blue bottle")
        self.client.force_login(self.owner)

    def test_pages_need_log_in(self):
        self.client.logout()
        r = self.client.get(reverse("reports:mine"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("accounts:login"), r.url)

    def test_my_reports_lists_only_mine(self):
        make_report("FOUND", owner=self.other, title="Someone else's umbrella")
        r = self.client.get(reverse("reports:mine"))
        self.assertContains(r, "Blue bottle")
        self.assertNotContains(r, "umbrella")

    def test_owner_sees_the_three_buttons(self):
        r = self.client.get(reverse("reports:detail", args=[self.report.pk]))
        for text in ("Edit", "I got it back", "Close report"):
            self.assertContains(r, text)

    def test_others_see_no_buttons(self):
        self.client.force_login(self.other)
        r = self.client.get(reverse("reports:detail", args=[self.report.pk]))
        self.assertContains(r, "Blue bottle")
        self.assertNotContains(r, "Close report")

    def test_close_button_closes_the_report(self):
        r = self.client.post(reverse("reports:close", args=[self.report.pk]))
        self.assertRedirects(r, reverse("reports:detail", args=[self.report.pk]))
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "CLOSED")

    def test_someone_else_cannot_close_it(self):  # ER4
        self.client.force_login(self.other)
        self.client.post(reverse("reports:close", args=[self.report.pk]))
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "OPEN")

    def test_mark_recovered_button(self):
        self.client.post(reverse("reports:mark_recovered", args=[self.report.pk]))
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "RECOVERED")

    def form_data(self, **changes):
        start = timezone.localtime() - timedelta(hours=3)
        d = {"report_type": "FOUND", "title": "Black umbrella", "category": self.report.category.pk,
             "description": "Folding umbrella", "event_start": start.strftime("%Y-%m-%dT%H:%M"),
             "event_end": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
             "latitude": "28.945000", "longitude": "77.105000", "held_at": "Security desk",
             "location_visibility": "EXACT", "path_visibility": "PRIVATE"}
        d.update(changes)
        return d

    def test_create_form_posts_a_report(self):
        r = self.client.post(reverse("reports:create"), self.form_data())
        new = Report.objects.get(title="Black umbrella")
        self.assertRedirects(r, reverse("reports:detail", args=[new.pk]))
        self.assertEqual(new.owner, self.owner)
        self.assertEqual(new.status_history.get().to_status, "OPEN")

    def test_form_asks_for_one_date_and_time(self):
        page = self.client.get(reverse("reports:create")).content.decode()
        self.assertIn('name="event_start"', page)
        self.assertNotIn('name="event_end"', page)
        data = self.form_data()
        del data["event_end"]
        self.client.post(reverse("reports:create"), data)
        new = Report.objects.get(title="Black umbrella")
        self.assertEqual(new.event_start, new.event_end)

    def test_create_form_keeps_what_was_typed_on_error(self):
        later = (timezone.localtime() + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M")
        r = self.client.post(reverse("reports:create"),
                             self.form_data(event_start=later, event_end=later))
        self.assertContains(r, "can&#x27;t be in the future")
        self.assertContains(r, "Black umbrella")

    def test_edit_form_saves_changes(self):
        data = self.form_data(title="Blue Milton bottle")
        del data["report_type"]
        r = self.client.post(reverse("reports:edit", args=[self.report.pk]), data)
        self.assertRedirects(r, reverse("reports:detail", args=[self.report.pk]))
        self.report.refresh_from_db()
        self.assertEqual(self.report.title, "Blue Milton bottle")
        self.assertEqual(self.report.report_type, "LOST")  # can't be switched

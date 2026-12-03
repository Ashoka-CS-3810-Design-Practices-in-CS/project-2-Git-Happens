"""Tests for error handling (U2) and the accessibility basics (U3)."""
import json

from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from config.errors import AppErrorMiddleware, status_for
from messaging import services as chat
from reports.services import ReportError
from reports.testing import make_report, make_user


class StatusCodeTests(TestCase):
    def test_codes_map_to_the_right_http_status(self):
        self.assertEqual(status_for("TIME"), 400)
        self.assertEqual(status_for("ER3"), 400)
        self.assertEqual(status_for("ER4"), 403)
        self.assertEqual(status_for("ER7"), 409)
        self.assertEqual(status_for("ER8"), 409)
        self.assertEqual(status_for("DUP"), 409)
        self.assertEqual(status_for("SOMETHING_NEW"), 400)


class MiddlewareTests(TestCase):
    def setUp(self):
        self.rf = RequestFactory()
        self.mw = AppErrorMiddleware(lambda r: None)

    def _req(self, path, json_wanted=False):
        req = self.rf.get(path, HTTP_ACCEPT="application/json" if json_wanted else "text/html")
        req.user = make_user()
        return req

    def test_uncaught_rule_error_becomes_a_clear_page(self):
        r = self.mw.process_exception(self._req("/reports/1/"),
                                      ReportError("ER8", "This report is already closed."))
        self.assertEqual(r.status_code, 409)
        self.assertIn("This report is already closed.", r.content.decode())
        self.assertIn("That has already changed", r.content.decode())

    def test_uncaught_rule_error_becomes_json_for_the_map(self):
        r = self.mw.process_exception(self._req("/map/path/1/add/", json_wanted=True),
                                      ReportError("ER4", "Only the owner can do this."))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(json.loads(r.content), {"error": "Only the owner can do this.", "code": "ER4"})

    def test_crash_on_a_json_request_gives_a_json_500(self):
        r = self.mw.process_exception(self._req("/map/reports.json"), ZeroDivisionError())
        self.assertEqual(r.status_code, 500)
        self.assertIn("error", json.loads(r.content))

    def test_crash_on_a_page_is_left_to_the_500_page(self):
        self.assertIsNone(self.mw.process_exception(self._req("/reports/"), ZeroDivisionError()))


class ErrorPageTests(TestCase):
    def test_missing_page_shows_friendly_404(self):
        r = self.client.get("/no-such-page/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "find that page", status_code=404)
        self.assertContains(r, "Go back", status_code=404)

    def test_missing_chat_answers_json_to_the_poller(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("messaging:new_messages", args=[999999]))
        self.assertEqual(r.status_code, 404)
        self.assertIn("error", r.json())

    def test_read_only_chat_send_gives_409_json(self):
        owner, finder = make_user(), make_user()
        c = chat.start_chat(finder, make_report(owner=owner))
        c.status = c.Status.READ_ONLY
        c.save()
        self.client.force_login(finder)
        r = self.client.post(reverse("messaging:send", args=[c.pk]), {"body": "hi"},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], "ER7")

    def test_expired_form_shows_friendly_403(self):
        client = Client(enforce_csrf_checks=True)
        r = client.post(reverse("accounts:login"), {"email": "a@ashoka.edu.in", "password": "x"})
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "expired", status_code=403)

    def test_500_page_works_without_the_database(self):
        from django.template.loader import render_to_string
        html = render_to_string("500.html", {})
        self.assertIn("Something went wrong on our side", html)


class AccessibilityTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_every_page_has_a_skip_link_and_a_labelled_menu(self):
        r = self.client.get(reverse("reports:mine"))
        self.assertContains(r, 'href="#main"')
        self.assertContains(r, 'id="main"')
        self.assertContains(r, '<nav aria-label="Main">')

    def test_current_menu_item_is_marked(self):
        r = self.client.get(reverse("messaging:inbox"))
        self.assertContains(r, 'aria-current="page">Chats</a>')

    def test_form_errors_are_linked_to_their_field(self):
        self.client.logout()
        r = self.client.post(reverse("accounts:signup"), {"email": "someone@gmail.com"})
        html = r.content.decode()
        self.assertIn('aria-invalid="true"', html)
        self.assertIn('aria-describedby="id_email_error"', html)
        self.assertIn('id="id_email_error"', html)

    def test_owner_chat_links_name_the_other_person(self):
        report = make_report(owner=self.user)
        finder = make_user(first_name="Kabir")
        chat.start_chat(finder, report)
        r = self.client.get(reverse("reports:detail", args=[report.pk]))
        self.assertContains(r, "chat with Kabir")

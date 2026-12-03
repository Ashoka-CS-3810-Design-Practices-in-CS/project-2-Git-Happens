"""T3: the main pages in a real browser (FR2, FR4, FR6, FR9)."""
import re

from maps.models import PathPoint
from messaging.services import start_chat
from reports.models import Report
from reports.testing import make_report

from .base import BrowserTestCase, expect


class LoginPageTests(BrowserTestCase):
    def test_log_in_with_the_form(self):
        u = self.user("Diya")
        u.set_password("a-test-password-1")
        u.save()
        context = self.browser.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        self.go(page, "/accounts/login/")
        page.get_by_label("Email").fill(u.email)
        page.get_by_label("Password").fill("a-test-password-1")
        page.locator("main").get_by_role("button", name="Log in").click()
        expect(page).to_have_url(re.compile(r"/map/$"))
        expect(page.get_by_role("heading", name="Hi Diya")).to_be_visible()


class CreateReportTests(BrowserTestCase):
    def test_post_a_lost_report_with_the_form(self):
        diya = self.user("Diya")
        page = self.go(self.page_for(diya), "/reports/new/")
        self.fill_report_form(page, "LOST", "Black JBL earphones")
        page.get_by_role("button", name="Post report").click()

        expect(page.get_by_role("heading", name="Black JBL earphones")).to_be_visible()
        report = Report.objects.get(title="Black JBL earphones")
        self.assertEqual(report.owner, diya)
        self.assertEqual(report.report_type, "LOST")
        self.assertEqual(report.status, "OPEN")
        self.assertEqual(report.landmark, self.library)
        self.assertNoPageErrors(page)

    def test_clicking_the_map_fills_in_the_spot(self):
        page = self.go(self.page_for(self.user("Diya")), "/reports/new/")
        page.locator("#location-map").click()
        expect(page.locator("#id_latitude")).not_to_have_value("")
        expect(page.locator("#id_longitude")).not_to_have_value("")
        self.assertAlmostEqual(float(page.locator("#id_latitude").input_value()), 28.9457, places=2)

    def test_missing_title_keeps_what_was_typed(self):
        page = self.go(self.page_for(self.user("Diya")), "/reports/new/")
        self.fill_report_form(page, "LOST", "")
        page.get_by_role("button", name="Post report").click()
        expect(page.get_by_role("alert").first).to_be_visible()
        expect(page.get_by_label("Description")).to_have_value("Black, small scratch on the lid")
        self.assertFalse(Report.objects.exists())


class MapPinTests(BrowserTestCase):
    def test_open_reports_show_as_pins(self):
        make_report("LOST", title="Blue bottle", latitude="28.945700", longitude="77.102000")
        make_report("FOUND", title="Grey hoodie", latitude="28.945900", longitude="77.102300")
        make_report("LOST", title="Old closed one", status="CLOSED",
                    latitude="28.945800", longitude="77.102100")
        page = self.go(self.page_for(self.user("Aarav")), "/map/")

        expect(page.locator("#map-count")).to_have_text("2 reports in view")
        expect(page.locator(".leaflet-marker-icon")).to_have_count(2)
        page.locator(".leaflet-marker-icon[title='Grey hoodie']").dispatch_event("click")
        popup = page.locator(".leaflet-popup-content")
        expect(popup).to_contain_text("Grey hoodie")
        expect(popup.get_by_role("link")).to_have_attribute("href", re.compile(r"/reports/\d+/"))
        self.assertNoPageErrors(page)


class PathEditorTests(BrowserTestCase):
    def test_add_places_and_they_are_saved(self):
        diya = self.user("Diya")
        report = make_report("LOST", owner=diya, latitude="28.945700", longitude="77.102000")
        page = self.go(self.page_for(diya), f"/map/path/{report.pk}/")
        items = page.locator("#path-list > li")
        expect(items).to_have_count(0)

        page.locator("#path-landmark").select_option(label="Library")
        page.locator("#path-add-form").get_by_role("button", name="Add").click()
        expect(items).to_have_count(1)
        expect(items.first).to_contain_text("Library")

        page.locator("#path-map").click(position={"x": 120, "y": 120})
        expect(items).to_have_count(2)

        page.reload()   # still there after a reload, so it was saved
        expect(items).to_have_count(2)
        self.assertEqual(PathPoint.objects.filter(report=report).count(), 2)
        self.assertNoPageErrors(page)

    def test_someone_else_cannot_edit(self):
        report = make_report("LOST", path_visibility="PUBLIC")
        page = self.go(self.page_for(self.user("Aarav")), f"/map/path/{report.pk}/")
        expect(page.get_by_role("heading", name="Places visited")).to_be_visible()
        expect(page.locator("#path-add-form")).to_have_count(0)


class ChatPageTests(BrowserTestCase):
    timeout_ms = 25_000   # the page checks for new messages every 10 to 15 seconds

    def test_message_arrives_without_reloading(self):
        diya, aarav = self.user("Diya"), self.user("Aarav")
        chat = start_chat(aarav, make_report("LOST", owner=diya, title="Black JBL earphones"))
        diya_page = self.go(self.page_for(diya), f"/chats/{chat.pk}/")
        aarav_page = self.go(self.page_for(aarav), f"/chats/{chat.pk}/")

        aarav_page.get_by_placeholder("Write a message…").fill("I think I found them near the library")
        aarav_page.keyboard.press("Enter")
        expect(aarav_page.locator("#chat-log")).to_contain_text("near the library")
        expect(aarav_page.get_by_placeholder("Write a message…")).to_have_value("")

        # Diya never reloads: the page fetches the new message by itself
        expect(diya_page.locator("#chat-log")).to_contain_text("near the library")
        # Email addresses are never shown in a chat (NFR5)
        self.assertNotIn(aarav.email, diya_page.content())
        self.assertNoPageErrors(diya_page)

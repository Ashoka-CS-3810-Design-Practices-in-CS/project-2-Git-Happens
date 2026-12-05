"""T4: the whole story, in the browser, with two people (FR2, FR8, FR9, FR10).

Diya loses her earphones and reports them. Aarav finds them and reports them
too, and the app suggests the match by itself (X3). Aarav also tries "This
may be your item" and is told the match is already there (ER6). Diya accepts
the match, they chat to arrange the handover, Diya taps "I got it back" and
Aarav taps "I handed it over" (L3): both reports are recovered and the chat
becomes read-only.
"""
import re

from matching.models import MatchSuggestion
from messaging.models import Conversation
from reports.models import Report

from .base import BrowserTestCase, expect


class LostToRecoveredTests(BrowserTestCase):
    timeout_ms = 25_000   # the chat checks for new messages every 10 to 15 seconds

    def test_lost_and_found_reports_match_chat_and_recover(self):
        diya, aarav = self.user("Diya"), self.user("Aarav")
        d = self.page_for(diya)
        a = self.page_for(aarav)

        # 1. Diya reports what she lost
        self.go(d, "/reports/new/")
        self.fill_report_form(d, "LOST", "Black JBL earphones")
        d.get_by_role("button", name="Post report").click()
        expect(d.get_by_role("heading", name="Black JBL earphones")).to_be_visible()
        lost = Report.objects.get(title="Black JBL earphones")

        # 2. Aarav reports what he found
        self.go(a, "/reports/new/")
        self.fill_report_form(a, "FOUND", "Earphones in a black case")
        a.get_by_label("Where is the item now?").fill("Library front desk")
        a.get_by_role("button", name="Post report").click()
        expect(a.get_by_role("heading", name="Earphones in a black case")).to_be_visible()
        found = Report.objects.get(title="Earphones in a black case")

        # The app matched them as soon as Aarav's report was saved (FR8, X3)
        match = MatchSuggestion.objects.get(lost_report=lost, found_report=found)
        self.assertEqual(match.source, MatchSuggestion.Source.SYSTEM)

        # 3. Aarav sees Diya's report and says "This may be your item";
        # the pair is already suggested, so he is told so (ER6)
        self.go(a, f"/reports/{lost.pk}/")
        a.get_by_role("link", name="This may be your item").click()
        a.get_by_label(re.compile("Earphones in a black case")).check()
        a.get_by_role("button", name="Send to the owner").click()
        expect(a.locator(".msg").first).to_contain_text("already been suggested")

        # 4. Diya sees the possible match and accepts it
        self.go(d, f"/reports/{lost.pk}/")
        d.get_by_role("link", name=re.compile(r"Possible matches \(1\)")).click()
        expect(d.locator(".match-card")).to_contain_text("Earphones in a black case")
        d.get_by_role("button", name="Yes, Earphones in a black case is mine").click()
        lost.refresh_from_db()
        found.refresh_from_db()
        self.assertEqual(lost.status, "RECOVERY_IN_PROGRESS")
        self.assertEqual(found.status, "RECOVERY_IN_PROGRESS")

        # 5. A chat opened; they arrange the handover
        d.get_by_role("link", name="Open the chat").click()
        d.wait_for_url(re.compile(r"/chats/\d+/$"))   # waits until the chat script is ready
        chat = Conversation.objects.get(report=lost)
        d.get_by_placeholder("Write a message…").fill("That's mine! Can I pick it up at 5?")
        d.keyboard.press("Enter")
        expect(d.locator("#chat-log")).to_contain_text("pick it up at 5")

        self.go(a, "/chats/")
        a.get_by_role("link", name=re.compile("Black JBL earphones")).first.click()
        a.wait_for_url(re.compile(r"/chats/\d+/$"))
        expect(a.locator("#chat-log")).to_contain_text("pick it up at 5")
        a.get_by_placeholder("Write a message…").fill("Yes, I'll be at the library desk.")
        a.keyboard.press("Enter")
        expect(d.locator("#chat-log")).to_contain_text("library desk")   # arrives by itself

        # 6. Diya gets it back and says so; Aarav confirms he handed it over
        self.go(d, f"/reports/{lost.pk}/")
        d.get_by_role("button", name="I got it back").click()
        expect(d.locator(".msg").first).to_contain_text("asked the finder")
        lost.refresh_from_db()
        self.assertEqual(lost.status, "RECOVERY_IN_PROGRESS")   # waits for the finder

        self.go(a, f"/reports/{found.pk}/")
        a.get_by_role("button", name="I handed it over").click()
        expect(a.locator(".detail-top")).to_contain_text("Recovered")

        self.go(d, f"/reports/{lost.pk}/")
        expect(d.locator(".detail-top")).to_contain_text("Recovered")
        lost.refresh_from_db()
        found.refresh_from_db()
        chat.refresh_from_db()
        self.assertEqual((lost.status, found.status), ("RECOVERED", "RECOVERED"))
        self.assertEqual(chat.status, Conversation.Status.READ_ONLY)

        # 7. The chat is now read-only for Aarav: no box to type in, and the
        # history (with the status change) is kept
        self.go(a, f"/chats/{chat.pk}/")
        expect(a.locator("#chat-status")).to_be_visible()
        expect(a.get_by_placeholder("Write a message…")).to_have_count(0)
        self.assertEqual(lost.status_history.order_by("pk").last().to_status, "RECOVERED")

        self.assertNoPageErrors(d)
        self.assertNoPageErrors(a)

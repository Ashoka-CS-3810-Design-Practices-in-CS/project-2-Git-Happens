"""White-box tests for the status rules (T1: L1, L2, L4, ER7, ER8)."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from matching import services as matching
from matching.models import MatchSuggestion
from messaging.models import Conversation
from reports import expiry, services
from reports.models import Report
from reports.testing import make_report, make_user

S = Report.Status


class TransitionTableTests(TestCase):  # L1
    def test_every_arrow_of_the_state_diagram_is_allowed(self):
        arrows = [("OPEN", "MATCH_PENDING"), ("MATCH_PENDING", "OPEN"),
                  ("MATCH_PENDING", "RECOVERY_IN_PROGRESS"), ("RECOVERY_IN_PROGRESS", "OPEN"),
                  ("RECOVERY_IN_PROGRESS", "RECOVERED"), ("OPEN", "RECOVERED"),
                  ("MATCH_PENDING", "RECOVERED"), ("OPEN", "CLOSED"),
                  ("MATCH_PENDING", "CLOSED"), ("RECOVERY_IN_PROGRESS", "CLOSED"),
                  ("OPEN", "EXPIRED"), ("MATCH_PENDING", "EXPIRED"), ("EXPIRED", "OPEN")]
        for old, new in arrows:
            self.assertTrue(services.can_move(old, new), f"{old} -> {new}")

    def test_finished_reports_cannot_move(self):
        for old in ("RECOVERED", "CLOSED"):
            for new in S.values:
                self.assertFalse(services.can_move(old, new), f"{old} -> {new}")

    def test_other_moves_are_refused(self):
        for old, new in [("RECOVERY_IN_PROGRESS", "EXPIRED"), ("EXPIRED", "RECOVERED"),
                         ("RECOVERY_IN_PROGRESS", "MATCH_PENDING"), ("OPEN", "OPEN")]:
            self.assertFalse(services.can_move(old, new), f"{old} -> {new}")

    def test_refused_move_changes_nothing(self):  # ER8
        r = make_report(status="RECOVERED")
        with self.assertRaises(services.ReportError) as e:
            services.change_status(r, S.OPEN, None)
        self.assertEqual(e.exception.code, "ER8")
        r.refresh_from_db()
        self.assertEqual(r.status, "RECOVERED")
        self.assertFalse(r.status_history.exists())

    def test_match_states(self):
        m = MatchSuggestion.objects.create(lost_report=make_report("LOST"),
                                           found_report=make_report("FOUND"), score="0.5")
        matching.set_match_status(m, "REJECTED")
        with self.assertRaises(matching.MatchError):
            matching.set_match_status(m, "ACCEPTED")   # a crossed-out match stays crossed out


class WithdrawTests(TestCase):  # L1: a finished report takes its matches with it
    def setUp(self):
        self.owner, self.finder = make_user(), make_user()
        self.lost = make_report("LOST", owner=self.owner, status="MATCH_PENDING")
        self.found = make_report("FOUND", owner=self.finder, status="MATCH_PENDING")
        self.match = MatchSuggestion.objects.create(lost_report=self.lost,
                                                    found_report=self.found, score="0.8")

    def test_closing_withdraws_and_reopens_the_other_report(self):
        services.close_report(self.owner, self.lost)
        self.match.refresh_from_db()
        self.found.refresh_from_db()
        self.assertEqual(self.match.status, "WITHDRAWN")
        self.assertEqual(self.found.status, "OPEN")

    def test_other_report_keeps_waiting_if_it_has_other_suggestions(self):
        MatchSuggestion.objects.create(lost_report=make_report("LOST"),
                                       found_report=self.found, score="0.6")
        services.close_report(self.owner, self.lost)
        self.found.refresh_from_db()
        self.assertEqual(self.found.status, "MATCH_PENDING")

    def test_closing_during_a_handover_cancels_it(self):  # ER7
        _, chat = matching.accept(self.owner, self.match.pk)
        services.close_report(self.owner, self.lost)
        self.found.refresh_from_db()
        chat.refresh_from_db()
        self.assertEqual(self.found.status, "OPEN")
        self.assertEqual(chat.status, "READ_ONLY")

    def test_rejecting_the_last_suggestion_reopens_both(self):
        matching.reject(self.owner, self.match.pk)
        for r in (self.lost, self.found):
            r.refresh_from_db()
            self.assertEqual(r.status, "OPEN")

    def test_moderator_removal_withdraws_too(self):
        from moderation import services as moderation
        from moderation.models import Flag
        mod = make_user(role="MODERATOR")
        flag = Flag.objects.create(reporter=self.owner, report=self.found, reason="SPAM")
        moderation.decide(mod, flag.pk, "REMOVED", "Advert")
        self.match.refresh_from_db()
        self.lost.refresh_from_db()
        self.assertEqual(self.match.status, "WITHDRAWN")
        self.assertEqual(self.lost.status, "OPEN")


class ExpiryTests(TestCase):  # L4, NFR4
    def setUp(self):
        self.owner = make_user()
        self.report = make_report(owner=self.owner)
        self.chat = Conversation.objects.create(report=self.report)

    def idle(self, days):
        Report.objects.filter(pk=self.report.pk).update(
            last_activity_at=timezone.now() - timedelta(days=days))

    def test_90_days_without_activity_expires(self):
        self.idle(91)
        self.assertEqual(expiry.expire_due(), 1)
        self.report.refresh_from_db()
        self.chat.refresh_from_db()
        self.assertEqual(self.report.status, "EXPIRED")
        self.assertEqual(self.chat.status, "READ_ONLY")
        h = self.report.status_history.last()
        self.assertEqual((h.to_status, h.changed_by), ("EXPIRED", None))

    def test_89_days_is_not_yet(self):  # boundary
        self.idle(89)
        self.assertEqual(expiry.expire_due(), 0)

    def test_handover_in_progress_never_expires(self):
        self.report.status = "RECOVERY_IN_PROGRESS"
        self.report.save()
        self.idle(200)
        self.assertEqual(expiry.expire_due(), 0)

    def test_command(self):
        self.idle(100)
        out = StringIO()
        call_command("expire_reports", stdout=out)
        self.assertIn("1 report(s) expired", out.getvalue())

    def test_owner_can_reopen(self):
        self.idle(91)
        expiry.expire_due()
        with self.captureOnCommitCallbacks(execute=True):
            services.reopen_report(self.owner, self.report)
        self.report.refresh_from_db()
        self.chat.refresh_from_db()
        self.assertEqual(self.report.status, "OPEN")
        self.assertEqual(self.chat.status, "OPEN")

    def test_only_the_owner_can_reopen(self):  # ER4
        self.idle(91)
        expiry.expire_due()
        with self.assertRaises(services.ReportError) as e:
            services.reopen_report(make_user(), self.report)
        self.assertEqual(e.exception.code, "ER4")

    def test_reopen_button(self):
        self.idle(91)
        expiry.expire_due()
        self.client.force_login(self.owner)
        r = self.client.get(reverse("reports:detail", args=[self.report.pk]))
        self.assertContains(r, "Reopen report")
        self.client.post(reverse("reports:reopen", args=[self.report.pk]))
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, "OPEN")

"""White-box and page tests for the two-step handover (T1: L3, FR10, ER4, ER8)."""
from django.test import TestCase
from django.urls import reverse

from matching import services as matching
from matching.models import MatchSuggestion
from messaging.models import Conversation
from recovery import services
from recovery.models import RecoveryRecord
from reports import services as reports
from reports.testing import make_report, make_user


class HandoverRuleTests(TestCase):
    def setUp(self):
        self.owner, self.finder = make_user(), make_user()
        self.lost = make_report("LOST", owner=self.owner, status="MATCH_PENDING")
        self.found = make_report("FOUND", owner=self.finder)
        self.match = MatchSuggestion.objects.create(lost_report=self.lost,
                                                    found_report=self.found, score="0.8")
        _, self.chat = matching.accept(self.owner, self.match.pk)

    def refresh(self):
        for obj in (self.lost, self.found, self.match, self.chat):
            obj.refresh_from_db()

    def test_owner_alone_is_not_enough(self):
        self.assertFalse(services.owner_confirms(self.owner, self.lost.pk))
        self.refresh()
        self.assertEqual(self.lost.status, "RECOVERY_IN_PROGRESS")
        self.assertIsNotNone(RecoveryRecord.objects.get().owner_confirmed_at)

    def test_both_confirm_and_it_is_recovered(self):  # FR10
        services.owner_confirms(self.owner, self.lost.pk)
        self.assertTrue(services.finder_confirms(self.finder, self.found.pk, "Library desk"))
        self.refresh()
        self.assertEqual((self.lost.status, self.found.status), ("RECOVERED", "RECOVERED"))
        self.assertEqual(self.match.status, "CONFIRMED")
        self.assertEqual(self.chat.status, Conversation.Status.READ_ONLY)
        record = RecoveryRecord.objects.get()
        self.assertTrue(record.is_complete)
        self.assertEqual((record.found_report, record.match, record.handover_place),
                         (self.found, self.match, "Library desk"))

    def test_either_order(self):
        self.assertFalse(services.finder_confirms(self.finder, self.lost.pk))
        self.assertTrue(services.owner_confirms(self.owner, self.found.pk))
        self.refresh()
        self.assertEqual(self.lost.status, "RECOVERED")

    def test_confirming_twice_is_harmless(self):
        services.owner_confirms(self.owner, self.lost.pk)
        self.assertFalse(services.owner_confirms(self.owner, self.lost.pk))

    def test_cancel_puts_both_back_to_open(self):  # UC4 alternative
        services.owner_confirms(self.owner, self.lost.pk)
        services.cancel(self.finder, self.found.pk)
        self.refresh()
        self.assertEqual((self.lost.status, self.found.status), ("OPEN", "OPEN"))
        self.assertEqual(self.match.status, "WITHDRAWN")
        self.assertEqual(self.chat.status, Conversation.Status.READ_ONLY)
        self.assertFalse(RecoveryRecord.objects.exists())

    def test_only_the_two_people(self):  # ER4
        with self.assertRaises(services.RecoveryError) as e:
            services.owner_confirms(make_user(), self.lost.pk)
        self.assertEqual(e.exception.code, "ER4")
        with self.assertRaises(services.RecoveryError) as e:
            services.owner_confirms(self.finder, self.lost.pk)   # finder can't say "I got it back"
        self.assertEqual(e.exception.code, "ER4")

    def test_after_it_is_finished_nothing_more_happens(self):  # ER8
        services.owner_confirms(self.owner, self.lost.pk)
        services.finder_confirms(self.finder, self.lost.pk)
        with self.assertRaises(services.RecoveryError) as e:
            services.cancel(self.owner, self.lost.pk)
        self.assertEqual(e.exception.code, "ER8")

    def test_old_got_it_back_button_does_the_owner_half(self):
        reports.mark_recovered(self.owner, self.lost)
        self.refresh()
        self.assertEqual(self.lost.status, "RECOVERY_IN_PROGRESS")
        self.assertIsNotNone(RecoveryRecord.objects.get().owner_confirmed_at)

    def test_recovered_without_the_app_keeps_a_record(self):
        lost2 = make_report("LOST", owner=self.owner)
        reports.mark_recovered(self.owner, lost2)
        lost2.refresh_from_db()
        self.assertEqual(lost2.status, "RECOVERED")
        self.assertTrue(RecoveryRecord.objects.get(lost_report=lost2).is_complete)


class HandoverPageTests(TestCase):
    def setUp(self):
        self.owner, self.finder = make_user(), make_user()
        self.lost = make_report("LOST", owner=self.owner, status="MATCH_PENDING")
        self.found = make_report("FOUND", owner=self.finder)
        match = MatchSuggestion.objects.create(lost_report=self.lost,
                                               found_report=self.found, score="0.8")
        matching.accept(self.owner, match.pk)

    def test_owner_and_finder_see_their_buttons(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("reports:detail", args=[self.lost.pk]))
        self.assertContains(r, "I got it back")
        self.assertContains(r, "Cancel the handover")
        self.assertNotContains(r, "I handed it over")
        self.client.force_login(self.finder)
        r = self.client.get(reverse("reports:detail", args=[self.found.pk]))
        self.assertContains(r, "I handed it over")

    def test_strangers_see_no_handover(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("reports:detail", args=[self.lost.pk]))
        self.assertNotContains(r, "Handover")

    def test_both_buttons_finish_it(self):
        self.client.force_login(self.owner)
        r = self.client.post(reverse("recovery:owner_confirms", args=[self.lost.pk]))
        self.assertRedirects(r, reverse("reports:detail", args=[self.lost.pk]))
        self.client.force_login(self.finder)
        r = self.client.post(reverse("recovery:finder_confirms", args=[self.found.pk]), follow=True)
        self.assertContains(r, "Both reports are now marked recovered")
        self.lost.refresh_from_db()
        self.assertEqual(self.lost.status, "RECOVERED")

    def test_stranger_post_is_refused(self):  # ER4
        self.client.force_login(make_user())
        r = self.client.post(reverse("recovery:cancel", args=[self.lost.pk]), follow=True)
        self.assertContains(r, "Only the owner and the finder")
        self.lost.refresh_from_db()
        self.assertEqual(self.lost.status, "RECOVERY_IN_PROGRESS")

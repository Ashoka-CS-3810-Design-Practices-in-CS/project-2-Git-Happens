from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from matching.models import MatchSuggestion
from reports.testing import make_report


class MatchSuggestionTests(TestCase):
    def setUp(self):
        self.lost = make_report("LOST")
        self.found = make_report("FOUND")

    def test_same_pair_can_only_be_saved_once(self):  # ER6
        MatchSuggestion.objects.create(lost_report=self.lost, found_report=self.found,
                                       score="0.700")
        with self.assertRaises(IntegrityError):
            MatchSuggestion.objects.create(lost_report=self.lost, found_report=self.found,
                                           score="0.500")

    def test_score_must_be_between_0_and_1(self):
        for bad in ("1.200", "-0.100"):
            with self.subTest(score=bad), self.assertRaises(IntegrityError), \
                    transaction.atomic():
                MatchSuggestion.objects.create(lost_report=self.lost,
                                               found_report=self.found, score=bad)

    def test_report_cannot_match_itself(self):
        with self.assertRaises(IntegrityError):
            MatchSuggestion.objects.create(lost_report=self.lost, found_report=self.lost,
                                           score="0.500")

    def test_lost_and_found_sides_must_be_the_right_type(self):
        m = MatchSuggestion(lost_report=self.found, found_report=self.lost, score="0.5")
        with self.assertRaises(ValidationError):
            m.full_clean()

    def test_new_suggestion_starts_as_suggested(self):
        m = MatchSuggestion.objects.create(lost_report=self.lost, found_report=self.found,
                                           score="0.450", reasons=["Same category"])
        self.assertEqual(m.status, MatchSuggestion.Status.SUGGESTED)
        self.assertEqual(m.source, MatchSuggestion.Source.SYSTEM)


# ---------------------------------------------------------------------------
# Possible matches page and its rules (X5, with the parts of L2 and X4 it needs)
from django.urls import reverse

from matching import services
from messaging.models import Conversation
from reports.testing import make_user


class MatchRuleTests(TestCase):
    def setUp(self):
        self.owner, self.finder = make_user(), make_user()
        self.lost = make_report("LOST", owner=self.owner)
        self.found = make_report("FOUND", owner=self.finder)
        self.match = MatchSuggestion.objects.create(lost_report=self.lost, found_report=self.found,
                                                    score="0.800", reasons=["Same category"])
        self.lost.status = "MATCH_PENDING"
        self.lost.save()

    def test_accept_moves_both_reports_and_opens_a_chat(self):  # FR8
        services.accept(self.owner, self.match.pk)
        self.lost.refresh_from_db()
        self.found.refresh_from_db()
        self.assertEqual((self.lost.status, self.found.status),
                         ("RECOVERY_IN_PROGRESS", "RECOVERY_IN_PROGRESS"))
        chat = Conversation.objects.get(match=self.match)
        self.assertEqual(set(chat.participants.all()), {self.owner, self.finder})

    def test_only_the_owner_can_accept(self):  # ER4
        with self.assertRaises(services.MatchError) as e:
            services.accept(self.finder, self.match.pk)
        self.assertEqual(e.exception.code, "ER4")

    def test_cannot_accept_twice_or_after_the_report_moved_on(self):  # ER8
        services.accept(self.owner, self.match.pk)
        with self.assertRaises(services.MatchError):
            services.accept(self.owner, self.match.pk)
        other = MatchSuggestion.objects.create(lost_report=self.lost,
                                               found_report=make_report("FOUND"), score="0.5")
        with self.assertRaises(services.MatchError) as e:
            services.accept(self.owner, other.pk)
        self.assertEqual(e.exception.code, "ER8")

    def test_reject_hides_it_and_reopens_the_report(self):
        services.reject(self.owner, self.match.pk)
        self.assertEqual(list(services.suggestions_for(self.lost)), [])
        self.lost.refresh_from_db()
        self.assertEqual(self.lost.status, "OPEN")

    def test_at_most_five_best_first(self):
        for i in range(6):
            MatchSuggestion.objects.create(lost_report=self.lost, found_report=make_report("FOUND"),
                                           score=f"0.{i + 1}00")
        shown = list(services.suggestions_for(self.lost))
        self.assertEqual(len(shown), 5)
        self.assertEqual(shown[0], self.match)  # 0.8 is the highest

    def test_this_may_be_your_item(self):  # FR7
        lost2 = make_report("LOST", owner=self.owner)
        m = services.flag_as_possible_match(self.finder, lost2.pk, self.found.pk)
        self.assertEqual((m.source, m.suggested_by), ("USER", self.finder))
        lost2.refresh_from_db()
        self.assertEqual(lost2.status, "MATCH_PENDING")

    def test_same_pair_cannot_be_flagged_twice(self):  # ER6
        with self.assertRaises(services.MatchError) as e:
            services.flag_as_possible_match(self.finder, self.lost.pk, self.found.pk)
        self.assertEqual(e.exception.code, "ER6")

    def test_cannot_flag_with_someone_elses_found_report(self):
        with self.assertRaises(services.MatchError) as e:
            services.flag_as_possible_match(make_user(), self.lost.pk, self.found.pk)
        self.assertEqual(e.exception.code, "ER4")


class MatchPageTests(TestCase):
    def setUp(self):
        self.owner, self.finder = make_user(), make_user()
        self.lost = make_report("LOST", owner=self.owner, title="Blue bottle")
        self.found = make_report("FOUND", owner=self.finder, title="Steel bottle")
        self.match = MatchSuggestion.objects.create(
            lost_report=self.lost, found_report=self.found, score="0.780",
            reasons=["Same category", "Found 4 hours after it was lost"])

    def test_owner_sees_score_reasons_and_buttons(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("matching:possible", args=[self.lost.pk]))
        for text in ("Steel bottle", "78%", "Found 4 hours after it was lost",
                     "That's mine", "Not mine"):
            self.assertContains(r, text)

    def test_finder_sees_it_without_buttons(self):
        self.client.force_login(self.finder)
        r = self.client.get(reverse("matching:possible", args=[self.found.pk]))
        self.assertContains(r, "Blue bottle")
        self.assertContains(r, "Waiting for the owner")
        self.assertNotContains(r, "Not mine")

    def test_strangers_cannot_open_it(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("matching:possible", args=[self.lost.pk]))
        self.assertEqual(r.status_code, 404)

    def test_tick_and_cross_buttons(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("matching:accept", args=[self.match.pk]))
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, "ACCEPTED")
        other = MatchSuggestion.objects.create(lost_report=make_report("LOST", owner=self.owner),
                                               found_report=make_report("FOUND"), score="0.5")
        self.client.post(reverse("matching:reject", args=[other.pk]))
        other.refresh_from_db()
        self.assertEqual(other.status, "REJECTED")

    def test_empty_page_says_so(self):
        self.client.force_login(self.owner)
        lonely = make_report("LOST", owner=self.owner)
        r = self.client.get(reverse("matching:possible", args=[lonely.pk]))
        self.assertContains(r, "No likely matches yet")

    def test_flag_button_on_someone_elses_lost_report(self):
        self.client.force_login(self.finder)
        lost2 = make_report("LOST", owner=self.owner)
        r = self.client.get(reverse("reports:detail", args=[lost2.pk]))
        self.assertContains(r, "This may be your item")
        r = self.client.post(reverse("matching:flag", args=[lost2.pk]),
                             {"found_report": self.found.pk})
        self.assertRedirects(r, reverse("reports:detail", args=[lost2.pk]))
        self.assertTrue(MatchSuggestion.objects.filter(lost_report=lost2, source="USER").exists())

    def test_owner_sees_the_matches_link_with_a_count(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("reports:detail", args=[self.lost.pk]))
        self.assertContains(r, "Possible matches (1)")
        self.assertNotContains(r, "This may be your item")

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

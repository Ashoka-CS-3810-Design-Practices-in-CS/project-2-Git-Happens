"""White-box tests for running matching (T1: X3, FR6, FR8, ER5)."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from maps.models import PATH_STEP, PathPoint
from matching import runner
from matching.models import MatchSuggestion
from reports import services
from reports.models import Category, Report
from reports.testing import make_report, make_user


def report_data(kind, title, description, **changes):
    start = timezone.now() - timedelta(hours=3)
    d = {"report_type": kind, "title": title, "description": description,
         "category": Category.objects.get_or_create(name="Water bottles")[0],
         "event_start": start, "event_end": start + timedelta(hours=1),
         "latitude": "28.945000", "longitude": "77.105000"}
    d.update(changes)
    return d


class RunMatchingTests(TestCase):
    def setUp(self):
        self.owner, self.finder = make_user(), make_user()
        self.lost = make_report("LOST", owner=self.owner, title="Blue Milton bottle",
                                description="Steel bottle with a cat sticker")

    def found(self, **extra):
        fields = dict(owner=self.finder, title="Blue steel bottle",
                      description="Found a steel bottle with a cat sticker")
        fields.update(extra)
        return make_report("FOUND", **fields)

    def test_close_pair_is_suggested_and_both_wait(self):  # FR8
        found = self.found()
        self.assertEqual(runner.run_matching(found.pk), 1)
        m = MatchSuggestion.objects.get()
        self.assertEqual((m.lost_report, m.found_report, m.source), (self.lost, found, "SYSTEM"))
        self.assertGreaterEqual(m.score, 0.4)
        self.assertIn("Same category", m.reasons)
        for r in (self.lost, found):
            r.refresh_from_db()
            self.assertEqual(r.status, "MATCH_PENDING")
            self.assertEqual(r.status_history.last().note, "Possible match suggested by the app")

    def test_works_from_either_side(self):
        self.found()
        self.assertEqual(runner.run_matching(self.lost.pk), 1)

    def test_own_reports_are_never_matched(self):
        self.found(owner=self.owner)
        self.assertEqual(runner.run_matching(self.lost.pk), 0)

    def test_other_category_is_not_a_candidate(self):
        self.found(category=Category.objects.get_or_create(name="Keys")[0])
        self.assertEqual(runner.run_matching(self.lost.pk), 0)

    def test_far_away_and_unrelated_is_not_suggested(self):  # below 0.40
        self.found(title="Black umbrella", description="Folding umbrella",
                   latitude="28.955000", event_start=timezone.now() - timedelta(days=20),
                   event_end=timezone.now() - timedelta(days=20))
        self.assertEqual(runner.run_matching(self.lost.pk), 0)
        self.lost.refresh_from_db()
        self.assertEqual(self.lost.status, "OPEN")

    def test_found_near_the_visited_path(self):  # FR6: the path counts
        far = "28.951000"   # about 670 m north of the lost pin
        found = self.found(latitude=far)
        self.assertEqual(runner.run_matching(found.pk), 0)
        PathPoint.objects.create(report=self.lost, position=PATH_STEP,
                                 latitude=far, longitude="77.105000")
        self.assertEqual(runner.run_matching(found.pk), 1)
        self.assertTrue(any("visited path" in r for r in MatchSuggestion.objects.get().reasons))

    def test_finished_or_hidden_reports_are_skipped(self):
        self.found(status="RECOVERED")
        self.found(is_hidden=True)
        self.assertEqual(runner.run_matching(self.lost.pk), 0)

    def test_at_most_five_saved(self):
        for _ in range(7):
            self.found()
        self.assertEqual(runner.run_matching(self.lost.pk), 5)

    def test_crossed_out_pair_is_never_suggested_again(self):
        found = self.found()
        MatchSuggestion.objects.create(lost_report=self.lost, found_report=found,
                                       score="0.5", status="REJECTED")
        self.assertEqual(runner.run_matching(self.lost.pk), 0)
        self.assertEqual(MatchSuggestion.objects.get().status, "REJECTED")

    def test_running_twice_adds_nothing_new(self):
        self.found()
        runner.run_matching(self.lost.pk)
        self.assertEqual(runner.run_matching(self.lost.pk), 0)
        self.assertEqual(MatchSuggestion.objects.count(), 1)


class AfterSaveTests(TestCase):  # X3: runs after the save is committed
    def setUp(self):
        self.owner, self.finder = make_user(), make_user()
        with self.captureOnCommitCallbacks(execute=True):
            self.lost = services.create_report(self.owner, report_data(
                "LOST", "Blue Milton bottle", "Steel bottle with a cat sticker"))

    def test_new_report_is_matched_straight_away(self):
        with self.captureOnCommitCallbacks(execute=True):
            found = services.create_report(self.finder, report_data(
                "FOUND", "Blue steel bottle", "Steel bottle, cat sticker"))
        self.assertTrue(MatchSuggestion.objects.filter(found_report=found).exists())
        found.refresh_from_db()
        self.assertFalse(found.needs_matching)

    def test_failure_keeps_the_report_and_the_retry_finds_it(self):  # ER5
        with mock.patch("matching.runner.find_matches", side_effect=RuntimeError("boom")), \
                self.assertLogs("matching.runner", level="ERROR"), \
                self.captureOnCommitCallbacks(execute=True):
            found = services.create_report(self.finder, report_data(
                "FOUND", "Blue steel bottle", "Steel bottle, cat sticker"))
        found.refresh_from_db()
        self.assertEqual(found.status, "OPEN")       # saved, not blocked
        self.assertTrue(found.needs_matching)        # marked for the retry job
        self.assertFalse(MatchSuggestion.objects.exists())

        done, failed = runner.retry_pending()
        self.assertEqual((done, failed), (1, 0))
        found.refresh_from_db()
        self.assertFalse(found.needs_matching)
        self.assertTrue(MatchSuggestion.objects.filter(found_report=found).exists())

    def test_editing_the_description_runs_matching_again(self):
        found = make_report("FOUND", owner=self.finder, title="Umbrella",
                            description="Black umbrella")
        with self.captureOnCommitCallbacks(execute=True):
            services.edit_report(self.finder, found, report_data(
                "FOUND", "Blue steel bottle", "Steel bottle, cat sticker"))
        self.assertTrue(MatchSuggestion.objects.filter(found_report=found).exists())

    def test_retry_command(self):
        from io import StringIO

        from django.core.management import call_command
        Report.objects.filter(pk=self.lost.pk).update(needs_matching=True)
        out = StringIO()
        call_command("retry_matching", stdout=out)
        self.assertIn("1 report(s)", out.getvalue())

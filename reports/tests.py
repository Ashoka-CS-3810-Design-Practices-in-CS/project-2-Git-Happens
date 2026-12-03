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
        self.assertEqual(get_user_model().objects.filter(username__startswith="demo_").count(), 3)
        self.assertEqual(Report.objects.count(), 9)
        self.assertTrue(MatchSuggestion.objects.filter(status="SUGGESTED").exists())
        self.assertTrue(MatchSuggestion.objects.filter(status="ACCEPTED").exists())
        self.assertTrue(RecoveryRecord.objects.get().is_complete)
        self.assertEqual(Flag.objects.filter(status="PENDING").count(), 1)

    def test_running_it_twice_gives_the_same_set(self):
        self.load()
        self.load()
        self.assertEqual(Report.objects.count(), 9)

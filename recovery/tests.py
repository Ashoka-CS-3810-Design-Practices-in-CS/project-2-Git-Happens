from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from recovery.models import RecoveryRecord
from reports.testing import make_report


class RecoveryRecordTests(TestCase):
    def setUp(self):
        self.lost = make_report("LOST")
        self.record = RecoveryRecord.objects.create(lost_report=self.lost,
                                                    found_report=make_report("FOUND"))

    def test_not_complete_until_both_confirm(self):
        self.assertFalse(self.record.is_complete)
        self.record.owner_confirmed_at = timezone.now()
        self.assertFalse(self.record.is_complete)
        self.record.finder_confirmed_at = timezone.now()
        self.assertTrue(self.record.is_complete)

    def test_one_record_per_lost_report(self):
        with self.assertRaises(IntegrityError):
            RecoveryRecord.objects.create(lost_report=self.lost)

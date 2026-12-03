from django.db import IntegrityError, transaction
from django.test import TestCase

from messaging.models import Conversation, Message
from moderation.models import Flag
from reports.testing import make_report, make_user


class FlagTableTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.report = make_report()
        chat = Conversation.objects.create(report=self.report)
        self.message = Message.objects.create(conversation=chat, sender=self.user, body="hi")

    def test_flag_on_a_report_starts_pending(self):
        f = Flag.objects.create(reporter=self.user, report=self.report,
                                reason=Flag.Reason.SPAM)
        self.assertEqual(f.status, Flag.Status.PENDING)

    def test_flag_on_a_message_is_allowed(self):
        Flag.objects.create(reporter=self.user, message=self.message,
                            reason=Flag.Reason.OFFENSIVE)

    def test_flag_needs_exactly_one_target(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Flag.objects.create(reporter=self.user, reason=Flag.Reason.OTHER)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Flag.objects.create(reporter=self.user, report=self.report,
                                message=self.message, reason=Flag.Reason.OTHER)

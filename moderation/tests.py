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


# ---- MO1 / MO2: flagging and the moderator queue ---------------------------
from django.core import mail
from django.urls import reverse

from accounts.models import User
from maps.services import reports_for_map
from messaging import services as chat
from moderation import services as mod
from reports.models import Report
from reports.services import can_view


class FlagRuleTests(TestCase):
    def setUp(self):
        self.owner, self.viewer = make_user(), make_user()
        self.mod = make_user(role=User.Role.MODERATOR)
        self.report = make_report(owner=self.owner)

    def test_cannot_flag_own_report(self):
        with self.assertRaises(mod.ModerationError):
            mod.flag_report(self.owner, self.report, Flag.Reason.SPAM)

    def test_cannot_flag_twice_while_waiting(self):
        mod.flag_report(self.viewer, self.report, Flag.Reason.SPAM)
        with self.assertRaises(mod.ModerationError) as e:
            mod.flag_report(self.viewer, self.report, Flag.Reason.SPAM)
        self.assertEqual(e.exception.code, "DUP")

    def test_only_chat_members_flag_messages(self):
        c = chat.start_chat(self.viewer, self.report)
        m = chat.send(self.owner, c, "hello")
        with self.assertRaises(mod.ModerationError):
            mod.flag_message(make_user(), m, Flag.Reason.OFFENSIVE)
        with self.assertRaises(mod.ModerationError):
            mod.flag_message(self.owner, m, Flag.Reason.OFFENSIVE)  # own message
        mod.flag_message(self.viewer, m, Flag.Reason.OFFENSIVE)

    def test_members_cannot_decide(self):
        f = mod.flag_report(self.viewer, self.report, Flag.Reason.SPAM)
        with self.assertRaises(mod.ModerationError) as e:
            mod.decide(self.viewer, f.pk, Flag.Status.HIDDEN, "spam")
        self.assertEqual(e.exception.code, "ER4")

    def test_hide_needs_a_reason(self):
        f = mod.flag_report(self.viewer, self.report, Flag.Reason.SPAM)
        with self.assertRaises(mod.ModerationError):
            mod.decide(self.mod, f.pk, Flag.Status.HIDDEN, "  ")

    def test_keep_leaves_report_visible(self):
        f = mod.flag_report(self.viewer, self.report, Flag.Reason.SPAM)
        mod.decide(self.mod, f.pk, Flag.Status.KEPT, "")
        f.refresh_from_db()
        self.assertEqual(f.status, Flag.Status.KEPT)
        self.assertTrue(can_view(self.viewer, self.report))
        self.assertEqual(len(mail.outbox), 0)

    def test_hide_takes_report_off_map_but_owner_still_sees_it(self):
        f = mod.flag_report(self.viewer, self.report, Flag.Reason.SPAM)
        mod.decide(self.mod, f.pk, Flag.Status.HIDDEN, "Advert")
        self.report.refresh_from_db()
        self.assertTrue(self.report.is_hidden)
        self.assertFalse(can_view(self.viewer, self.report))
        self.assertTrue(can_view(self.owner, self.report))
        self.assertTrue(can_view(self.mod, self.report))
        self.assertNotIn(self.report.pk, [r.pk for r in reports_for_map(self.viewer, None)])
        self.assertEqual(mail.outbox[0].to, [self.owner.email])
        self.assertIn("Advert", mail.outbox[0].body)

    def test_remove_closes_report(self):
        f = mod.flag_report(self.viewer, self.report, Flag.Reason.FALSE)
        mod.decide(self.mod, f.pk, Flag.Status.REMOVED, "Fake post")
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, Report.Status.CLOSED)

    def test_one_decision_answers_every_flag_on_the_same_report(self):
        f1 = mod.flag_report(self.viewer, self.report, Flag.Reason.SPAM)
        f2 = mod.flag_report(make_user(), self.report, Flag.Reason.SPAM)
        mod.decide(self.mod, f1.pk, Flag.Status.HIDDEN, "Spam")
        f2.refresh_from_db()
        self.assertEqual(f2.status, Flag.Status.HIDDEN)
        with self.assertRaises(mod.ModerationError) as e:
            mod.decide(self.mod, f2.pk, Flag.Status.KEPT, "")
        self.assertEqual(e.exception.code, "ER8")

    def test_hidden_message_shows_placeholder(self):
        c = chat.start_chat(self.viewer, self.report)
        m = chat.send(self.owner, c, "nasty")
        f = mod.flag_message(self.viewer, m, Flag.Reason.OFFENSIVE)
        mod.decide(self.mod, f.pk, Flag.Status.HIDDEN, "Abusive")
        m.refresh_from_db()
        self.assertTrue(m.is_hidden)
        self.assertNotIn("nasty", chat.serialize(self.viewer, m)["body"])


class ModerationPageTests(TestCase):
    def setUp(self):
        self.owner, self.viewer = make_user(), make_user()
        self.mod = make_user(role=User.Role.MODERATOR)
        self.report = make_report(owner=self.owner, title="Free iPhones click here")

    def test_queue_is_for_moderators_only(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("moderation:queue")).status_code, 404)

    def test_flag_then_decide_through_pages(self):
        self.client.force_login(self.viewer)
        r = self.client.post(reverse("moderation:flag_report", args=[self.report.pk]),
                             {"reason": "SPAM", "details": "advert"})
        self.assertRedirects(r, reverse("reports:detail", args=[self.report.pk]))
        self.client.force_login(self.mod)
        page = self.client.get(reverse("moderation:queue"))
        self.assertContains(page, "Free iPhones click here")
        f = Flag.objects.get()
        self.client.post(reverse("moderation:decide", args=[f.pk]),
                         {"decision": "HIDDEN", "reason": "Advert"})
        f.refresh_from_db()
        self.assertEqual(f.status, Flag.Status.HIDDEN)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("reports:detail", args=[self.report.pk])).status_code, 404)

    def test_flag_chat_message_page(self):
        c = chat.start_chat(self.viewer, self.report)
        m = chat.send(self.owner, c, "rude")
        self.client.force_login(self.viewer)
        self.assertContains(self.client.get(reverse("moderation:flag_chat", args=[c.pk])), "rude")
        self.client.post(reverse("moderation:flag_chat", args=[c.pk]),
                         {"message": m.pk, "reason": "OFFENSIVE"})
        self.assertTrue(Flag.objects.filter(message=m).exists())

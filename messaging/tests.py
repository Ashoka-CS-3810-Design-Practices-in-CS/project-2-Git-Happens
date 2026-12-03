from django.db import IntegrityError
from django.test import TestCase

from messaging.models import Conversation, ConversationParticipant, Message
from reports.testing import make_report, make_user


class ChatTableTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.finder = make_user()
        self.chat = Conversation.objects.create(report=make_report(owner=self.owner))
        for u in (self.owner, self.finder):
            ConversationParticipant.objects.create(conversation=self.chat, user=u)

    def test_both_people_are_in_the_chat(self):
        self.assertEqual(set(self.chat.participants.all()), {self.owner, self.finder})

    def test_a_person_joins_a_chat_only_once(self):
        with self.assertRaises(IntegrityError):
            ConversationParticipant.objects.create(conversation=self.chat, user=self.owner)

    def test_messages_come_back_oldest_first(self):
        Message.objects.create(conversation=self.chat, sender=self.owner, body="first")
        Message.objects.create(conversation=self.chat, sender=self.finder, body="second")
        self.assertEqual([m.body for m in self.chat.messages.all()], ["first", "second"])

    def test_new_chat_is_open(self):
        self.assertEqual(self.chat.status, Conversation.Status.OPEN)


# ---- C2: chat rules and pages ----------------------------------------------
from django.urls import reverse

from messaging import services as chat
from reports.models import Report


class ChatRuleTests(TestCase):
    def setUp(self):
        self.owner, self.finder, self.stranger = make_user(), make_user(), make_user()
        self.report = make_report(owner=self.owner)
        self.chat = chat.start_chat(self.finder, self.report)

    def test_start_chat_puts_owner_and_finder_in(self):
        self.assertEqual(set(self.chat.participants.all()), {self.owner, self.finder})

    def test_starting_again_reuses_the_same_chat(self):
        self.assertEqual(chat.start_chat(self.finder, self.report).pk, self.chat.pk)
        self.assertEqual(Conversation.objects.count(), 1)

    def test_owner_cannot_chat_with_themselves(self):
        with self.assertRaises(chat.ChatError):
            chat.start_chat(self.owner, self.report)

    def test_no_new_chat_on_a_finished_report(self):
        Report.objects.filter(pk=self.report.pk).update(status=Report.Status.CLOSED)
        with self.assertRaises(chat.ChatError) as e:
            chat.start_chat(self.stranger, self.report)
        self.assertEqual(e.exception.code, "ER7")

    def test_outsider_cannot_send(self):
        with self.assertRaises(chat.ChatError) as e:
            chat.send(self.stranger, self.chat, "hi")
        self.assertEqual(e.exception.code, "ER4")

    def test_read_only_chat_refuses_messages(self):
        self.chat.status = Conversation.Status.READ_ONLY
        self.chat.save()
        with self.assertRaises(chat.ChatError) as e:
            chat.send(self.owner, self.chat, "hi")
        self.assertEqual(e.exception.code, "ER7")

    def test_empty_and_too_long_messages_are_refused(self):
        for body in ("   ", "x" * (chat.MAX_LENGTH + 1)):
            with self.assertRaises(chat.ChatError):
                chat.send(self.owner, self.chat, body)

    def test_unread_count_and_mark_read(self):
        chat.send(self.finder, self.chat, "found it?")
        self.assertEqual(chat.unread_count(self.owner, self.chat), 1)
        chat.mark_read(self.owner, self.chat)
        self.assertEqual(chat.unread_count(self.owner, self.chat), 0)

    def test_hidden_message_text_is_replaced(self):
        m = chat.send(self.finder, self.chat, "rude words")
        m.is_hidden = True
        m.save()
        data = chat.serialize(self.owner, m)
        self.assertNotIn("rude", data["body"])
        self.assertTrue(data["hidden"])


class ChatPageTests(TestCase):
    def setUp(self):
        self.owner, self.finder, self.stranger = make_user(), make_user(), make_user()
        self.report = make_report(owner=self.owner)
        self.chat = chat.start_chat(self.finder, self.report)

    def test_outsider_gets_404(self):
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(reverse("messaging:chat", args=[self.chat.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("messaging:new_messages", args=[self.chat.pk])).status_code, 404)

    def test_send_and_poll_by_json(self):
        self.client.force_login(self.finder)
        r = self.client.post(reverse("messaging:send", args=[self.chat.pk]), {"body": "Hello"},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 200)
        first_id = r.json()["message"]["id"]
        chat.send(self.owner, self.chat, "Hi back")
        r = self.client.get(reverse("messaging:new_messages", args=[self.chat.pk]), {"after": first_id})
        self.assertEqual([m["body"] for m in r.json()["messages"]], ["Hi back"])

    def test_read_only_send_gives_409(self):
        self.chat.status = Conversation.Status.READ_ONLY
        self.chat.save()
        self.client.force_login(self.finder)
        r = self.client.post(reverse("messaging:send", args=[self.chat.pk]), {"body": "Hello"},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 409)

    def test_contact_button_opens_chat_and_inbox_lists_it(self):
        other = make_user()
        self.client.force_login(other)
        r = self.client.post(reverse("messaging:start", args=[self.report.pk]))
        new = Conversation.objects.exclude(pk=self.chat.pk).get()
        self.assertRedirects(r, reverse("messaging:chat", args=[new.pk]))
        self.assertContains(self.client.get(reverse("messaging:inbox")), self.report.title)

    def test_finishing_the_report_makes_chat_read_only(self):
        from reports.services import close_report
        close_report(self.owner, self.report)
        self.chat.refresh_from_db()
        self.assertEqual(self.chat.status, Conversation.Status.READ_ONLY)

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

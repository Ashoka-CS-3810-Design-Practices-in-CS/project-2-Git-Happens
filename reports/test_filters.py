"""Tests for search and filters, the browse list and the visibility check
(T1: R5, R6, M1, V1, FR5, FR11)."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from maps.models import Landmark
from messaging.models import Conversation, ConversationParticipant
from reports import visibility
from reports.filters import FilterForm, search
from reports.models import Category
from reports.testing import make_report, make_user


class SearchTests(TestCase):
    def setUp(self):
        self.viewer, self.owner = make_user(), make_user()
        self.keys = Category.objects.get_or_create(name="Keys")[0]
        self.library = Landmark.objects.create(name="Library", kind="LIBRARY",
                                               latitude="28.947000", longitude="77.101000")
        self.bottle = make_report("LOST", owner=self.owner, title="Blue bottle",
                                  landmark=self.library)
        self.keyring = make_report("FOUND", owner=self.owner, title="Keyring", category=self.keys,
                                   description="Two keys", latitude="28.946500")

    def ids(self, **filters):
        return {r.pk for r in search(self.viewer, **filters)}

    def test_type_category_status_and_words(self):
        self.assertEqual(self.ids(type="FOUND"), {self.keyring.pk})
        self.assertEqual(self.ids(category=self.keys), {self.keyring.pk})
        self.assertEqual(self.ids(q="blue"), {self.bottle.pk})
        self.assertEqual(self.ids(q="two keys"), {self.keyring.pk})
        self.bottle.status = "MATCH_PENDING"
        self.bottle.save()
        self.assertEqual(self.ids(status="MATCH_PENDING"), {self.bottle.pk})

    def test_dates_overlap_the_time_window(self):
        today = timezone.localdate()
        self.assertEqual(self.ids(date_from=today - timedelta(days=1)), {self.bottle.pk, self.keyring.pk})
        self.assertEqual(self.ids(date_to=today - timedelta(days=2)), set())

    def test_finished_and_moderator_hidden_reports_are_left_out(self):
        self.keyring.status = "CLOSED"
        self.keyring.save()
        self.bottle.is_hidden = True
        self.bottle.save()
        self.assertEqual(self.ids(), set())
        self.assertEqual({r.pk for r in search(self.owner)}, {self.bottle.pk})  # owner still sees theirs

    def test_landmark_filter_never_reveals_a_hidden_location(self):  # FR11
        self.assertEqual(self.ids(landmark=self.library), {self.bottle.pk})
        self.bottle.location_visibility = "HIDDEN"
        self.bottle.save()
        self.assertEqual(self.ids(landmark=self.library), set())
        self.assertEqual({r.pk for r in search(self.owner, landmark=self.library)}, {self.bottle.pk})

    def test_area_filter_uses_what_others_may_see(self):  # FR11
        box_round_pin = (Decimal("28.9449"), Decimal("77.1049"), Decimal("28.9451"), Decimal("77.1051"))
        self.assertEqual(self.ids(box=box_round_pin), {self.bottle.pk})
        self.bottle.location_visibility = "LANDMARK"
        self.bottle.save()
        # others now find it at the library, not at its exact spot
        self.assertEqual(self.ids(box=box_round_pin), set())
        box_round_library = (Decimal("28.9469"), Decimal("77.1009"), Decimal("28.9471"), Decimal("77.1011"))
        self.assertEqual(self.ids(box=box_round_library), {self.bottle.pk})

    def test_bad_filters_are_ignored_with_a_message(self):
        form = FilterForm({"date_from": "2026-12-05", "date_to": "2026-12-01", "type": "LOST"})
        f = form.filters()
        self.assertNotIn("date_to", f)
        self.assertEqual(f["type"], "LOST")
        self.assertIn("date_to", form.errors)
        self.assertEqual(FilterForm({"date_from": "not a date"}).filters(), {})


class BrowsePageTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_lists_reports_with_filters(self):
        make_report("LOST", title="Blue bottle")
        make_report("FOUND", title="Black umbrella")
        r = self.client.get(reverse("reports:browse") + "?type=FOUND")
        self.assertContains(r, "Black umbrella")
        self.assertNotContains(r, "Blue bottle")
        self.assertContains(r, "Clear filters")

    def test_empty_states(self):
        r = self.client.get(reverse("reports:browse"))
        self.assertContains(r, "No open reports right now")
        r = self.client.get(reverse("reports:browse") + "?q=nothing-like-this")
        self.assertContains(r, "No reports match these filters")

    def test_bad_date_shows_a_message_and_the_page_still_works(self):
        make_report("LOST", title="Blue bottle")
        r = self.client.get(reverse("reports:browse") + "?date_from=yesterday")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "This filter was ignored")
        self.assertContains(r, "Blue bottle")

    def test_pages_of_20(self):
        for i in range(25):
            make_report("LOST", title=f"Item {i}")
        r = self.client.get(reverse("reports:browse"))
        self.assertContains(r, "Page 1 of 2")

    def test_menu_has_browse(self):
        r = self.client.get(reverse("reports:browse"))
        self.assertContains(r, 'aria-current="page">Browse</a>', html=False)

    def test_map_json_accepts_the_same_filters(self):  # M1
        make_report("LOST", title="Blue bottle")
        old = make_report("LOST", title="Old bottle",
                          event_start=timezone.now() - timedelta(days=30),
                          event_end=timezone.now() - timedelta(days=30))
        since = (timezone.localdate() - timedelta(days=2)).isoformat()
        data = self.client.get(reverse("maps:reports_json") + f"?date_from={since}").json()
        titles = {p["title"] for p in data["reports"]}
        self.assertIn("Blue bottle", titles)
        self.assertNotIn(old.title, titles)


class VisibilityTests(TestCase):  # V1: one place for every rule
    def setUp(self):
        self.owner, self.other = make_user(), make_user()
        self.report = make_report("LOST", owner=self.owner)

    def test_landmark_only_without_a_landmark_shows_nothing(self):
        self.report.location_visibility = "LANDMARK"
        self.assertIsNone(visibility.location_for(self.other, self.report)["lat"])

    def test_moderator_sees_hidden_reports(self):
        self.report.is_hidden = True
        self.assertFalse(visibility.can_see_report(self.other, self.report))
        self.assertTrue(visibility.can_see_report(make_user(role="MODERATOR"), self.report))

    def test_photos_follow_the_report(self):
        self.assertTrue(visibility.can_see_photos(self.other, self.report))
        self.report.status = "CLOSED"
        self.assertFalse(visibility.can_see_photos(self.other, self.report))
        self.assertTrue(visibility.can_see_photos(self.owner, self.report))

    def test_chat_only_for_its_two_members(self):
        chat = Conversation.objects.create(report=self.report)
        ConversationParticipant.objects.create(conversation=chat, user=self.owner)
        self.assertTrue(visibility.can_read_chat(self.owner, chat))
        self.assertFalse(visibility.can_read_chat(self.other, chat))

    def test_everything_uses_the_same_check(self):
        from maps import path_service
        from messaging import services as chat
        from reports import services
        self.assertIs(services.can_view, visibility.can_see_report)
        self.assertIs(services.visible_location, visibility.location_for)
        self.assertIs(path_service.can_view_path, visibility.can_see_path)
        chat_obj = Conversation.objects.create(report=self.report)
        self.assertFalse(chat.is_participant(self.other, chat_obj))

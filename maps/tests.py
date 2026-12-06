from unittest import mock

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from maps.models import PATH_STEP, CampusBoundary, Landmark, PathPoint, is_on_campus
from reports.testing import make_report

# A simple square for testing, not the real campus
SECOND = [[28.970, 77.120], [28.970, 77.130], [28.980, 77.130], [28.980, 77.120]]
SQUARE = [[28.940, 77.100], [28.940, 77.110], [28.950, 77.110], [28.950, 77.100]]


class CampusBoundaryTests(TestCase):
    def test_point_inside_is_on_campus(self):
        CampusBoundary.objects.create(name="Main", points=SQUARE)
        self.assertTrue(is_on_campus(28.945, 77.105))

    def test_point_outside_is_refused(self):
        CampusBoundary.objects.create(name="Main", points=SQUARE)
        self.assertFalse(is_on_campus(28.960, 77.105))

    def test_no_boundary_yet_allows_everything(self):
        self.assertTrue(is_on_campus(0, 0))

    def test_point_on_second_campus_is_allowed(self):
        CampusBoundary.objects.create(name="Main", points=SQUARE)
        CampusBoundary.objects.create(name="New", points=SECOND)
        self.assertTrue(is_on_campus(28.975, 77.125))
        self.assertFalse(is_on_campus(28.960, 77.105))


class PathPointTests(TestCase):
    def setUp(self):
        self.lost = make_report("LOST")

    def point(self, position, lat="28.945000", lng="77.105000", report=None):
        return PathPoint(report=report or self.lost, position=position,
                         latitude=lat, longitude=lng)

    def test_points_come_back_in_visit_order(self):
        for pos in (3000, 1000, 2000):
            self.point(pos).save()
        self.assertEqual([p.position for p in self.lost.path_points.all()],
                         [1000, 2000, 3000])

    def test_same_position_twice_is_refused(self):
        self.point(1000).save()
        with self.assertRaises(IntegrityError):
            self.point(1000).save()

    def test_next_position_leaves_a_gap(self):
        self.assertEqual(PathPoint.next_position(self.lost), PATH_STEP)
        self.point(PATH_STEP).save()
        self.assertEqual(PathPoint.next_position(self.lost), 2 * PATH_STEP)

    def test_found_report_cannot_have_a_path(self):
        found = make_report("FOUND")
        with self.assertRaises(ValidationError):
            self.point(1000, report=found).full_clean()

    def test_place_outside_campus_is_refused(self):  # ER3
        CampusBoundary.objects.create(name="Main", points=SQUARE)
        with self.assertRaises(ValidationError):
            self.point(1000, lat="28.960000").full_clean()


# ---------------------------------------------------------------------------
# Map data and pages (M1 part, M2-M4)
from django.urls import reverse

from maps import services
from reports.testing import make_user


class MapDataTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.viewer = make_user()
        self.lost = make_report("LOST", owner=self.owner, title="Lost bottle")
        self.found = make_report("FOUND", owner=self.owner, title="Found umbrella",
                                 latitude="28.946000", longitude="77.106000")

    def ids(self, **kw):
        return {p["id"] for p in services.reports_for_map(self.viewer, **kw)}

    def test_open_reports_are_on_the_map(self):
        self.assertEqual(self.ids(), {self.lost.pk, self.found.pk})

    def test_finished_reports_are_not(self):
        self.lost.status = "RECOVERED"
        self.lost.save()
        self.assertEqual(self.ids(), {self.found.pk})

    def test_filters(self):
        self.assertEqual(self.ids(report_type="FOUND"), {self.found.pk})
        box = services.parse_box("28.9440,77.1040,28.9455,77.1055")  # only the lost one
        self.assertEqual(self.ids(box=box), {self.lost.pk})

    def test_hidden_location_is_never_sent_to_others(self):  # FR11
        self.lost.location_visibility = "HIDDEN"
        self.lost.save()
        self.assertNotIn(self.lost.pk, self.ids())
        mine = {p["id"] for p in services.reports_for_map(self.owner)}
        self.assertIn(self.lost.pk, mine)

    def test_landmark_only_shows_the_landmark_not_the_exact_spot(self):
        from maps.models import Landmark
        lm = Landmark.objects.create(name="Library", kind="LIBRARY",
                                     latitude="28.947000", longitude="77.101000")
        self.lost.location_visibility = "LANDMARK"
        self.lost.landmark = lm
        self.lost.save()
        pin = next(p for p in services.reports_for_map(self.viewer) if p["id"] == self.lost.pk)
        self.assertEqual((pin["lat"], pin["lng"]), (28.947, 77.101))
        self.assertTrue(pin["approximate"])

    def test_at_most_500_pins(self):
        self.assertEqual(services.MAX_PINS, 500)

    def test_bad_box_is_refused(self):
        with self.assertRaises(services.BadBox):
            services.parse_box("north,south")


class MapPageTests(TestCase):
    def setUp(self):
        self.user = make_user()
        make_report("LOST", owner=self.user, title="Lost bottle")
        self.client.force_login(self.user)

    def test_map_page_has_the_map_and_the_list(self):  # M2, M4
        r = self.client.get(reverse("maps:map"))
        self.assertContains(r, 'id="campus-map"')
        self.assertContains(r, 'id="map-message"')
        self.assertContains(r, "Lost bottle")  # list works without the map

    def test_logged_in_home_goes_to_the_map(self):
        self.assertRedirects(self.client.get(reverse("home")), reverse("maps:map"))

    def test_reports_json(self):
        r = self.client.get(reverse("maps:reports_json"), {"bbox": "28.9,77.0,29.0,77.2"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["reports"][0]["title"], "Lost bottle")

    def test_reports_json_rejects_a_bad_box(self):
        r = self.client.get(reverse("maps:reports_json"), {"bbox": "oops"})
        self.assertEqual(r.status_code, 400)

    def test_campus_json(self):
        CampusBoundary.objects.create(name="Main", points=SQUARE)
        data = self.client.get(reverse("maps:campus_json")).json()
        self.assertEqual(data["boundaries"][0]["name"], "Main")

    def test_map_needs_log_in(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("maps:reports_json")).status_code, 302)

    def test_report_form_has_the_location_picker(self):  # M3
        r = self.client.get(reverse("reports:create"))
        self.assertContains(r, 'id="location-map"')


# ---------------------------------------------------------------------------
# Visited path rules and editor (P1 part, P2, P3)
import json

from maps import path_service


class PathRuleTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.other = make_user()
        self.lost = make_report("LOST", owner=self.owner)

    def add(self, lat=28.945, lng=77.105, user=None):
        return path_service.add_point(user or self.owner, self.lost, lat, lng)

    def test_places_are_added_in_order(self):
        self.add(28.9451)
        self.add(28.9452)
        self.assertEqual([p["step"] for p in path_service.serialize(self.lost)], [1, 2])
        self.assertEqual([p.position for p in self.lost.path_points.all()], [1000, 2000])

    def test_only_the_owner_can_change_it(self):  # ER4
        with self.assertRaises(path_service.PathError) as e:
            self.add(user=self.other)
        self.assertEqual(e.exception.code, "ER4")

    def test_not_after_the_report_is_finished(self):  # ER8
        self.lost.status = "RECOVERED"
        self.lost.save()
        with self.assertRaises(path_service.PathError) as e:
            self.add()
        self.assertEqual(e.exception.code, "ER8")

    def test_found_reports_have_no_path(self):
        found = make_report("FOUND", owner=self.owner)
        with self.assertRaises(path_service.PathError):
            path_service.add_point(self.owner, found, 28.945, 77.105)

    def test_spot_outside_campus_is_refused(self):  # ER3
        CampusBoundary.objects.create(name="Main", points=SQUARE)
        with self.assertRaises(path_service.PathError) as e:
            self.add(lat=28.99)
        self.assertEqual(e.exception.code, "ER3")

    def test_reorder_and_remove(self):
        for lat in (28.9451, 28.9452, 28.9453):
            self.add(lat)
        a, b, c = [p["id"] for p in path_service.serialize(self.lost)]
        path_service.reorder(self.owner, self.lost, [c, a, b])
        self.assertEqual([p["id"] for p in path_service.serialize(self.lost)], [c, a, b])
        path_service.remove_point(self.owner, self.lost, a)
        self.assertEqual([p["id"] for p in path_service.serialize(self.lost)], [c, b])

    def test_reorder_with_a_wrong_list_is_refused(self):
        self.add()
        with self.assertRaises(path_service.PathError):
            path_service.reorder(self.owner, self.lost, [99999])

    def test_move_a_place(self):
        self.add()
        pid = path_service.serialize(self.lost)[0]["id"]
        path_service.move_point(self.owner, self.lost, pid, 28.9466, 77.1033)
        self.assertEqual(path_service.serialize(self.lost)[0]["lat"], 28.9466)

    def test_add_a_named_place(self):
        from maps.models import Landmark
        lm = Landmark.objects.create(name="Mess", kind="MESS", latitude="28.946", longitude="77.104")
        path_service.add_point(self.owner, self.lost, landmark_id=lm.pk)
        self.assertEqual(path_service.serialize(self.lost)[0]["landmark"], "Mess")

    def test_private_path_is_hidden_from_others(self):  # FR11
        self.assertFalse(path_service.can_view_path(self.other, self.lost))
        self.lost.path_visibility = "PUBLIC"
        self.assertTrue(path_service.can_view_path(self.other, self.lost))


class PathEditorPageTests(TestCase):
    def setUp(self):
        self.owner = make_user()
        self.lost = make_report("LOST", owner=self.owner)
        self.client.force_login(self.owner)

    def post(self, name, body, *args):
        return self.client.post(reverse(name, args=[self.lost.pk, *args]),
                                json.dumps(body), content_type="application/json")

    def test_editor_page_opens_for_the_owner(self):
        r = self.client.get(reverse("maps:path_editor", args=[self.lost.pk]))
        self.assertContains(r, "Where did you go?")
        self.assertContains(r, 'id="path-map"')

    def test_add_move_reorder_remove_through_requests(self):
        r = self.post("maps:path_add", {"lat": 28.9451, "lng": 77.105})
        self.assertEqual(len(r.json()["points"]), 1)
        self.post("maps:path_add", {"lat": 28.9452, "lng": 77.105})
        a, b = [p["id"] for p in self.post("maps:path_add", {"lat": 28.9453, "lng": 77.105})
                .json()["points"][:2]]
        r = self.post("maps:path_reorder", {"ids": [b, a] + [p["id"] for p in
                      path_service.serialize(self.lost)][2:]})
        self.assertEqual(r.json()["points"][0]["id"], b)
        r = self.post("maps:path_move", {"lat": 28.946, "lng": 77.104}, b)
        self.assertEqual(r.json()["points"][0]["lat"], 28.946)
        r = self.post("maps:path_remove", {}, b)
        self.assertEqual(len(r.json()["points"]), 2)

    def test_someone_else_gets_an_error_and_nothing_changes(self):
        self.lost.path_visibility = "PUBLIC"
        self.lost.save()
        self.client.force_login(make_user())
        r = self.post("maps:path_add", {"lat": 28.9451, "lng": 77.105})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.lost.path_points.count(), 0)

    def test_private_path_page_is_not_found_for_others(self):
        self.client.force_login(make_user())
        r = self.client.get(reverse("maps:path_editor", args=[self.lost.pk]))
        self.assertEqual(r.status_code, 404)

    def test_outside_campus_error_message_comes_back(self):
        CampusBoundary.objects.create(name="Main", points=SQUARE)
        r = self.post("maps:path_add", {"lat": 28.99, "lng": 77.105})
        self.assertEqual(r.status_code, 400)
        self.assertIn("outside campus", r.json()["error"])


class ImportCampusTests(TestCase):
    def test_if_empty_does_nothing_when_places_exist(self):
        from io import StringIO

        from django.core.management import call_command
        Landmark.objects.create(name="Library", kind="LIBRARY",
                                latitude="28.947", longitude="77.101")
        out = StringIO()
        with mock.patch("maps.management.commands.import_campus.urllib.request.urlopen") as net:
            call_command("import_campus", "--if-empty", stdout=out)
        net.assert_not_called()
        self.assertIn("already loaded", out.getvalue())

    def test_tries_the_next_server_when_one_is_down(self):
        import io
        import json as _json
        from io import StringIO

        from django.core.management import call_command
        answer = {"elements": [
            {"type": "way", "id": 1, "tags": {"name": "Ashoka University", "amenity": "university"},
             "geometry": [{"lat": 28.94, "lon": 77.10}, {"lat": 28.94, "lon": 77.11},
                          {"lat": 28.95, "lon": 77.11}, {"lat": 28.95, "lon": 77.10}]},
            {"type": "node", "id": 2, "lat": 28.945, "lon": 77.105,
             "tags": {"name": "Library", "amenity": "library"}}]}

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        calls = []

        def urlopen(request, timeout):
            calls.append(request.full_url)
            if len(calls) == 1:
                raise OSError("busy")
            return Reply(_json.dumps(answer).encode())

        with mock.patch("maps.management.commands.import_campus.urllib.request.urlopen", urlopen):
            call_command("import_campus", stdout=StringIO())
        self.assertEqual(len(calls), 2)
        self.assertTrue(Landmark.objects.filter(name="Library").exists())

    def test_empty_list_tells_people_to_use_the_map(self):
        from reports.forms import ReportForm
        form = ReportForm()
        self.assertIn("click the map", form.fields["landmark"].empty_label)

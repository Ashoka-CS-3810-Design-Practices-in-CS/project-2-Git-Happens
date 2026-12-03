from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from maps.models import PATH_STEP, CampusBoundary, PathPoint, is_on_campus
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

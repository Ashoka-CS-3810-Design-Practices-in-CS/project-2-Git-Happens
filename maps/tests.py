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

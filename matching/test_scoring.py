"""White-box tests for the match score (T1: X1, X2; algorithms A1 and A2).

Plain unittest: the scoring has no Django in it, so these run in a second.
"""
import math
import random
import unittest
from datetime import datetime, timedelta

from matching import scoring as sc

# Two points on the main campus, about 100 m apart north-south
LAT, LNG = 28.946000, 77.102000
M_PER_DEG_LAT = 111_195.0


def north(metres):
    return LAT + metres / M_PER_DEG_LAT


T0 = datetime(2026, 12, 1, 14, 0)


def side(i, words, lat=LAT, lng=LNG, start=T0, hours=2, path=()):
    return sc.Side(id=i, lat=lat, lng=lng, words=sc.keywords(words),
                   start=start, end=start + timedelta(hours=hours), path=tuple(path))


class KeywordTests(unittest.TestCase):
    def test_lowercase_and_common_words_dropped(self):
        self.assertEqual(sc.keywords("The White AirPods, in a case!"),
                         {"white", "airpods", "case"})

    def test_jaccard(self):
        a = sc.keywords("white airpods pro case")
        b = sc.keywords("white airpods case")
        self.assertAlmostEqual(sc.text_score(a, b), 0.75)

    def test_no_words_scores_zero(self):
        self.assertEqual(sc.text_score(frozenset(), frozenset()), 0.0)


class DistanceTests(unittest.TestCase):  # A2
    def test_haversine_100_m(self):
        self.assertAlmostEqual(sc.haversine_m(LAT, LNG, north(100), LNG), 100, delta=0.5)

    def test_same_point_is_zero(self):
        self.assertEqual(sc.haversine_m(LAT, LNG, LAT, LNG), 0)

    def test_point_beside_the_middle_of_a_segment(self):
        # segment runs north-south; point is 50 m east of its middle
        a, b = (north(-100), LNG), (north(100), LNG)
        east = LNG + 50 / (M_PER_DEG_LAT * math.cos(math.radians(LAT)))
        self.assertAlmostEqual(sc.point_to_segment_m(LAT, east, a, b), 50, delta=0.5)

    def test_point_past_the_end_uses_the_end(self):
        a, b = (LAT, LNG), (north(100), LNG)
        self.assertAlmostEqual(sc.point_to_segment_m(north(160), LNG, a, b), 60, delta=0.5)

    def test_path_picks_the_nearest_segment(self):
        path = [(north(0), LNG), (north(300), LNG), (north(600), LNG)]
        d, i = sc.distance_to_path_m(north(450), LNG, path)
        self.assertAlmostEqual(d, 0, delta=0.5)
        self.assertEqual(i, 1)

    def test_empty_path_is_infinitely_far(self):
        self.assertEqual(sc.distance_to_path_m(LAT, LNG, []), (math.inf, None))

    def test_distance_score_limits(self):
        self.assertEqual(sc.distance_score(0), 1.0)
        self.assertAlmostEqual(sc.distance_score(120), 0.76)
        self.assertEqual(sc.distance_score(500), 0.0)     # boundary: exactly D
        self.assertEqual(sc.distance_score(900), 0.0)


class TimeTests(unittest.TestCase):
    def test_overlapping_windows(self):
        self.assertEqual(sc.gap_hours(T0, T0 + timedelta(hours=2),
                                      T0 + timedelta(hours=1), T0 + timedelta(hours=3)), 0)
        self.assertEqual(sc.time_score(0), 1.0)

    def test_gap_either_way(self):
        later = T0 + timedelta(hours=5)
        self.assertEqual(sc.gap_hours(T0, T0 + timedelta(hours=1), later, later), 4)
        self.assertEqual(sc.gap_hours(later, later, T0, T0 + timedelta(hours=1)), 4)

    def test_seven_days_is_zero(self):
        self.assertEqual(sc.time_score(7 * 24), 0.0)
        self.assertAlmostEqual(sc.time_score(1), 1 - (1 / 24) / 7)


class ScoreTests(unittest.TestCase):  # A1
    def test_worked_example_from_a4(self):
        """Lost 'white airpods pro case'; found 'white airpods case' 120 m away, same time."""
        lost = side(1, "white airpods pro case")
        found = side(2, "white airpods case", lat=north(120))
        b = sc.score_pair(lost, found)
        self.assertAlmostEqual(b.s_dist, 0.76, places=2)
        self.assertAlmostEqual(b.s_text, 0.75)
        self.assertEqual(b.s_time, 1.0)
        self.assertAlmostEqual(b.score, 0.82, places=2)

    def test_the_path_can_make_a_match_stronger(self):
        lost = side(1, "black jbl earphones", path=[(north(400), LNG), (north(800), LNG)])
        found = side(2, "black jbl earphones", lat=north(600))
        b = sc.score_pair(lost, found)
        self.assertTrue(b.via_path)
        self.assertAlmostEqual(b.metres, 0, delta=0.5)
        without_path = sc.score_pair(side(1, "black jbl earphones"), found)
        self.assertGreater(b.score, without_path.score)

    def test_score_always_between_0_and_1(self):
        rng = random.Random(7)
        vocab = "red blue bottle phone case keys card black white bag".split()
        for _ in range(500):
            lost = side(1, " ".join(rng.sample(vocab, 3)), lat=north(rng.uniform(-900, 900)),
                        start=T0 + timedelta(hours=rng.uniform(-400, 400)))
            found = side(2, " ".join(rng.sample(vocab, 3)), lat=north(rng.uniform(-900, 900)),
                         start=T0 + timedelta(hours=rng.uniform(-400, 400)))
            s = sc.score_pair(lost, found).score
            self.assertGreaterEqual(s, 0)
            self.assertLessEqual(s, 1)

    def test_reasons_never_give_the_exact_spot(self):
        b = sc.score_pair(side(1, "blue bottle"), side(2, "blue bottle", lat=north(123)))
        text = " ".join(sc.reasons(b))
        self.assertIn("120 m", text)          # rounded to 10 m
        self.assertNotIn(str(round(LAT, 4)), text)


class TopKTests(unittest.TestCase):  # min-heap, DS4
    def test_keeps_best_five_best_first(self):
        scored = [(s / 10, i, f"r{i}") for i, s in enumerate([9, 4, 7, 5, 8, 6, 10])]
        kept = sc.top_k(scored)
        self.assertEqual([round(e[0], 1) for e in kept], [1.0, 0.9, 0.8, 0.7, 0.6])

    def test_threshold_is_inclusive(self):  # boundary: exactly 0.40 is kept
        kept = sc.top_k([(0.40, 1, "a"), (0.399, 2, "b")])
        self.assertEqual([e[1] for e in kept], [1])

    def test_nothing_close_enough_gives_nothing(self):
        self.assertEqual(sc.top_k([(0.1, 1, "a"), (0.2, 2, "b")]), [])

    def test_ties_keep_the_newer_report(self):  # AS14
        scored = [(0.5, i, i) for i in range(1, 9)]
        self.assertEqual([e[1] for e in sc.top_k(scored)], [8, 7, 6, 5, 4])

    def test_same_as_sorting_everything(self):
        rng = random.Random(3)
        for _ in range(100):
            scored = [(round(rng.random(), 3), i, i) for i in range(rng.randint(0, 40))]
            expected = sorted([e for e in scored if e[0] >= 0.4],
                              key=lambda e: (e[0], e[1]), reverse=True)[:5]
            self.assertEqual(sc.top_k(scored), expected)


if __name__ == "__main__":
    unittest.main()

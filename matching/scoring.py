"""Match scoring (X1, X2): algorithms A1 and A2 from our A4 design.

Plain Python with no Django in it, so every part can be tested on its own.

    score = 0.40 x distance + 0.35 x keywords + 0.25 x time

- distance (A2): metres from the found spot to the lost spot or to the
  nearest part of the owner's visited path. 0 m gives 1, 500 m or more gives 0.
- keywords: shared words / all words (Jaccard), after lowercasing and
  dropping common words (AS13). No stemming or synonyms.
- time: 1 if the two time windows overlap, else 1 - gap / 7 days, and 0
  after 7 days.

Only pairs scoring at least 0.40 are kept, and only the best 5, using a
min-heap of size 5 (`top_k`). Equal scores keep the newer report (AS14).
"""
import heapq
import math
import re
from dataclasses import dataclass, field
from datetime import datetime

WEIGHT_DISTANCE = 0.40
WEIGHT_TEXT = 0.35
WEIGHT_TIME = 0.25
DISTANCE_LIMIT_M = 500.0      # D
TIME_TOLERANCE_DAYS = 7.0     # T
THRESHOLD = 0.40
TOP_K = 5

EARTH_RADIUS_M = 6_371_000.0

STOP_WORDS = frozenset("""
a an and are as at be been but by for from had has have i in into is it its
me my near of off on or our out over she he so some that the their them then
there these they this to too under up very was we were what when where which
while who with without you your lost found left please item thing anyone
""".split())

_WORD = re.compile(r"[a-z0-9]+")


# Keywords ------------------------------------------------------------------

def keywords(*texts):
    """Lowercase words of 2+ characters, without common words (AS13)."""
    words = set()
    for text in texts:
        for w in _WORD.findall((text or "").lower()):
            if len(w) > 1 and w not in STOP_WORDS:
                words.add(w)
    return frozenset(words)


def text_score(words_a, words_b):
    """Jaccard similarity: |A and B| / |A or B|. 0 when both are empty."""
    union = words_a | words_b
    if not union:
        return 0.0
    return len(words_a & words_b) / len(union)


# Distance (A2) ---------------------------------------------------------------

def haversine_m(lat1, lng1, lat2, lng2):
    """Distance in metres between two points on the Earth."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def _to_metres(lat, lng, lat0, lng0):
    """Flat x/y in metres around (lat0, lng0). Accurate to centimetres on a campus."""
    x = math.radians(lng - lng0) * EARTH_RADIUS_M * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * EARTH_RADIUS_M
    return x, y


def point_to_segment_m(lat, lng, a, b):
    """Metres from a point to the straight line between places a and b."""
    if a == b:
        return haversine_m(lat, lng, a[0], a[1])
    ax, ay = _to_metres(a[0], a[1], lat, lng)
    bx, by = _to_metres(b[0], b[1], lat, lng)
    # the point itself is at (0, 0)
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(cx, cy)


def distance_to_path_m(lat, lng, path):
    """Metres from a point to the nearest part of a visited path.

    `path` is a list of (lat, lng) in visit order. One place: distance to it.
    Several: distance to the nearest line between two places in a row.
    Returns (metres, index of the segment's first place), or (inf, None)
    when the path is empty.
    """
    if not path:
        return math.inf, None
    if len(path) == 1:
        return haversine_m(lat, lng, path[0][0], path[0][1]), 0
    best, where = math.inf, None
    for i in range(len(path) - 1):
        d = point_to_segment_m(lat, lng, path[i], path[i + 1])
        if d < best:
            best, where = d, i
    return best, where


def distance_score(metres, limit=DISTANCE_LIMIT_M):
    return max(0.0, 1.0 - metres / limit)


# Time ------------------------------------------------------------------------

def gap_hours(a_start, a_end, b_start, b_end):
    """Hours between two time windows; 0 if they overlap."""
    if a_start <= b_end and b_start <= a_end:
        return 0.0
    if a_end < b_start:
        return (b_start - a_end).total_seconds() / 3600
    return (a_start - b_end).total_seconds() / 3600


def time_score(hours, tolerance_days=TIME_TOLERANCE_DAYS):
    return max(0.0, 1.0 - (hours / 24) / tolerance_days)


# One pair --------------------------------------------------------------------

@dataclass(frozen=True)
class Side:
    """What the scoring needs from one report."""
    id: int
    lat: float
    lng: float
    words: frozenset
    start: datetime
    end: datetime
    path: tuple = ()          # (lat, lng) places in visit order; lost reports only


@dataclass
class Breakdown:
    score: float
    s_dist: float
    s_text: float
    s_time: float
    metres: float
    via_path: bool
    shared: list = field(default_factory=list)
    gap_h: float = 0.0

    def as_dict(self):
        return {"score": round(self.score, 3), "distance": round(self.s_dist, 3),
                "keywords": round(self.s_text, 3), "time": round(self.s_time, 3),
                "metres": round(self.metres), "via_path": self.via_path,
                "shared": self.shared, "gap_hours": round(self.gap_h, 1)}


def score_pair(lost, found):
    """Score one lost/found pair (A1, steps B and C)."""
    to_pin = haversine_m(found.lat, found.lng, lost.lat, lost.lng)
    to_path, _ = distance_to_path_m(found.lat, found.lng, list(lost.path))
    metres = min(to_pin, to_path)
    s_dist = distance_score(metres)
    s_text = text_score(lost.words, found.words)
    gap = gap_hours(lost.start, lost.end, found.start, found.end)
    s_time = time_score(gap)
    score = WEIGHT_DISTANCE * s_dist + WEIGHT_TEXT * s_text + WEIGHT_TIME * s_time
    return Breakdown(score=score, s_dist=s_dist, s_text=s_text, s_time=s_time,
                     metres=metres, via_path=to_path < to_pin,
                     shared=sorted(lost.words & found.words), gap_h=gap)


def reasons(b):
    """Short, plain reasons shown on the Possible matches page."""
    out = ["Same category"]
    m = int(round(b.metres, -1))   # nearest 10 m; never the exact spot
    if b.via_path:
        out.append(f"Found about {m} m from a place on the visited path"
                   if m else "Found at a place on the visited path")
    else:
        out.append(f"Found about {m} m from where it was lost" if m
                   else "Found where it was lost")
    if b.shared:
        out.append("Shared words: " + ", ".join(b.shared[:6]))
    if b.gap_h == 0:
        out.append("Same time window")
    elif b.gap_h < 48:
        out.append(f"{round(b.gap_h)} hour{'s' if round(b.gap_h) != 1 else ''} apart")
    else:
        out.append(f"{round(b.gap_h / 24)} days apart")
    return out


# Keep the best 5 (A1, step D) ----------------------------------------------

def top_k(scored, k=TOP_K, threshold=THRESHOLD):
    """Best k items scoring at least `threshold`, best first.

    `scored` gives (score, id, item). A min-heap of size k holds the best so
    far, with the weakest on top, so we never sort every candidate:
    O(c log k) time and O(k) memory. Equal scores keep the higher id, which
    is the newer report (AS14), so the result is always the same.
    """
    heap = []
    for score, ident, item in scored:
        if score < threshold:
            continue
        entry = (score, ident, item)
        if len(heap) < k:
            heapq.heappush(heap, entry)
        elif (score, ident) > (heap[0][0], heap[0][1]):
            heapq.heapreplace(heap, entry)
    return sorted(heap, key=lambda e: (e[0], e[1]), reverse=True)

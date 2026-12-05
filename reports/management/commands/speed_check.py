"""Speed check (T5, NFR1, NFR4): does the map answer in under 1.5 s with
5,000 reports?

    python manage.py speed_check                 # 5,000 reports, 20 runs
    python manage.py speed_check --reports 10000 --runs 30

It adds the reports inside a transaction, times the real map data request
(/map/reports.json for the whole campus, as the map asks for it), the browse
list and one matching run, prints the numbers, then undoes everything, so
no test data is left behind. Only report numbers you actually measured.
Refuses to run on the live site unless you add --allow-live.
"""
import platform
import random
import statistics
import time
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from maps.models import CampusBoundary
from reports.models import Category, Report

TARGET_S = 1.5
CENTRE = (28.946, 77.102)     # main campus, used if no outline is loaded


class Rollback(Exception):
    pass


class Command(BaseCommand):
    help = "Time the map data with many reports (T5). Leaves no data behind."

    def add_arguments(self, parser):
        parser.add_argument("--reports", type=int, default=5000)
        parser.add_argument("--runs", type=int, default=20)
        parser.add_argument("--allow-live", action="store_true")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["allow_live"]:
            raise CommandError("This is meant for your laptop (DEBUG=True). "
                               "Add --allow-live to run it anyway.")
        try:
            with transaction.atomic():
                self.measure(opts["reports"], opts["runs"])
                raise Rollback
        except Rollback:
            self.stdout.write("Test reports removed again.")

    def campus_box(self):
        pts = [p for b in CampusBoundary.objects.all() for p in b.points]
        if pts:
            lats, lngs = [p[0] for p in pts], [p[1] for p in pts]
            return min(lats), min(lngs), max(lats), max(lngs)
        return CENTRE[0] - 0.006, CENTRE[1] - 0.006, CENTRE[0] + 0.006, CENTRE[1] + 0.006

    def measure(self, n, runs):
        User = get_user_model()
        rng = random.Random(42)
        users = [User.objects.create_user(username=f"speed{i}@ashoka.edu.in",
                                          email=f"speed{i}@ashoka.edu.in") for i in range(20)]
        cats = list(Category.objects.all()) or [Category.objects.create(name="Other")]
        s, w, nn, e = self.campus_box()
        words = "blue black red white bottle phone case keys card bag charger umbrella".split()
        now = timezone.now()
        rows = []
        for _ in range(n):
            start = now - timedelta(hours=rng.uniform(1, 24 * 80))
            rows.append(Report(
                owner=rng.choice(users), report_type=rng.choice(["LOST", "FOUND"]),
                title=" ".join(rng.sample(words, 3)), description=" ".join(rng.sample(words, 6)),
                category=rng.choice(cats), event_start=start,
                event_end=start + timedelta(hours=rng.uniform(0, 4)),
                latitude=Decimal(f"{rng.uniform(s, nn):.6f}"),
                longitude=Decimal(f"{rng.uniform(w, e):.6f}"),
                location_visibility=rng.choice(["EXACT"] * 8 + ["LANDMARK", "HIDDEN"]),
                status=rng.choice(["OPEN"] * 6 + ["MATCH_PENDING", "RECOVERED", "CLOSED"])))
        t0 = time.perf_counter()
        Report.objects.bulk_create(rows, batch_size=1000)
        self.stdout.write(f"Added {n:,} reports in {time.perf_counter() - t0:.1f} s.")

        client = Client(HTTP_HOST=(settings.ALLOWED_HOSTS or ["localhost"])[0])
        client.force_login(users[0])
        url = reverse("maps:reports_json") + f"?bbox={s:.6f},{w:.6f},{nn:.6f},{e:.6f}"

        def timed(fn):
            times = []
            for _ in range(runs):
                t = time.perf_counter()
                result = fn()
                times.append(time.perf_counter() - t)
            return times, result

        client.get(url)   # warm up
        with CaptureQueriesContext(connection) as q:
            client.get(url)
        map_times, resp = timed(lambda: client.get(url))
        pins = len(resp.json()["reports"])

        browse_times, _ = timed(lambda: client.get(reverse("reports:browse") + "?type=LOST"))

        from matching.runner import run_matching
        sample = Report.objects.filter(status="OPEN").order_by("?").first()
        t = time.perf_counter()
        run_matching(sample.pk)
        match_s = time.perf_counter() - t

        def row(name, times):
            times = sorted(times)
            p95 = times[max(0, int(round(0.95 * len(times))) - 1)]
            return (f"| {name} | {statistics.median(times) * 1000:.0f} ms | "
                    f"{p95 * 1000:.0f} ms | {max(times) * 1000:.0f} ms |")

        worst = max(map_times)
        self.stdout.write("")
        self.stdout.write(f"Measured {timezone.localtime():%d %b %Y %H:%M} on "
                          f"{platform.system()} {platform.release()}, Python "
                          f"{platform.python_version()}, {connection.vendor} database, "
                          f"{n:,} reports, {runs} runs each")
        self.stdout.write("")
        self.stdout.write("| Request | Median | 95th percentile | Slowest |")
        self.stdout.write("| --- | --- | --- | --- |")
        self.stdout.write(row("Map data, whole campus (/map/reports.json)", map_times))
        self.stdout.write(row("Browse list, lost reports", browse_times))
        self.stdout.write(f"| Matching for one new report | {match_s * 1000:.0f} ms | - | - |")
        self.stdout.write("")
        self.stdout.write(f"Map data: {pins} pins sent (limit 500), {len(q.captured_queries)} "
                          f"database queries per request.")
        verdict = "PASS" if worst < TARGET_S else "FAIL"
        style = self.style.SUCCESS if verdict == "PASS" else self.style.ERROR
        self.stdout.write(style(f"{verdict}: slowest map data request {worst:.3f} s "
                                f"(target under {TARGET_S} s)."))
        self.stdout.write("This times the server's answer. The full page also loads the "
                          "map pictures, which depend on the network.")

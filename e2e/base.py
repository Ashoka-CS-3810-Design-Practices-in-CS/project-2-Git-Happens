"""Shared setup for the browser tests: a live test server plus Chromium."""
import os
import unittest
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.utils import timezone

from maps.models import Landmark
from reports.models import Category
from reports.testing import make_user

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # Playwright not installed: skip, don't break the suite
    sync_playwright = None
    expect = None

REQUIRED = os.environ.get("REQUIRE_BROWSER_TESTS") == "1"


class BrowserTestCase(StaticLiveServerTestCase):
    """Starts the site on a test server and one Chromium for the whole class."""

    timeout_ms = 10_000

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            if REQUIRED:
                raise RuntimeError("Playwright is not installed (pip install -r requirements-dev.txt)")
            raise unittest.SkipTest("Playwright is not installed; browser tests skipped")
        # Playwright runs its own event loop; this lets Django's database
        # calls in the test itself run alongside it
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(
                headless=os.environ.get("HEADED") != "1",
                executable_path=os.environ.get("BROWSER_PATH") or None)
        except Exception as e:
            cls.pw.stop()
            super().tearDownClass()
            if REQUIRED:
                raise
            raise unittest.SkipTest(f"Chromium isn't available ({e.__class__.__name__}); "
                                    "run: python -m playwright install chromium")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        super().tearDownClass()

    def setUp(self):
        # The live-server tests empty the database after each test, so make
        # the few things every page needs here
        self.category = Category.objects.get_or_create(name="Electronics")[0]
        self.library = Landmark.objects.get_or_create(
            name="Library", defaults={"kind": "LIBRARY", "latitude": "28.945500",
                                      "longitude": "77.102500"})[0]
        self.pages = []
        expect.set_options(timeout=self.timeout_ms)

    def tearDown(self):
        for p in self.pages:
            p.context.close()

    # helpers ---------------------------------------------------------------

    def user(self, first_name):
        u = make_user(first_name=first_name)
        u.username = u.email   # people log in with their email (A1)
        u.save(update_fields=["username"])
        return u

    def page_for(self, user):
        """A browser window already logged in as `user` (skips typing the password)."""
        session = SessionStore()
        session[SESSION_KEY] = str(user.pk)
        session[BACKEND_SESSION_KEY] = settings.AUTHENTICATION_BACKENDS[0]
        session[HASH_SESSION_KEY] = user.get_session_auth_hash()
        session.save()
        context = self.browser.new_context(viewport={"width": 1100, "height": 900})
        context.set_default_timeout(self.timeout_ms)
        context.add_cookies([{"name": settings.SESSION_COOKIE_NAME, "value": session.session_key,
                              "url": self.live_server_url}])
        # Map pictures come from the internet; block them so tests don't depend on it
        context.route("**/tile.openstreetmap.org/**", lambda route: route.abort())
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        self.pages.append(page)
        return page

    def go(self, page, path):
        page.goto(self.live_server_url + path)
        return page

    def assertNoPageErrors(self, page):
        self.assertEqual(page.errors, [], "JavaScript errors on the page")

    def fill_report_form(self, page, kind, title, description="Black, small scratch on the lid"):
        """Fills the New report form the way a person would."""
        page.get_by_label("Lost" if kind == "LOST" else "Found", exact=True).check()
        page.get_by_label("What is it?").fill(title)
        page.get_by_label("Category").select_option(label=self.category.name)
        page.get_by_label("Description").fill(description)
        start = timezone.localtime() - timedelta(hours=3)
        page.get_by_label("From (earliest time)").fill(start.strftime("%Y-%m-%dT%H:%M"))
        page.get_by_label("To (latest time)").fill(
            (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"))
        page.get_by_label("Nearest place").select_option(label=self.library.name)

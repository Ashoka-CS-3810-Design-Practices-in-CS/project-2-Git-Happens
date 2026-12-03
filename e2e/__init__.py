"""Tests in a real browser (T3) and the end-to-end story (T4).

They run with the normal `python manage.py test`. They need Playwright and
Chromium:

    pip install -r requirements-dev.txt
    python -m playwright install chromium

Without them these tests are skipped (with a message), so the rest of the
suite still runs. GitHub Actions installs both and sets
REQUIRE_BROWSER_TESTS=1, so there a missing browser is a failure, not a skip.

Run only these:   python manage.py test e2e
Watch them:       HEADED=1 python manage.py test e2e
"""

"""Run one management command on the live server with the app's settings (E3).

Cron jobs don't get the environment properties set in Elastic Beanstalk
(SECRET_KEY, DATABASE_URL...), so this reads them first, then runs the
command. Used by .platform/hooks/postdeploy/01_jobs.sh:

    python scripts/eb_job.py retry_matching
    python scripts/eb_job.py expire_reports

Also for one-off setup over `eb ssh` (see deploy/DEPLOY.md):

    sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py import_campus
    sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py createsuperuser
    sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py make_demo_moderator
    sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py check_photo_privacy
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

APP = "/var/app/current"
ALLOWED = {"retry_matching", "expire_reports", "import_campus", "createsuperuser", "check",
           "send_test_email", "make_demo_moderator", "check_photo_privacy"}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ALLOWED:
        sys.exit("usage: eb_job.py " + "|".join(sorted(ALLOWED)) + " [options]")
    env = json.loads(subprocess.check_output(
        ["/opt/elasticbeanstalk/bin/get-config", "environment"]))
    os.environ.update({k: str(v) for k, v in env.items()})
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    os.chdir(APP)
    sys.path.insert(0, APP)

    import django
    django.setup()
    from django.core.management import call_command

    print(datetime.now(timezone.utc).isoformat(timespec="seconds"), sys.argv[1], flush=True)
    call_command(*sys.argv[1:])


if __name__ == "__main__":
    main()

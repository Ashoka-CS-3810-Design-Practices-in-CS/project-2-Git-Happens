"""Check that the live site can really send email.

    python manage.py send_test_email you@ashoka.edu.in

On the live server:
    sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py send_test_email you@ashoka.edu.in

It prints the settings it uses (never the password) and either "Sent" or the
mail server's exact error, e.g. a wrong app password.
"""
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Send one test email and show exactly what went wrong if it fails."

    def add_arguments(self, parser):
        parser.add_argument("to")

    def handle(self, *args, **opts):
        self.stdout.write(f"Backend: {settings.EMAIL_BACKEND}")
        self.stdout.write(f"Server:  {settings.EMAIL_HOST or '(none)'}:{settings.EMAIL_PORT}")
        self.stdout.write(f"Login:   {settings.EMAIL_HOST_USER or '(none)'}; password "
                          f"{'set' if settings.EMAIL_HOST_PASSWORD else 'NOT set'}")
        self.stdout.write(f"From:    {settings.DEFAULT_FROM_EMAIL}")
        if "console" in settings.EMAIL_BACKEND:
            raise CommandError("Email is not set up: EMAIL_HOST is empty, so nothing is "
                               "really sent. Set it as in deploy/DEPLOY.md, 'Emails'.")
        try:
            send_mail("Ashoka Lost and Found: test email",
                      "If you can read this, the live site can send email.",
                      settings.DEFAULT_FROM_EMAIL, [opts["to"]])
        except Exception as e:
            raise CommandError(f"Sending failed: {type(e).__name__}: {e}")
        self.stdout.write(self.style.SUCCESS(f"Sent to {opts['to']}. Check the inbox and spam."))

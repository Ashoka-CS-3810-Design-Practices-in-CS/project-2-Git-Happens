"""Make (or reset) one shared moderator account for demos and testers.

    python manage.py make_demo_moderator
    python manage.py make_demo_moderator --password <at least 10 characters>
    python manage.py make_demo_moderator --remove

On the live server:
    sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py make_demo_moderator

It logs in as moderator.demo@ashoka.edu.in. Without --password a new random
password is made and printed. Running it again resets the password, so if the
login has been passed around too far, run it again and share the new one.

The account is a Moderator only: it sees the Moderation page and can hide
reports or messages, but it is not staff, so it cannot open /admin/. Nothing
else in the database is touched. Use --remove after the demo.
"""
import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

DEMO_EMAIL = "moderator.demo@ashoka.edu.in"
WORDS = ["river", "lamp", "mango", "cloud", "pencil", "tiger", "maple", "violet",
         "harbor", "copper", "orbit", "saffron", "meadow", "lantern", "quartz", "falcon"]


def make_password():
    return "-".join(secrets.choice(WORDS) for _ in range(3)) + "-" + str(secrets.randbelow(90) + 10)


class Command(BaseCommand):
    help = "Create or reset the shared demo moderator account."

    def add_arguments(self, parser):
        parser.add_argument("--email", default=DEMO_EMAIL)
        parser.add_argument("--password", help="Leave out to get a new random one")
        parser.add_argument("--remove", action="store_true",
                            help="Turn the demo moderator off (the account can no longer log in)")

    def handle(self, *args, **opts):
        User = get_user_model()
        email = opts["email"].strip().lower()

        if opts["remove"]:
            n = User.objects.filter(email__iexact=email).update(is_active=False)
            self.stdout.write(self.style.SUCCESS(
                f"{email} can no longer log in." if n else f"There is no account {email}."))
            return

        password = opts["password"] or make_password()
        if len(password) < 10:
            raise CommandError("Use a password of at least 10 characters.")
        user = User.objects.filter(email__iexact=email).first()
        if user and (user.is_staff or user.is_superuser):
            raise CommandError(f"{email} is a staff/admin account; choose another --email.")
        try:
            validate_password(password, user)
        except ValidationError as e:
            raise CommandError(" ".join(e.messages))

        created = user is None
        if created:
            user = User(username=email, email=email)
        user.first_name = "Demo moderator"
        user.role = User.Role.MODERATOR
        user.is_active = True          # no email check needed for this one account
        user.is_staff = False
        user.is_superuser = False
        user.set_password(password)
        user.save()

        self.stdout.write(self.style.SUCCESS(
            ("Made" if created else "Reset") + " the demo moderator. Share these:"))
        self.stdout.write(f"  Email:    {email}")
        self.stdout.write(f"  Password: {password}")
        self.stdout.write("It can use the Moderation page but not /admin/. "
                          "Run with --remove after the demo.")

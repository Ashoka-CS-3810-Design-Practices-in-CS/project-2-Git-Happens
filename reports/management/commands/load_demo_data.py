"""Fill the database with a small, realistic set of demo reports (D10).

Used for testing by hand and for the demo video. Run it on your laptop:

    python manage.py load_demo_data --password <a password for the demo users>

It makes three demo users (two members and a moderator) and reports that show
every part of the app: a suggested match, a chat in progress, a finished
recovery, a visited path and a flag waiting for a moderator.

Running it again first deletes the old demo users and everything they made,
so you always get the same clean set. Nothing else in the database is touched.
Do not run it on the live site.
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from maps.models import PATH_STEP, Landmark, PathPoint
from matching.models import MatchSuggestion
from messaging.models import Conversation, ConversationParticipant, Message
from moderation.models import Flag
from recovery.models import RecoveryRecord
from reports.models import Category, Report, ReportStatusHistory

DEMO_SUFFIX = ".demo@ashoka.edu.in"  # demo users log in as aarav.demo@ashoka.edu.in etc.

# Near the middle of Ashoka's main campus. Only used if no landmarks are loaded.
BASE_LAT = Decimal("28.946000")
BASE_LNG = Decimal("77.102000")


class Command(BaseCommand):
    help = "Load demo users and reports for testing and the demo video."

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True,
                            help="Password for the three demo users")

    @transaction.atomic
    def handle(self, *args, **opts):
        if len(opts["password"]) < 8:
            raise CommandError("Use a password of at least 8 characters.")

        User = get_user_model()
        deleted, _ = User.objects.filter(email__endswith=DEMO_SUFFIX).delete()
        if deleted:
            self.stdout.write("Removed the old demo data.")

        self.now = timezone.now()
        self.landmarks = list(Landmark.objects.order_by("name"))

        def make_user(name, first, role=User.Role.MEMBER):
            email = name + DEMO_SUFFIX
            u = User.objects.create_user(
                username=email, email=email,
                first_name=first, role=role, password=opts["password"])
            return u

        aarav = make_user("aarav", "Aarav")
        diya = make_user("diya", "Diya")
        meera = make_user("meera", "Meera", User.Role.MODERATOR)

        # 1-2. Lost and found water bottle: the app suggested a match
        bottle_lost = self.report(aarav, "LOST", "Blue Milton water bottle",
            "Blue steel bottle with a dent near the cap and a sticker of a cat.",
            "Water bottles", hours_ago=26, spot=0, status="MATCH_PENDING")
        for i, spot in enumerate([1, 2, 3]):
            lat, lng, lm = self.place(spot)
            PathPoint.objects.create(report=bottle_lost, position=(i + 1) * PATH_STEP,
                                     latitude=lat, longitude=lng, landmark=lm,
                                     visited_at=self.now - timedelta(hours=27 - i))
        bottle_found = self.report(diya, "FOUND", "Steel water bottle, blue",
            "Found a blue steel bottle with a cat sticker on a bench.",
            "Water bottles", hours_ago=22, spot=2, held_at="Security desk, main gate")
        MatchSuggestion.objects.create(lost_report=bottle_lost, found_report=bottle_found,
            score=Decimal("0.780"),
            reasons=["Same category", "Found near a place on the visited path",
                     "Shared words: blue, steel, cat, sticker", "Found 4 hours after it was lost"])

        # 3-4. AirPods: match accepted, chat in progress
        pods_lost = self.report(diya, "LOST", "White AirPods case",
            "AirPods Pro case, small scratch on the front, no name on it.",
            "Electronics", hours_ago=50, spot=4, status="RECOVERY_IN_PROGRESS")
        pods_found = self.report(aarav, "FOUND", "AirPods case in the library",
            "White AirPods case left on a desk on the second floor.",
            "Electronics", hours_ago=46, spot=4, status="RECOVERY_IN_PROGRESS",
            held_at="With me, will hand over in person")
        pods_match = MatchSuggestion.objects.create(lost_report=pods_lost,
            found_report=pods_found, score=Decimal("0.860"),
            status=MatchSuggestion.Status.ACCEPTED,
            reasons=["Same category", "Same place", "Shared words: white, airpods, case"])
        chat = Conversation.objects.create(report=pods_lost, match=pods_match)
        for u in (diya, aarav):
            ConversationParticipant.objects.create(conversation=chat, user=u)
        for sender, body in [
            (diya, "Hi! I think that's my AirPods case. Does it have a scratch on the front?"),
            (aarav, "Yes, a small one near the hinge. Where can we meet?"),
            (diya, "Could we meet outside the library at 5?"),
            (aarav, "Sure, see you there."),
        ]:
            Message.objects.create(conversation=chat, sender=sender, body=body)

        # 5-6. ID card: recovered, chat now read-only
        id_lost = self.report(aarav, "LOST", "Ashoka ID card",
            "Student ID card in a red holder.", "ID cards",
            hours_ago=120, spot=5, status="RECOVERED")
        id_found = self.report(diya, "FOUND", "ID card in a red holder",
            "Found near the mess entrance.", "ID cards",
            hours_ago=118, spot=5, status="RECOVERED", held_at="Handed over")
        id_match = MatchSuggestion.objects.create(lost_report=id_lost, found_report=id_found,
            score=Decimal("0.910"), status=MatchSuggestion.Status.CONFIRMED,
            reasons=["Same category", "Same place", "Shared words: id, card, red, holder"])
        id_chat = Conversation.objects.create(report=id_lost, match=id_match,
                                              status=Conversation.Status.READ_ONLY)
        for u in (aarav, diya):
            ConversationParticipant.objects.create(conversation=id_chat, user=u)
        Message.objects.create(conversation=id_chat, sender=diya,
                               body="Got it, thanks so much!")
        RecoveryRecord.objects.create(lost_report=id_lost, found_report=id_found,
            match=id_match, handover_place="Mess entrance",
            owner_confirmed_at=self.now - timedelta(hours=100),
            finder_confirmed_at=self.now - timedelta(hours=99))

        # 7-8. Reports with no match yet
        self.report(diya, "FOUND", "Black umbrella",
            "Black folding umbrella left in a classroom.", "Other",
            hours_ago=6, spot=6, held_at="Lost and found box, admin block")
        self.report(aarav, "LOST", "Room keys on a blue keychain",
            "Two keys on a blue Ashoka keychain.", "Keys", hours_ago=3, spot=7)

        # 9. A post someone flagged, waiting for the moderator
        spam = self.report(diya, "FOUND", "Selling old notes cheap",
            "DM me for notes, 100 rupees each.", "Other", hours_ago=2, spot=8)
        Flag.objects.create(reporter=aarav, report=spam, reason=Flag.Reason.SPAM,
                            details="This is an advert, not a found item.")

        self.stdout.write(self.style.SUCCESS(
            f"Demo data loaded: 3 users ({aarav.email}, {diya.email}, "
            f"{meera.email} as moderator), {Report.objects.filter(owner__email__endswith=DEMO_SUFFIX).count()} reports."))
        if not self.landmarks:
            self.stdout.write("No landmarks found, so the reports use spots near the "
                              "middle of campus. Run import_campus first for real places.")

    # helpers -------------------------------------------------------------

    def place(self, spot):
        """A (latitude, longitude, landmark) for demo item number `spot`."""
        if self.landmarks:
            lm = self.landmarks[spot % len(self.landmarks)]
            return lm.latitude, lm.longitude, lm
        step = Decimal("0.0006")
        return BASE_LAT + step * (spot % 3), BASE_LNG + step * (spot // 3), None

    def report(self, owner, kind, title, description, category, hours_ago, spot,
               status="OPEN", held_at=""):
        lat, lng, lm = self.place(spot)
        cat, _ = Category.objects.get_or_create(name=category)
        start = self.now - timedelta(hours=hours_ago + 1)
        r = Report.objects.create(
            owner=owner, report_type=kind, title=title, description=description,
            category=cat, event_start=start, event_end=start + timedelta(hours=1),
            latitude=lat, longitude=lng, landmark=lm, held_at=held_at, status=status)
        ReportStatusHistory.objects.create(report=r, to_status="OPEN", changed_by=owner,
                                           note="Report created")
        if status != "OPEN":
            ReportStatusHistory.objects.create(report=r, from_status="OPEN",
                                               to_status=status, changed_by=owner)
        return r

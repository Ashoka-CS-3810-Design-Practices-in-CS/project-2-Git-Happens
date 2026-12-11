"""Checks that photos really are private (F2, NFR5).

    python manage.py check_photo_privacy

Prints where photos are kept and, on the live site, whether AWS blocks all
public access to the bucket. Run it on the server with eb ssh (see DEPLOY.md).
"""
from django.core.management.base import BaseCommand

from media.models import Photo
from media.storage import LocalStorage, get_storage


class Command(BaseCommand):
    help = "Show where photos are kept and whether the S3 bucket is private."

    def handle(self, *args, **options):
        storage = get_storage()
        if isinstance(storage, LocalStorage):
            self.stdout.write(self.style.WARNING(
                f"Photos are kept on this server in {storage.root}, not in S3. "
                "On the live site set AWS_STORAGE_BUCKET_NAME, or photos are lost "
                "on every deploy."))
        else:
            self.stdout.write(f"Photos are kept in the S3 bucket {storage.bucket}.")
            for line in storage.privacy_report():
                style = self.style.SUCCESS if line.startswith("OK") else self.style.ERROR
                self.stdout.write(style(line))
        photo = Photo.objects.order_by("-pk").first()
        if photo:
            try:
                storage.read(photo.s3_key)
                self.stdout.write(self.style.SUCCESS(f"OK: the server can read photo {photo.pk}."))
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"PROBLEM: can't read photo {photo.pk}: {e}"))
        self.stdout.write("Photos are only sent by /photos/<id>/ after a log-in check; "
                          "no page links to the bucket.")

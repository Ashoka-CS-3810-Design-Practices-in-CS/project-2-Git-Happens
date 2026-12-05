"""Photo rules (F1, F2, ER1, ER2, NFR5).

- only the owner adds or removes photos, and only while the report can be
  edited (ER4, ER8)
- every photo is checked first (checks.py); if one is wrong, none are saved
  and the person sees which one and why (ER1)
- files get a random name (reports/<id>/<uuid>.jpg), never the person's own
- if saving a file to S3 fails, the files already saved in that go are
  deleted again, nothing is added to the database, and the person is asked
  to try again (ER2). The same happens if the database save fails.
- a photo can be seen by whoever can see its report (V1); they get a link
  that stops working after 15 minutes (F2)
"""
import logging
import uuid

from django.db import transaction

from config.errors import AppError
from reports import visibility
from reports.services import EDITABLE, is_owner

from . import checks
from .models import Photo
from .storage import StorageFailed, get_storage

log = logging.getLogger(__name__)


class PhotoError(AppError):
    pass


UPLOAD_FAILED = "The photo upload failed. Please try again."


def _read(f):
    if f.size is not None and f.size > checks.MAX_BYTES:
        raise checks.PhotoRejected(f'"{f.name}": {checks.TOO_BIG}')
    f.seek(0)
    return f.read(checks.MAX_BYTES + 1)


def prepare(files, already=0):
    """Check every file before anything is saved. Returns cleaned photos (ER1)."""
    files = [f for f in files if f]
    try:
        checks.check_count(already, len(files))
        ready = []
        for f in files:
            data, content_type, ext = checks.clean(_read(f), f.name)
            ready.append((data, content_type, ext, f.name[:200]))
        return ready
    except checks.PhotoRejected as e:
        raise PhotoError("ER1", str(e))


def add_photos(user, report, files):
    """Save new photos on a report. Call inside the same transaction that
    saves the report, so a failed upload undoes the whole save (ER2)."""
    if not files:
        return []
    if not is_owner(user, report):
        raise PhotoError("ER4", "Only the person who posted this can add photos.")
    if report.status not in EDITABLE:
        raise PhotoError("ER8", "Photos can't be changed once a report has moved on.")
    ready = prepare(files, already=report.photos.count())

    storage = get_storage()
    saved_keys = []

    def undo():
        for key in saved_keys:
            try:
                storage.delete(key)
            except StorageFailed:
                log.warning("Could not delete %s after a failed upload", key)

    try:
        for data, content_type, ext, _name in ready:
            key = f"reports/{report.pk}/{uuid.uuid4().hex}.{ext}"
            storage.save(key, data, content_type)
            saved_keys.append(key)
    except StorageFailed:
        log.exception("Photo upload failed for report %s", report.pk)
        undo()
        raise PhotoError("ER2", UPLOAD_FAILED)

    # If saving the rows fails, the files just uploaded are deleted too (C4).
    try:
        with transaction.atomic():
            return [Photo.objects.create(report=report, s3_key=key, content_type=ct,
                                         size_bytes=len(data), original_name=name)
                    for key, (data, ct, _ext, name) in zip(saved_keys, ready, strict=True)]
    except Exception:
        undo()
        raise


@transaction.atomic
def remove_photo(user, photo):
    photo = Photo.objects.select_for_update().select_related("report").get(pk=photo.pk)
    if not is_owner(user, photo.report):
        raise PhotoError("ER4", "Only the person who posted this can remove its photos.")
    if photo.report.status not in EDITABLE:
        raise PhotoError("ER8", "Photos can't be changed once a report has moved on.")
    key, photo_id = photo.s3_key, photo.pk
    photo.delete()

    def delete_file():
        try:
            get_storage().delete(key)
        except StorageFailed:
            log.warning("Photo row %s removed but its file %s is still in storage", photo_id, key)

    transaction.on_commit(delete_file)


def can_see(user, photo):
    return visibility.can_see_photos(user, photo.report)


def link_for(user, photo):
    """A link to the photo that works for 15 minutes (F2), or ER4."""
    if not can_see(user, photo):
        raise PhotoError("ER4", "You can't see this photo.")
    return get_storage().link(photo)

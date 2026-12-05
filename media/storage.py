"""Where photo files live (F1, F2, E2).

- Live site: the private S3 bucket named in AWS_STORAGE_BUCKET_NAME. Public
  access is blocked; a photo can only be opened through a pre-signed link
  that stops working after 15 minutes. The server gets its AWS rights from
  the Elastic Beanstalk instance role, so no AWS keys are stored anywhere.
- Laptops and tests (no bucket set): a private folder (PRIVATE_MEDIA_ROOT)
  that the web server never serves directly. Links go through our own view
  with a signed token that also stops working after 15 minutes.

Both give the same three operations: save, delete and link.
"""
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.urls import reverse

LINK_SECONDS = 15 * 60
_SALT = "photo-link"


class StorageFailed(Exception):
    """Saving or deleting a file failed (ER2)."""


class LocalStorage:
    def __init__(self, root):
        self.root = Path(root)

    def _path(self, key):
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise StorageFailed("Bad file name")
        return path

    def save(self, key, data, content_type):
        try:
            path = self._path(key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        except OSError as e:
            raise StorageFailed(str(e)) from e

    def delete(self, key):
        try:
            self._path(key).unlink(missing_ok=True)
        except OSError as e:
            raise StorageFailed(str(e)) from e

    def open(self, key):
        return self._path(key).open("rb")

    def link(self, photo):
        token = signing.TimestampSigner(salt=_SALT).sign(str(photo.pk))
        return reverse("media:file", args=[photo.pk]) + "?t=" + token


def check_token(photo_id, token):
    """True if the link for this photo is real and not older than 15 minutes."""
    try:
        value = signing.TimestampSigner(salt=_SALT).unsign(token or "", max_age=LINK_SECONDS)
    except signing.BadSignature:
        return False
    return value == str(photo_id)


class S3Storage:
    def __init__(self, bucket, region):
        import boto3                         # only needed on the live site
        from botocore.config import Config
        self.bucket = bucket
        self.client = boto3.client(
            "s3", region_name=region,
            config=Config(signature_version="s3v4", retries={"max_attempts": 3},
                          connect_timeout=5, read_timeout=20))

    def save(self, key, data, content_type):
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=data,
                                   ContentType=content_type,
                                   ServerSideEncryption="AES256")
        except Exception as e:                # botocore errors, timeouts
            raise StorageFailed(str(e)) from e

    def delete(self, key):
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except Exception as e:
            raise StorageFailed(str(e)) from e

    def link(self, photo):
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": photo.s3_key},
            ExpiresIn=LINK_SECONDS)


_cached = {}


def get_storage():
    bucket = getattr(settings, "AWS_STORAGE_BUCKET_NAME", "")
    key = (bucket, str(settings.PRIVATE_MEDIA_ROOT))
    if key not in _cached:
        if bucket:
            _cached[key] = S3Storage(bucket, settings.AWS_S3_REGION_NAME)
        else:
            _cached[key] = LocalStorage(settings.PRIVATE_MEDIA_ROOT)
    return _cached[key]

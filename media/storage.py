"""Where photo files live (F1, F2, E2).

- Live site: the private S3 bucket named in AWS_STORAGE_BUCKET_NAME. Public
  access is blocked. The server gets its AWS rights from the Elastic
  Beanstalk instance role, so no AWS keys are stored anywhere.
- Laptops and tests (no bucket set): a private folder (PRIVATE_MEDIA_ROOT)
  that the web server never serves directly.

Both give the same three operations: save, delete and read. Browsers never
get a link to the bucket: every photo is read here and sent by our own page,
which checks who is logged in each time (see views.py). An earlier version
sent people to a 15-minute pre-signed S3 link instead, but anyone holding
that link (for example in a logged-out incognito window) could open it.
"""
from pathlib import Path

from django.conf import settings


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

    def read(self, key):
        try:
            return self._path(key).read_bytes()
        except OSError as e:
            raise StorageFailed(str(e)) from e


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

    def read(self, key):
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except Exception as e:
            raise StorageFailed(str(e)) from e

    def privacy_report(self):
        """What AWS says about the bucket, for the check_photo_privacy command."""
        lines = []
        try:
            block = self.client.get_public_access_block(Bucket=self.bucket)[
                "PublicAccessBlockConfiguration"]
            ok = all(block.values())
            lines.append(("OK" if ok else "PROBLEM") + f": Block Public Access = {block}")
        except Exception as e:
            lines.append(f"PROBLEM: no Block Public Access setting found ({e})")
        try:
            status = self.client.get_bucket_policy_status(Bucket=self.bucket)["PolicyStatus"]
            lines.append(("PROBLEM: the bucket policy makes it public" if status.get("IsPublic")
                          else "OK: the bucket policy is not public"))
        except Exception:
            lines.append("OK: the bucket has no bucket policy")
        return lines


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

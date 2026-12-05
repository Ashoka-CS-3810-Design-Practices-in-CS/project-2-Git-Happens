"""Photo checks that need no database (F1, ER1, C4 in A5).

- the real file type is read from the file's first bytes, not trusted from
  its name or what the browser says
- only JPEG, PNG and WebP, at most 10 MB each, at most 5 per report
- every photo is opened and saved again, which removes hidden data such as
  the GPS position a phone stores in it (EXIF), and turns it the right way up
"""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 10 * 1024 * 1024
MAX_PER_REPORT = 5
MAX_SIDE = 2560            # bigger pictures are shrunk to this many pixels

TYPES = {"image/jpeg": ("JPEG", "jpg"), "image/png": ("PNG", "png"),
         "image/webp": ("WEBP", "webp")}

WRONG_TYPE = "Photos must be JPEG, PNG or WebP."
TOO_BIG = "Each photo can be at most 10 MB."
TOO_MANY = f"A report can have at most {MAX_PER_REPORT} photos."
BROKEN = "This file isn't a picture we can open. Try another photo."


class PhotoRejected(ValueError):
    """The photo breaks a rule (ER1). The message is for people."""


def sniff(head):
    """The real type from the first bytes of a file, or None."""
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def check_count(already, adding):
    if already + adding > MAX_PER_REPORT:
        left = max(0, MAX_PER_REPORT - already)
        raise PhotoRejected(TOO_MANY + (f" You can add {left} more." if left else
                                        " Remove one before adding another."))


def clean(data, name=""):
    """Check one photo and return (cleaned bytes, content type, extension).

    Raises PhotoRejected with a clear message (ER1).
    """
    label = f'"{name}": ' if name else ""
    if not data:
        raise PhotoRejected(label + BROKEN)
    if len(data) > MAX_BYTES:
        raise PhotoRejected(label + TOO_BIG)
    content_type = sniff(data[:16])
    if content_type is None:
        raise PhotoRejected(label + WRONG_TYPE)
    fmt, ext = TYPES[content_type]
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(data))
        img.seek(0)                       # first frame of an animation
        img = ImageOps.exif_transpose(img)
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        if fmt == "JPEG" and img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        out = io.BytesIO()
        # Saving without exif=... / pnginfo=... drops the hidden data
        options = {"quality": 88, "optimize": True} if fmt in ("JPEG", "WEBP") else {}
        img.save(out, format=fmt, **options)
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise PhotoRejected(label + BROKEN)
    cleaned = out.getvalue()
    if len(cleaned) > MAX_BYTES:
        raise PhotoRejected(label + TOO_BIG)
    return cleaned, content_type, ext

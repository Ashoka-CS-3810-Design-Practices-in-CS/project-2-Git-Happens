"""White-box tests for the photo checks (T1/T2: ER1, C4). Need only Pillow."""
import io
import unittest

from PIL import Image

from media import checks


def picture(fmt="JPEG", size=(40, 30), exif=None, mode="RGB"):
    out = io.BytesIO()
    img = Image.new(mode, size, "blue")
    kwargs = {"exif": exif} if exif is not None else {}
    img.save(out, format=fmt, **kwargs)
    return out.getvalue()


class PhotoCheckTests(unittest.TestCase):
    def test_jpeg_png_and_webp_are_accepted(self):
        for fmt, ctype in (("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")):
            data, content_type, _ = checks.clean(picture(fmt))
            self.assertEqual(content_type, ctype)
            self.assertEqual(checks.sniff(data[:16]), ctype)

    def test_real_type_is_read_from_the_file_not_the_name(self):  # ER1
        with self.assertRaises(checks.PhotoRejected) as e:
            checks.clean(b"GIF89a" + b"\x00" * 100, "cat.jpg")
        self.assertIn("JPEG, PNG or WebP", str(e.exception))

    def test_a_text_file_called_jpg_is_refused(self):  # ER1
        with self.assertRaises(checks.PhotoRejected):
            checks.clean(b"\xff\xd8\xff" + b"not really a picture" * 10, "notes.jpg")

    def test_over_10_mb_is_refused(self):  # ER1, boundary
        with self.assertRaises(checks.PhotoRejected) as e:
            checks.clean(b"\xff\xd8\xff" + b"\x00" * checks.MAX_BYTES, "big.jpg")
        self.assertIn("10 MB", str(e.exception))

    def test_gps_and_other_hidden_data_are_removed(self):  # C4, NFR5
        exif = Image.Exif()
        exif[0x010F] = "PhoneMaker"          # camera make
        exif[0x8825] = {1: "N", 2: (28.0, 56.0, 45.0)}   # GPS
        original = picture(exif=exif)
        self.assertIn(b"PhoneMaker", original)
        data, _, _ = checks.clean(original)
        self.assertNotIn(b"PhoneMaker", data)
        self.assertFalse(Image.open(io.BytesIO(data)).getexif())

    def test_sideways_phone_photo_is_turned_upright(self):
        exif = Image.Exif()
        exif[0x0112] = 6                     # "rotate 90 degrees" flag
        data, _, _ = checks.clean(picture(size=(40, 30), exif=exif))
        self.assertEqual(Image.open(io.BytesIO(data)).size, (30, 40))

    def test_png_with_transparency_still_works(self):
        data, ctype, _ = checks.clean(picture("PNG", mode="RGBA"))
        self.assertEqual(ctype, "image/png")

    def test_huge_picture_is_shrunk(self):
        data, _, _ = checks.clean(picture(size=(5000, 100)))
        self.assertEqual(max(Image.open(io.BytesIO(data)).size), checks.MAX_SIDE)

    def test_at_most_five(self):  # ER1, boundary
        checks.check_count(0, 5)
        checks.check_count(4, 1)
        with self.assertRaises(checks.PhotoRejected) as e:
            checks.check_count(4, 2)
        self.assertIn("add 1 more", str(e.exception))
        with self.assertRaises(checks.PhotoRejected):
            checks.check_count(5, 1)


if __name__ == "__main__":
    unittest.main()

import unittest

# support sets up the import path for split_fuji_mraw, so it is imported first
from support import EXPOSURES, jpeg_segment, preview_jpeg
from split_fuji_mraw.jpeg import JPEG

DATA = b'\xff\xd8\x00\x00\xff\xd9'


class TypeCheckTests(unittest.TestCase):
    def test_rejects_non_bytes(self):
        with self.assertRaises(TypeError):
            JPEG(list(DATA))

    def test_accepts_bytes_and_bytearray(self):
        for data in (DATA, bytearray(DATA)):
            with self.subTest(type=type(data).__name__):
                self.assertEqual(JPEG(data).bytes, DATA)


class InvalidJpegTests(unittest.TestCase):
    def test_too_short(self):
        with self.assertRaisesRegex(ValueError, 'at least 6 bytes'):
            JPEG(b'\xff\xd8\xff\xd9')

    def test_missing_start_marker(self):
        with self.assertRaisesRegex(ValueError, 'Invalid JPEG'):
            JPEG(b'\x00\x00' + DATA[2:])

    def test_missing_end_marker(self):
        with self.assertRaisesRegex(ValueError, 'Invalid JPEG'):
            JPEG(DATA[:-2] + b'\x00\x00')


class KeepsDataTests(unittest.TestCase):
    def test_later_changes_to_the_input_are_ignored(self):
        data = bytearray(DATA)
        jpeg = JPEG(data)
        data[2] = 0x55
        self.assertEqual(jpeg.bytes, DATA)


class ExifLocationTests(unittest.TestCase):
    def test_exif_first(self):
        jpeg = JPEG(preview_jpeg(EXPOSURES[0]))
        self.assertEqual(jpeg.tiff_offset, 12)
        self.assertEqual(jpeg.bytes[12:16], b'II*\x00')
        self.assertEqual(jpeg.exif_tags['ExposureTime'].value, EXPOSURES[0][1])

    def test_exif_after_other_segments(self):
        # The comment contains bytes that look like an APP1 marker, and an XMP APP1 comes first
        jpeg = JPEG(preview_jpeg(EXPOSURES[0], app0=True))
        self.assertEqual(jpeg.bytes[jpeg.tiff_offset:jpeg.tiff_offset + 4], b'II*\x00')
        self.assertGreater(jpeg.tiff_offset, 12)
        self.assertEqual(jpeg.exif_tags['ExposureTime'].value, EXPOSURES[0][1])

    def test_exif_tags_are_read_once(self):
        jpeg = JPEG(preview_jpeg(EXPOSURES[0]))
        self.assertIs(jpeg.exif_tags, jpeg.exif_tags)

    def test_no_exif(self):
        jpeg = JPEG(b'\xff\xd8' + jpeg_segment(0xE0, b'JFIF\x00') + jpeg_segment(0xE1, b'other data') + b'\xff\xd9')
        self.assertIsNone(jpeg.tiff_offset)
        self.assertEqual(jpeg.exif_tags, {})

    def test_segment_longer_than_the_file(self):
        # The EXIF segment says it is longer than the data, so it is not trusted
        exif = jpeg_segment(0xE1, b'Exif\x00\x00' + bytes(20))
        jpeg = JPEG(b'\xff\xd8' + exif[:10] + b'\xff\xd9')
        self.assertIsNone(jpeg.tiff_offset)
        self.assertEqual(jpeg.exif_tags, {})

    def test_stops_at_the_image_data(self):
        # Bytes that look like an EXIF segment after the start of scan are image data
        exif = jpeg_segment(0xE1, b'Exif\x00\x00' + bytes(20))
        jpeg = JPEG(b'\xff\xd8' + jpeg_segment(0xDA, b'\x00') + exif + b'\xff\xd9')
        self.assertIsNone(jpeg.tiff_offset)


if __name__ == '__main__':
    unittest.main()

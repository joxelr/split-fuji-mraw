import unittest

# support sets up the import path for split_fuji_mraw, so it is imported first
from support import build_mraw, build_single_raf
from split_fuji_mraw.describe import describe
from split_fuji_mraw.raf import RAF

CAMERA = ('FUJIFILM', 'X100VI')


class ReadableTests(unittest.TestCase):
    def test_multiple_raw_file(self):
        text = describe(RAF(build_mraw(camera=CAMERA)))
        self.assertEqual(text.splitlines(), [
            'Camera: FUJIFILM X100VI',
            'Type: Multiple-RAW, 3 images',
            'Preview JPEG: yes',
            'Image 1: 1/150 sec at f/2.2, ISO 125 (+0)',
            'Image 2: 1/1250 sec at f/2.2, ISO 125 (-3)',
            'Image 3: 1/18 sec at f/2.2, ISO 125 (+3)',
            '',
            'Preview EXIF',
            '  Exposure Time: 1/150',
            '  F Number: 2.2',
            '  ISO: 125',
            '  Shutter Speed Value: 7.20 Tv',
            '  Aperture Value: 2.30 Av',
            '  Brightness Value: 5.70 Bv',
            '  Exposure Compensation: +0',
        ])

    def test_single_image_file(self):
        text = describe(RAF(build_single_raf()))
        self.assertIn('Type: Single image', text)
        self.assertIn('Image 1: 1/150 sec at f/2.2, ISO 125 (+0)', text)
        self.assertNotIn('Camera:', text)  # the test file has no make and model
        self.assertIn('  Exposure Time: 1/150', text)

    def test_without_a_preview(self):
        text = describe(RAF(build_single_raf(with_preview=False)))
        self.assertIn('Preview JPEG: none', text)
        self.assertIn('Image 1: no exposure data', text)
        self.assertNotIn('Preview EXIF', text)

    def test_leaves_out_the_technical_details(self):
        text = describe(RAF(build_mraw()))
        for detail in ('offset', 'length', '0x829A', 'RATIONAL', 'FF179503'):  # FF179503 is the camera number
            self.assertNotIn(detail, text)


class DetailedTests(unittest.TestCase):
    def setUp(self):
        self.text = describe(RAF(build_mraw(camera=CAMERA)), detailed=True)

    def test_starts_with_the_readable_report(self):
        self.assertTrue(self.text.startswith(describe(RAF(build_mraw(camera=CAMERA)))))

    def test_directory(self):
        self.assertIn('RAF directory', self.text)
        self.assertIn('is_mraw: 1', self.text)
        self.assertIn('preview_offset: ', self.text)
        self.assertIn('cfa_length: 400', self.text)

    def test_mraw_header_and_entries(self):
        self.assertIn('MRAW header', self.text)
        self.assertIn('image_count: 3', self.text)
        entry_2 = self.text.split('  Entry 2\n')[1].split('  Entry 3\n')[0].splitlines()
        self.assertTrue(entry_2[0].startswith('    image_offset: '))
        self.assertTrue(entry_2[1].startswith('    image_length: '))
        self.assertIn('    ExposureCompensation: (-300, 100)', entry_2)
        self.assertIn('    ISO: (125,)', entry_2)
        self.assertNotIn('entries_data', self.text)

    def test_preview_exif_tags(self):
        self.assertIn('Preview EXIF tags', self.text)
        self.assertIn('0x829A ExposureTime RATIONAL x1 at ', self.text)
        self.assertIn('= (10, 1500) -> 1/150', self.text)
        self.assertIn("0x010F Make ASCII x9 at ", self.text)

    def test_says_that_only_known_tags_are_shown(self):
        self.assertIn('Only the tags this tool knows', self.text)

    def test_exif_tags_are_also_in_the_summary(self):
        self.assertIn('Preview EXIF\n  Exposure Time: 1/150', self.text)

    def test_header(self):
        self.assertIn("camera_number: 'FF179503'", self.text)
        self.assertIn("camera_model: 'X100VI'", self.text)

    def test_single_image_file_has_no_mraw_header(self):
        text = describe(RAF(build_single_raf()), detailed=True)
        self.assertIn('RAF directory', text)
        self.assertNotIn('MRAW header', text)


if __name__ == '__main__':
    unittest.main()

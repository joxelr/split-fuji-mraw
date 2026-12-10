import unittest

# support sets up the import path for split_fuji_mraw and web_split, so it is imported first
from support import EXPOSURES, build_mraw, build_single_raf, preview_jpeg
from web_split import split_js_upload, split_upload


class SplitUploadTests(unittest.TestCase):
    def test_splits_a_multiple_raw_file(self):
        result = split_upload('IMG_0001.RAF', build_mraw(camera=('FUJIFILM', 'X100VI')))
        self.assertIsNone(result['error'])
        self.assertEqual(result['camera'], 'FUJIFILM X100VI')
        self.assertEqual(result['exposure'], '1/150 sec at f/2.2, ISO 125 (+0)')
        self.assertTrue(result['is_mraw'])
        self.assertEqual([file['name'] for file in result['files']],
                         ['IMG_0001-Image-1-EV+0.RAF', 'IMG_0001-Image-2-EV-3.RAF', 'IMG_0001-Image-3-EV+3.RAF'])
        self.assertEqual([file['exposure'] for file in result['files']],
                         ['1/150 sec at f/2.2, ISO 125 (+0)', '1/1250 sec at f/2.2, ISO 125 (-3)',
                          '1/18 sec at f/2.2, ISO 125 (+3)'])
        for file in result['files']:
            self.assertIsInstance(file['data'], bytes)

    def test_each_file_has_its_settings_as_fields(self):
        files = split_upload('IMG_0001.RAF', build_mraw())['files']
        self.assertEqual([file['settings'] for file in files], [
            {'shutter_speed': '1/150', 'aperture': '2.2', 'iso': '125', 'compensation': '+0'},
            {'shutter_speed': '1/1250', 'aperture': '2.2', 'iso': '125', 'compensation': '-3'},
            {'shutter_speed': '1/18', 'aperture': '2.2', 'iso': '125', 'compensation': '+3'},
        ])

    def test_the_name_is_cut_down_to_its_stem(self):
        result = split_upload('holiday/IMG_0001.raf', build_mraw())
        self.assertTrue(result['files'][0]['name'].startswith('IMG_0001-Image-1'))

    def test_file_with_one_image(self):
        result = split_upload('SINGLE.RAF', build_single_raf())
        self.assertIsNone(result['error'])
        self.assertFalse(result['is_mraw'])
        self.assertEqual(result['files'], [])

    def test_the_preview_is_the_one_of_the_input_file(self):
        # One preview for the file: the images share it, only their EXIF numbers differ
        self.assertEqual(split_upload('IMG.RAF', build_mraw())['preview'], preview_jpeg(EXPOSURES[0]))

    def test_preview_is_none_when_there_is_none(self):
        self.assertIsNone(split_upload('IMG.RAF', build_single_raf(with_preview=False))['preview'])

    def test_no_preview_when_the_file_cannot_be_read(self):
        self.assertIsNone(split_upload('OTHER.RAF', b'\xff' * 300)['preview'])

    def test_camera_is_none_without_camera_tags(self):
        self.assertIsNone(split_upload('IMG.RAF', build_mraw())['camera'])

    def test_file_that_is_not_a_raf(self):
        result = split_upload('OTHER.RAF', b'\xff' * 300)
        self.assertEqual(result['error'], 'This is not a supported Fujifilm RAW file.')
        self.assertEqual(result['files'], [])

    def test_damaged_file(self):
        result = split_upload('DAMAGED.RAF', build_mraw()[:-10])
        self.assertEqual(result['error'], 'An additional image is outside the data of the file.')
        self.assertEqual(result['files'], [])


class FakeUint8Array:
    """Stands in for the JavaScript Uint8Array that Pyodide gives to Python, which has to_bytes()."""
    def __init__(self, data):
        self.data = data

    def to_bytes(self):
        return self.data


class SplitJsUploadTests(unittest.TestCase):
    def test_takes_the_bytes_of_a_javascript_array(self):
        data = build_mraw()
        self.assertEqual(split_js_upload('IMG.RAF', FakeUint8Array(data)), split_upload('IMG.RAF', data))


if __name__ == '__main__':
    unittest.main()

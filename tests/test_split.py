import dataclasses
import unittest
from unittest import mock

# support sets up the import path for split_fuji_mraw, so it is imported first
import support
from support import EXPOSURES, build_mraw, build_single_raf, preview_jpeg
from split_fuji_mraw.raf import RAF
from split_fuji_mraw.split import Exposure, SplitFile, bias_labels, camera_name, preview_jpeg_file, split_images


class ExposureTests(unittest.TestCase):
    def test_all_settings(self):
        exposure = Exposure.from_raf(RAF(build_mraw()))
        self.assertEqual(exposure, Exposure(shutter_speed='1/150', aperture='2.2', iso='125', compensation='+0'))
        self.assertEqual(str(exposure), '1/150 sec at f/2.2, ISO 125 (+0)')

    def test_settings_of_each_image(self):
        shown = [str(Exposure.from_raf(image)) for image in RAF(build_mraw()).images]
        self.assertEqual(shown, ['1/150 sec at f/2.2, ISO 125 (+0)',
                                 '1/1250 sec at f/2.2, ISO 125 (-3)',
                                 '1/18 sec at f/2.2, ISO 125 (+3)'])

    def test_without_an_aperture(self):
        exposure = Exposure.from_raf(RAF(build_mraw(f_number=False)))
        self.assertIsNone(exposure.aperture)
        self.assertEqual(str(exposure), '1/150 sec, ISO 125 (+0)')

    def test_without_a_preview(self):
        exposure = Exposure.from_raf(RAF(build_single_raf(with_preview=False)))
        self.assertEqual(exposure, Exposure(None, None, None, None))
        self.assertEqual(str(exposure), 'no exposure data')

    def test_is_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            Exposure(None, None, None, None).iso = '100'  # type: ignore[misc]


class CameraNameTests(unittest.TestCase):
    def test_make_and_model(self):
        self.assertEqual(camera_name(RAF(build_mraw(camera=('FUJIFILM', 'X100VI')))), 'FUJIFILM X100VI')

    def test_without_camera_tags(self):
        self.assertIsNone(camera_name(RAF(build_mraw())))

    def test_without_a_preview(self):
        self.assertIsNone(camera_name(RAF(build_single_raf(with_preview=False))))


class SplitImagesTests(unittest.TestCase):
    def test_one_file_for_each_image(self):
        raf = RAF(build_mraw())
        files = split_images(raf, 'IMG_0001')
        self.assertEqual([file.name for file in files], ['IMG_0001-Image-1-EV+0.RAF', 'IMG_0001-Image-2-EV-3.RAF', 'IMG_0001-Image-3-EV+3.RAF'])
        self.assertEqual([file.data for file in files], [bytes(image) for image in raf.images])
        self.assertEqual([str(file.exposure) for file in files],
                         ['1/150 sec at f/2.2, ISO 125 (+0)',
                          '1/1250 sec at f/2.2, ISO 125 (-3)',
                          '1/18 sec at f/2.2, ISO 125 (+3)'])

    def test_images_with_the_same_bias_are_only_numbered(self):
        same_bias = [((0, 100), time, f_number, iso) for _, time, f_number, iso in EXPOSURES]
        with mock.patch.object(support, 'EXPOSURES', same_bias):
            raf = RAF(build_mraw())
        self.assertEqual([file.name for file in split_images(raf, 'IMG')],
                         [f'IMG-Image-{n}.RAF' for n in (1, 2, 3)])

    def test_the_files_are_raf_files_with_one_image(self):
        for file in split_images(RAF(build_mraw()), 'IMG'):
            self.assertFalse(RAF(file.data).is_mraw)

    def test_a_file_with_one_image_has_nothing_to_split(self):
        self.assertEqual(split_images(RAF(build_single_raf()), 'SINGLE'), [])

    def test_is_frozen(self):
        file = split_images(RAF(build_mraw()), 'IMG')[0]
        with self.assertRaises(dataclasses.FrozenInstanceError):
            file.name = 'other'  # type: ignore[misc]


def exposures(*biases):
    return [Exposure('1/100', '2', '200', bias) for bias in biases]


class BiasLabelsTests(unittest.TestCase):
    def test_different_biases(self):
        self.assertEqual(bias_labels(exposures('+0', '-3', '+0.67')), ['-EV+0', '-EV-3', '-EV+0.67'])

    def test_repeated_bias(self):
        self.assertEqual(bias_labels(exposures('+0', '-3', '+0')), ['', '', ''])

    def test_missing_bias(self):
        self.assertEqual(bias_labels(exposures('+0', None, '+3')), ['', '', ''])

    def test_one_image_has_nothing_to_tell_apart(self):
        self.assertEqual(bias_labels(exposures('+0')), [''])

    def test_no_images(self):
        self.assertEqual(bias_labels([]), [])


class PreviewFileTests(unittest.TestCase):
    def test_the_preview_jpeg(self):
        file = preview_jpeg_file(RAF(build_mraw()), 'IMG_0001')
        self.assertEqual(file, SplitFile('IMG_0001.JPG', preview_jpeg(EXPOSURES[0]),
                                         Exposure('1/150', '2.2', '125', '+0')))

    def test_without_a_preview(self):
        with self.assertRaisesRegex(ValueError, 'no embedded JPEG preview'):
            preview_jpeg_file(RAF(build_single_raf(with_preview=False)), 'IMG')

    def test_a_file_with_one_image_has_a_preview_too(self):
        self.assertEqual(preview_jpeg_file(RAF(build_single_raf()), 'SINGLE').name, 'SINGLE.JPG')


if __name__ == '__main__':
    unittest.main()

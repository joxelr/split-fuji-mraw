import dataclasses
import struct
import unittest

# support sets up the import path for split_fuji_mraw, so it is imported first
from support import (CAMERA_NAME_OFFSET, CFA_HEADER_LENGTH, CFA_LENGTHS, EXPOSURES, FIRST_SECTION_OFFSET, HEADER_SIZE,
                     IS_MRAW_OFFSET, MRAW_ENTRY_SIZE, MRAW_HEADER_SIZE, MRAW_TAG_AREA_SIZE, build_mraw, build_single_raf, cfa_data,
                     cfa_header, raf_directory)
from split_fuji_mraw.exif import EXIF_TAGS
from split_fuji_mraw.raf import MRAW_TAGS, RAF, MRAWHeader, RAFDirectory, RAFHeader, preview_padding


class MrawTagTableTests(unittest.TestCase):
    def test_exif_tags_exist(self):
        linked = [tag for tag in MRAW_TAGS.values() if tag.exif_tag is not None]
        self.assertEqual(len(linked), 4)
        for tag in linked:
            with self.subTest(tag=tag.name):
                self.assertIn(tag.exif_tag, [tag_def.name for tag_def in EXIF_TAGS.values()])

    def test_table_cannot_be_changed(self):
        with self.assertRaises(TypeError):
            MRAW_TAGS[0] = None  # type: ignore


class SplitTests(unittest.TestCase):
    def setUp(self):
        self.data = build_mraw()
        self.raf = RAF(self.data)

    def test_original_reserializes_unchanged(self):
        self.assertEqual(bytes(self.raf), self.data)

    def test_cfa_lengths_come_from_each_segment(self):
        for index, image in enumerate(self.raf.images):
            with self.subTest(image=index + 1):
                directory = RAF(bytes(image)).directory
                self.assertEqual(directory.cfa_length, CFA_LENGTHS[index])
                self.assertEqual(directory.undef3, CFA_LENGTHS[index])

    def test_cfa_ends_at_end_of_file(self):
        for index, image in enumerate(self.raf.images):
            with self.subTest(image=index + 1):
                data = bytes(image)
                directory = RAF(data).directory
                self.assertEqual(directory.cfa_offset + directory.cfa_length, len(data))

    def test_split_images_keep_their_data_and_exposure(self):
        self.assertEqual(len(self.raf.images), 3)
        for index, image in enumerate(self.raf.images):
            with self.subTest(image=index + 1):
                split = RAF(bytes(image))
                self.assertFalse(split.is_mraw)
                self.assertEqual(split.cfa_header, cfa_header(index))
                self.assertEqual(split.cfa, cfa_data(index))
                self.assertEqual(split.exif_tags['ExposureBiasValue'].value, EXPOSURES[index][0])
                self.assertEqual(split.exif_tags['ExposureTime'].value, EXPOSURES[index][1])

    def test_parsing_does_not_copy_the_sensor_data(self):
        for name, section in (('cfa_header', self.raf.cfa_header), ('cfa', self.raf.cfa), ('extra_data', self.raf.extra_data)):
            with self.subTest(section=name):
                self.assertIs(section.obj, self.data)

    def test_later_changes_to_a_bytearray_do_not_change_the_raf(self):
        data = bytearray(self.data)
        raf = RAF(data)
        data[:] = bytes(len(data))
        self.assertEqual(bytes(raf), self.data)

    def test_data_after_an_additional_image_sensor_data_is_kept(self):
        data = bytearray(self.data + b'tail')
        # the length of the third image is the last of the four numbers of its entry
        length_offset = FIRST_SECTION_OFFSET + MRAW_HEADER_SIZE + 2 * MRAW_ENTRY_SIZE + 12
        (length,) = struct.unpack_from('>L', data, length_offset)
        struct.pack_into('>L', data, length_offset, length + 4)
        image = RAF(data).images[2]
        self.assertEqual(image.extra_data, b'tail')
        self.assertTrue(bytes(image).endswith(cfa_data(2) + b'tail'))

    def test_missing_exif_tag(self):
        self.assertNotIn('Make', self.raf.exif_tags)
        self.assertIsNone(self.raf.get_exif_tag_display_value('Make'))


class LazySplitTests(unittest.TestCase):
    def setUp(self):
        self.data = build_mraw()

    def test_images_are_built_on_first_use(self):
        raf = RAF(self.data)
        self.assertNotIn('images', vars(raf))
        images = raf.images
        self.assertEqual(len(images), 3)
        self.assertIs(raf.images, images)

    def test_single_image_file_has_no_split_images(self):
        self.assertEqual(RAF(build_single_raf()).images, [])

    def test_truncated_file_is_an_error(self):
        raf = RAF(self.data[:-10])
        with self.assertRaises(ValueError):
            raf.images


class PreviewPatchTests(unittest.TestCase):
    def check_exposures(self, **preview_options):
        raf = RAF(build_mraw(**preview_options))
        for index, image in enumerate(raf.images):
            with self.subTest(image=index + 1):
                split = RAF(bytes(image))
                self.assertEqual(split.exif_tags['ExposureBiasValue'].value, EXPOSURES[index][0])
                self.assertEqual(split.exif_tags['ExposureTime'].value, EXPOSURES[index][1])
                self.assertEqual(split.exif_tags['PhotographicSensitivity'].value, EXPOSURES[index][3])

    def test_exif_after_other_segments(self):
        self.check_exposures(app0=True)

    def test_preview_without_some_exposure_tags(self):
        self.check_exposures(f_number=False)
        self.assertNotIn('FNumber', RAF(build_mraw(f_number=False)).images[1].exif_tags)


class ApexTests(unittest.TestCase):
    """The shutter speed and aperture values follow the time and f number of each image."""
    def image(self, index, **preview_options):
        return RAF(bytes(RAF(build_mraw(**preview_options)).images[index]))

    def test_shutter_speed_value_follows_the_exposure_time(self):
        # 1/1250 s is 10.29 Tv and 1/18 s is 4.17 Tv; the first image keeps the camera's own 7.2
        for index, expected in enumerate([(720, 100), (1029, 100), (417, 100)]):
            with self.subTest(image=index + 1):
                self.assertEqual(self.image(index).exif_tags['ShutterSpeedValue'].value, expected)

    def test_aperture_value_follows_the_f_number(self):
        # f/5.6 is 4.97 Av
        data = bytearray(build_mraw())
        entry = FIRST_SECTION_OFFSET + MRAW_HEADER_SIZE + MRAW_ENTRY_SIZE
        position = data.index(struct.pack('>BBH', 0, 6, 8), entry)
        struct.pack_into('>ll', data, position + 4, 560, 100)
        self.assertEqual(RAF(data).images[1].exif_tags['ApertureValue'].value, (497, 100))

    def test_a_value_whose_source_did_not_change_keeps_the_camera_value(self):
        # f/2.2 is 2.28 Av, but the camera wrote 2.3 and every image has f/2.2
        for index in range(3):
            with self.subTest(image=index + 1):
                self.assertEqual(self.image(index).exif_tags['ApertureValue'].value, (230, 100))

    def test_brightness_value_is_the_scene_and_is_not_changed(self):
        for index in range(3):
            with self.subTest(image=index + 1):
                self.assertEqual(self.image(index).exif_tags['BrightnessValue'].value, (570, 100))

    def test_preview_without_apex_tags(self):
        image = self.image(1, apex=False)
        self.assertNotIn('ShutterSpeedValue', image.exif_tags)
        self.assertEqual(image.exif_tags['ExposureTime'].value, EXPOSURES[1][1])

    def test_exposure_time_that_does_not_fit_leaves_the_shutter_speed_value(self):
        data = bytearray(build_mraw())
        entry = FIRST_SECTION_OFFSET + MRAW_HEADER_SIZE + MRAW_ENTRY_SIZE
        position = data.index(struct.pack('>BBH', 0, 5, 8), entry)
        struct.pack_into('>ll', data, position + 4, -10, 1500)
        self.assertEqual(RAF(data).images[1].exif_tags['ShutterSpeedValue'].value, (720, 100))


class UnknownMrawTagTests(unittest.TestCase):
    def test_segment_without_an_exposure_tag(self):
        # Image 2 has no ISO tag in its entry, so the preview keeps the ISO it had
        data = bytearray(build_mraw())
        entry = FIRST_SECTION_OFFSET + MRAW_HEADER_SIZE + MRAW_ENTRY_SIZE  # the entry of image 2
        iso = data.index(struct.pack('>BBH', 0, 7, 4), entry)
        data[iso + 1] = 99  # an unknown tag number
        image = RAF(data).images[1]
        self.assertEqual(image.exif_tags['PhotographicSensitivity'].value, EXPOSURES[0][3])
        self.assertEqual(image.exif_tags['ExposureTime'].value, EXPOSURES[1][1])

    def patched_image_2(self, tag_number, size, value_format, *value):
        """Image 2 of a file where the entry of image 2 holds this value for the tag."""
        data = bytearray(build_mraw())
        entry = FIRST_SECTION_OFFSET + MRAW_HEADER_SIZE + MRAW_ENTRY_SIZE
        position = data.index(struct.pack('>BBH', 0, tag_number, size), entry)
        struct.pack_into(value_format, data, position + 4, *value)
        return RAF(data).images[1]

    def test_value_that_does_not_fit_leaves_the_preview_as_it_was(self):
        # An ISO of 70000 does not fit in the 16 bits of the EXIF tag, and a negative exposure time does not fit either
        for tag_number, size, value_format, value, name in (
                (7, 4, '>L', (70000,), 'PhotographicSensitivity'),
                (5, 8, '>ll', (-10, 1500), 'ExposureTime')):
            with self.subTest(tag=name):
                image = self.patched_image_2(tag_number, size, value_format, *value)
                self.assertEqual(image.exif_tags[name].value, EXPOSURES[0][3 if name == 'PhotographicSensitivity' else 1])
                self.assertEqual(image.exif_tags['ExposureBiasValue'].value, EXPOSURES[1][0])  # the others are patched

    def test_unknown_tags_are_skipped(self):
        known = RAF(build_mraw())
        raf = RAF(build_mraw(unknown_mraw_tag=True))
        self.assertEqual(raf.mraw_header.entries[1].tags, known.mraw_header.entries[1].tags)
        self.assertEqual([bytes(image) for image in raf.images], [bytes(image) for image in known.images])


class MrawHeaderTests(unittest.TestCase):
    def header(self, **options):
        data = build_mraw(**options)
        length = MRAW_HEADER_SIZE + (16 + options.get('tag_area', MRAW_TAG_AREA_SIZE)) * len(EXPOSURES)
        return data[FIRST_SECTION_OFFSET:FIRST_SECTION_OFFSET + length]

    def test_entries(self):
        header = MRAWHeader.from_bytes(self.header())
        self.assertEqual(header.image_count, 3)
        self.assertEqual(header.additional_images, 2)
        self.assertEqual(len(header.entries), 3)
        self.assertEqual(header.entries[0].image_offset, 0)
        self.assertEqual(header.entries[1].tags['ExposureTime'], EXPOSURES[1][1])

    def test_entry_size_comes_from_the_header(self):
        for tag_area in (40, 64, 100):
            with self.subTest(tag_area=tag_area):
                raf = RAF(build_mraw(tag_area=tag_area))
                self.assertEqual(raf.mraw_header.tag_area_size, tag_area)
                for index, image in enumerate(raf.images):
                    split = RAF(bytes(image))
                    self.assertEqual(split.cfa, cfa_data(index))
                    self.assertEqual(split.exif_tags['ExposureTime'].value, EXPOSURES[index][1])

    def test_tag_area_too_small_for_the_tags(self):
        data = bytearray(self.header())
        struct.pack_into('>H', data, 40, 20)  # the size of the tags in each entry; the tags need 40
        with self.assertRaisesRegex(ValueError, 'outside its entry'):
            MRAWHeader.from_bytes(data)

    def test_image_count_must_match_the_additional_images(self):
        data = bytearray(self.header())
        struct.pack_into('>L', data, 20, 5)  # the number of additional images
        with self.assertRaisesRegex(ValueError, 'additional images'):
            MRAWHeader.from_bytes(data)

    def test_bytes_after_the_entries_are_kept(self):
        data = self.header() + b'\x01\x02\x03'
        self.assertEqual(bytes(MRAWHeader.from_bytes(data)), data)

    def test_cannot_be_changed(self):
        header = MRAWHeader.from_bytes(self.header())
        with self.assertRaises(dataclasses.FrozenInstanceError):
            header.image_count = 1  # type: ignore
        with self.assertRaises(dataclasses.FrozenInstanceError):
            header.entries[0].image_offset = 1  # type: ignore


class InvalidInputTests(unittest.TestCase):
    def test_rejects_non_bytes(self):
        with self.assertRaises(TypeError):
            RAF(list(build_mraw()))

    def test_accepts_bytes_and_bytearray(self):
        for data in (build_mraw(), bytearray(build_mraw())):
            with self.subTest(type=type(data).__name__):
                self.assertEqual(len(RAF(data).images), 3)

    def test_multiple_raw_flag_without_a_header(self):
        data = bytearray(build_single_raf())
        struct.pack_into('>L', data, IS_MRAW_OFFSET, 1)  # the directory's is_mraw field
        raf = RAF(data)
        self.assertTrue(raf.is_mraw)
        with self.assertRaises(ValueError):
            raf.images


class InvalidFileTests(unittest.TestCase):
    def test_not_a_raf_file(self):
        with self.assertRaisesRegex(ValueError, 'not a supported Fujifilm RAW file'):
            RAF(b'\xff' * 300)

    def test_section_beyond_the_end_of_the_file(self):
        data = build_single_raf()
        for cut in (1, CFA_LENGTHS[0], CFA_LENGTHS[0] + CFA_HEADER_LENGTH + 5):
            with self.subTest(cut=cut):
                with self.assertRaisesRegex(ValueError, 'beyond the end'):
                    RAF(data[:-cut])

    def test_mraw_header_shorter_than_its_entries(self):
        data = build_mraw()
        directory = RAFDirectory.from_bytes(data[HEADER_SIZE:FIRST_SECTION_OFFSET])
        short = dataclasses.replace(directory, mraw_header_length=directory.mraw_header_length - 40)
        with self.assertRaisesRegex(ValueError, 'MRAW Header'):
            RAF(data[:HEADER_SIZE] + bytes(short) + data[FIRST_SECTION_OFFSET:])

    def test_too_short_for_the_header_and_directory(self):
        with self.assertRaisesRegex(ValueError, 'at least 148 bytes'):
            RAF(build_single_raf()[:FIRST_SECTION_OFFSET - 1])

    def test_header_and_directory_sizes(self):
        data = build_single_raf()
        with self.assertRaisesRegex(ValueError, 'exactly 60 bytes'):
            RAFHeader.from_bytes(data[:HEADER_SIZE - 1])
        with self.assertRaisesRegex(ValueError, 'exactly 88 bytes'):
            RAFDirectory.from_bytes(data[HEADER_SIZE:FIRST_SECTION_OFFSET - 1])

    def test_header_fields(self):
        header = RAFHeader.from_bytes(build_single_raf()[:HEADER_SIZE])
        self.assertEqual((header.file_id, header.format_version, header.camera_number),
                         ('FUJIFILMCCD-RAW ', '0201', 'FF179503'))
        self.assertEqual(header.camera_model.rstrip('\x00'), 'X100VI')
        self.assertEqual(bytes(header), build_single_raf()[:HEADER_SIZE])
        with self.assertRaises(dataclasses.FrozenInstanceError):
            header.camera_model = 'other'  # pyright: ignore[reportAttributeAccessIssue]

    def test_header_that_is_not_one(self):
        with self.assertRaisesRegex(ValueError, 'not a supported Fujifilm RAW file'):
            RAFHeader.from_bytes(b'X' + build_single_raf()[1:HEADER_SIZE])

    def test_mraw_header_that_is_not_one(self):
        data = build_mraw()
        header = data[FIRST_SECTION_OFFSET:FIRST_SECTION_OFFSET + MRAW_HEADER_SIZE]
        with self.assertRaisesRegex(ValueError, 'Multiple-RAW'):
            MRAWHeader.from_bytes(b'X' + header[1:])
        with self.assertRaisesRegex(ValueError, 'at least 44 bytes'):
            MRAWHeader.from_bytes(header[:-1])

    def test_mraw_tag_with_the_wrong_size(self):
        data = bytearray(build_mraw())
        iso = data.index(struct.pack('>BBH', 0, 7, 4), FIRST_SECTION_OFFSET)
        data[iso + 2:iso + 4] = struct.pack('>H', 2)  # the ISO value is 4 bytes
        with self.assertRaisesRegex(ValueError, 'ISO tag'):
            RAF(data)

    def test_header_text_that_is_not_utf8_is_kept(self):
        data = bytearray(build_single_raf())
        data[CAMERA_NAME_OFFSET:CAMERA_NAME_OFFSET + 2] = b'\xff\xfe'
        raf = RAF(data)
        self.assertEqual(bytes(raf), bytes(data))


class NoPreviewTests(unittest.TestCase):
    def test_file_without_a_preview(self):
        data = build_single_raf(with_preview=False)
        raf = RAF(data)
        self.assertIsNone(raf.preview_jpeg)
        self.assertEqual(bytes(raf), data)
        self.assertEqual(raf.exif_tags, {})


class PaddingTests(unittest.TestCase):
    def test_padding_is_one_to_four_bytes(self):
        for length, padding in ((1000, 4), (1001, 3), (1002, 2), (1003, 1)):
            with self.subTest(length=length):
                self.assertEqual(preview_padding(length), padding)
                self.assertEqual((length + padding) % 4, 0)


class DirectoryTests(unittest.TestCase):
    def test_round_trip(self):
        data = raf_directory(is_mraw=1, mraw=(148, 284), preview=(432, 1001), cfa_header=(1500, 40), cfa=(1540, 400))
        directory = RAFDirectory.from_bytes(data)
        self.assertEqual(directory.cfa_length, 400)
        self.assertEqual(bytes(directory), data)

    def test_fields_cannot_be_reassigned(self):
        directory = RAFDirectory.from_bytes(raf_directory())
        with self.assertRaises(dataclasses.FrozenInstanceError):
            directory.cfa_length = 1  # pyright: ignore[reportAttributeAccessIssue]

    def test_without_mraw(self):
        for preview_length, padding in ((1001, 3), (1000, 4), (1002, 2)):
            with self.subTest(preview_length=preview_length):
                original = RAFDirectory.from_bytes(raf_directory(
                    is_mraw=1, mraw=(148, 284), preview=(432, preview_length), cfa_header=(1500, 40), cfa=(1540, 400)))
                single = original.without_mraw()
                self.assertEqual((single.is_mraw, single.mraw_header_offset, single.mraw_header_length), (0, 0, 0))
                self.assertEqual((single.preview_offset, single.preview_length), (FIRST_SECTION_OFFSET, preview_length))
                self.assertEqual(single.cfa_header_offset, FIRST_SECTION_OFFSET + preview_length + padding)
                self.assertEqual(single.cfa_offset, single.cfa_header_offset + 40)
                self.assertEqual(single.cfa_length, 400)
                self.assertEqual(original.is_mraw, 1)  # the original is not changed

    def test_without_mraw_with_a_different_preview_length(self):
        original = RAFDirectory.from_bytes(raf_directory(cfa_header=(268, 40), cfa=(308, 200)))
        single = original.without_mraw(preview_length=1000)
        self.assertEqual(single.preview_length, 1000)
        self.assertEqual(single.cfa_header_offset, FIRST_SECTION_OFFSET + 1000 + 4)


if __name__ == '__main__':
    unittest.main()

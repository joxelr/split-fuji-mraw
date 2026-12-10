import dataclasses
import struct
import unittest

# support sets up the import path for split_fuji_mraw, so it is imported first
from support import (APERTURE_VALUE, ASCII, BRIGHTNESS_VALUE, BYTE_ORDERS, EXIF_IFD, EXPOSURE_BIAS,
                     EXPOSURE_TIME, F_NUMBER, ISO, LONG, MAKE, MODEL, ORIENTATION, RATIONAL,
                     RESOLUTION_UNIT, SHORT, SHUTTER_SPEED_VALUE, SOFTWARE, SRATIONAL, X_RESOLUTION,
                     Y_RESOLUTION, ascii_entry, build_tiff)
from split_fuji_mraw.exif import (EXIF, EXIF_TAGS, SUB_DIRECTORY_TAGS, TIFF, TIFF_TYPES, Tag,
                                  format_aperture_value, format_brightness_value, format_decimal,
                                  format_exif_version, format_exposure_time, format_shutter_speed_value)


class TypeCheckTests(unittest.TestCase):
    def test_tiff_rejects_non_bytes(self):
        with self.assertRaises(TypeError):
            TIFF(list(build_tiff('<', [ascii_entry(MAKE, 'FUJIFILM')])))

    def test_exif_rejects_non_bytes(self):
        tiff = build_tiff('<', [ascii_entry(MAKE, 'FUJIFILM')])
        with self.assertRaises(TypeError):
            EXIF(list(b'Exif\x00\x00' + tiff))

    def test_bytearray_is_accepted(self):
        tiff = build_tiff('<', [ascii_entry(MAKE, 'FUJIFILM')])
        exif = EXIF(bytearray(b'Exif\x00\x00' + tiff))
        self.assertEqual(exif.tags['Make'].value, 'FUJIFILM')


class HeaderTests(unittest.TestCase):
    def test_both_byte_orders(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                tiff = TIFF(build_tiff(order, [ascii_entry(MAKE, 'FUJIFILM')]))
                self.assertEqual(tiff.tags['Make'].value, 'FUJIFILM')

    def test_ifd0_offset_above_16_bits(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                data = build_tiff(order, [ascii_entry(MAKE, 'FUJIFILM')], ifd0_offset=0x10008)
                self.assertEqual(TIFF(data).tags['Make'].value, 'FUJIFILM')


class InvalidTiffTests(unittest.TestCase):
    def valid(self):
        return build_tiff('<', [ascii_entry(MAKE, 'FUJIFILM')])

    def test_too_short(self):
        with self.assertRaisesRegex(ValueError, 'at least 8 bytes'):
            TIFF(b'II*\x00')

    def test_unknown_byte_order(self):
        with self.assertRaisesRegex(ValueError, 'Invalid TIFF'):
            TIFF(b'XX' + self.valid()[2:])

    def test_first_directory_outside_the_data(self):
        data = self.valid()[:4] + struct.pack('<L', 10000) + self.valid()[8:]
        with self.assertRaisesRegex(ValueError, 'out of bounds'):
            TIFF(data)

    def test_first_directory_at_an_odd_offset(self):
        data = self.valid()[:4] + struct.pack('<L', 9) + self.valid()[8:]
        with self.assertRaisesRegex(ValueError, 'must be even'):
            TIFF(data)

    def test_exif_without_its_header(self):
        with self.assertRaisesRegex(ValueError, 'Invalid EXIF'):
            EXIF(b'Exxf\x00\x00' + self.valid())

    def test_exif_too_short(self):
        with self.assertRaisesRegex(ValueError, 'at least 14 bytes'):
            EXIF(b'Exif\x00\x00II*\x00')


class ValueTests(unittest.TestCase):
    def test_array_positions(self):
        # Make has no display function, so this exercises only the parsing.
        cases = [
            (SHORT, 'H', [1, 2, 3]),  # stored in the data area
            (LONG, 'L', [10, 20]),
            (1, 'B', [4, 5, 6]),      # stored inline
        ]
        for order in BYTE_ORDERS:
            for type_id, fmt, values in cases:
                with self.subTest(order=order, type=type_id):
                    payload = struct.pack(f'{order}{len(values)}{fmt}', *values)
                    data = build_tiff(order, [(MAKE, type_id, len(values), payload)])
                    self.assertEqual(TIFF(data).tags['Make'].value, values)

    def test_signed_and_float_types(self):
        cases = [
            (6, 'b', -5, 'SBYTE'),
            (8, 'h', -300, 'SSHORT'),
            (9, 'l', -70000, 'SLONG'),
            (11, 'f', 1.5, 'FLOAT'),
            (12, 'd', -2.25, 'DOUBLE'),
        ]
        for order in BYTE_ORDERS:
            for type_id, fmt, value, name in cases:
                with self.subTest(order=order, type=name):
                    payload = struct.pack(order + fmt, value)
                    data = build_tiff(order, [(MAKE, type_id, 1, payload)])
                    self.assertEqual(TIFF(data).tags['Make'].value, value)
                    self.assertEqual(TIFF_TYPES[type_id].name, name)

    def test_unsupported_types_are_skipped(self):
        for type_id in (14, 15, 99):
            with self.subTest(type=type_id):
                data = build_tiff('<', [
                    (MAKE, type_id, 1, b'\x00\x00\x00\x00'),
                    ascii_entry(MODEL, 'X100VI'),
                ])
                tags = TIFF(data).tags
                self.assertNotIn('Make', tags)
                self.assertEqual(tags['Model'].value, 'X100VI')


class TypeTableTests(unittest.TestCase):
    def test_sizes(self):
        sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8,
                 13: 4, 16: 8, 17: 8, 18: 8}
        for type_id, size in sizes.items():
            with self.subTest(type=TIFF_TYPES[type_id].name):
                self.assertEqual(TIFF_TYPES[type_id].size, size)

    def test_unsupported_types_are_not_in_the_table(self):
        for type_id in (14, 15, 129):
            with self.subTest(type=type_id):
                self.assertNotIn(type_id, TIFF_TYPES)

    def test_undefined_type_keeps_the_raw_bytes(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                data = build_tiff(order, [(MAKE, 7, 6, b'abcdef')])
                tag = TIFF(data).tags['Make']
                self.assertEqual(tag.value, [b'abcdef'])
                self.assertEqual(tag.format, order + 'B')

    def test_tag_definitions(self):
        names = [tag_def.name for tag_def in EXIF_TAGS.values()]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(EXIF_TAGS[0x9204].display_name, 'Exposure Compensation')
        self.assertEqual(EXIF_TAGS[MAKE].display_name, None)
        self.assertEqual(
            {tag: EXIF_TAGS[tag].name for tag in (ORIENTATION, X_RESOLUTION, Y_RESOLUTION, RESOLUTION_UNIT, SOFTWARE)},
            {
                ORIENTATION: 'Orientation',
                X_RESOLUTION: 'XResolution',
                Y_RESOLUTION: 'YResolution',
                RESOLUTION_UNIT: 'ResolutionUnit',
                SOFTWARE: 'Software',
            },
        )
        self.assertEqual(
            {tag: EXIF_TAGS[tag].name for tag in (SHUTTER_SPEED_VALUE, APERTURE_VALUE, BRIGHTNESS_VALUE)},
            {
                SHUTTER_SPEED_VALUE: 'ShutterSpeedValue',
                APERTURE_VALUE: 'ApertureValue',
                BRIGHTNESS_VALUE: 'BrightnessValue',
            },
        )
        self.assertNotIn(EXIF_IFD, EXIF_TAGS)  # a pointer to a directory is not a tag to show
        self.assertIn(EXIF_IFD, SUB_DIRECTORY_TAGS)

    def test_tables_cannot_be_changed(self):
        for table in (EXIF_TAGS, TIFF_TYPES):
            with self.subTest(table=table):
                with self.assertRaises(TypeError):
                    table[0] = None  # type: ignore


class SubDirectoryTests(unittest.TestCase):
    def test_self_referencing_sub_directory(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                data = build_tiff(order, [
                    (EXIF_IFD, LONG, 1, struct.pack(order + 'L', 8)),
                    ascii_entry(MODEL, 'X100VI'),
                ])
                self.assertEqual(TIFF(data).tags['Model'].value, 'X100VI')


def display_values(order, tag, type_id, fmt, values):
    """Return the display value of a tag holding the given values."""
    payload = b''.join(
        struct.pack(order + fmt, *(v if isinstance(v, tuple) else (v,))) for v in values
    )
    data = build_tiff(order, [(tag, type_id, len(values), payload)])
    (parsed,) = TIFF(data).tags.values()
    return parsed.display_value


def directory_chain(length):
    """A TIFF with length directories, each pointing to the next; the last one has a Model tag."""
    data = bytearray(b'II*\x00' + struct.pack('<L', 8))
    for index in range(length - 1):
        next_offset = 8 + 18 * (index + 1)  # each directory takes 2 + 12 + 4 bytes
        data += struct.pack('<HHHLL', 1, EXIF_IFD, LONG, 1, next_offset) + bytes(4)
    data += struct.pack('<HHHL', 1, MODEL, ASCII, 2) + b'X\x00\x00\x00' + bytes(4)
    return bytes(data)


class MalformedEntryTests(unittest.TestCase):
    def test_sub_directory_pointer_of_the_wrong_type_is_skipped(self):
        for type_id, count, payload in ((ASCII, 1, b'\x00'), (RATIONAL, 1, struct.pack('<LL', 8, 1)), (7, 1, b'\x08')):
            with self.subTest(type=type_id):
                data = build_tiff('<', [(EXIF_IFD, type_id, count, payload), ascii_entry(MODEL, 'X100VI')])
                self.assertEqual(TIFF(data).tags['Model'].value, 'X100VI')

    def test_long_chain_of_directories(self):
        tiff = TIFF(directory_chain(3000))
        self.assertEqual(tiff.tags['Model'].value, 'X')


    def test_sub_directory_with_several_values_is_skipped(self):
        data = build_tiff('<', [
            (EXIF_IFD, LONG, 2, struct.pack('<LL', 8, 8)),
            ascii_entry(MODEL, 'X100VI'),
        ])
        self.assertEqual(TIFF(data).tags['Model'].value, 'X100VI')

    def test_invalid_utf8_text_is_replaced(self):
        data = build_tiff('<', [(MAKE, ASCII, 4, b'A\xffB\x00')])
        self.assertEqual(TIFF(data).tags['Make'].value, 'A\ufffdB')

    def test_undefined_value_outside_the_data(self):
        data = bytearray(build_tiff('<', [(MAKE, 7, 6, b'abcdef')]))
        data[-6:] = b''  # cut the value off
        with self.assertRaises(ValueError):
            TIFF(bytes(data)).tags


class DisplayTests(unittest.TestCase):
    def check(self, tag, type_id, fmt, cases):
        for order in BYTE_ORDERS:
            for values, expected in cases:
                with self.subTest(order=order, values=values):
                    self.assertEqual(display_values(order, tag, type_id, fmt, values), expected)

    def test_exposure_time(self):
        self.check(EXPOSURE_TIME, RATIONAL, 'LL', [
            ([(10, 1500)], '1/150'),
            ([(5, 2)], '2.5'),
            ([(0, 1)], '0'),
            ([(1, 0)], 'n/a'),
            ([(1, 8000)], '1/8000'),
            ([(1, 4)], '1/4'),     # a quarter of a second is the slowest shown as a fraction
            ([(3, 10)], '0.3'),
            ([(1, 3)], '0.3'),
        ])

    def test_negative_exposure_time(self):
        # Not possible in a file, where the value is unsigned, but the function should not break
        self.assertEqual(format_exposure_time(-1, 2), '-0.5')

    def test_f_number(self):
        self.check(F_NUMBER, RATIONAL, 'LL', [
            ([(220, 100)], '2.2'),
            ([(95, 100)], '0.95'),
            ([(0, 0)], 'n/a'),
        ])

    def test_aperture_value(self):
        self.check(APERTURE_VALUE, RATIONAL, 'LL', [
            ([(225, 100)], '2.25 Av'),
            ([(0, 0)], 'n/a'),
        ])
        self.assertEqual(format_aperture_value(225, 100), '2.25 Av')
        self.assertEqual(format_aperture_value(1, 0), 'n/a')

    def test_shutter_speed_value(self):
        self.check(SHUTTER_SPEED_VALUE, SRATIONAL, 'll', [
            ([(500, 100)], '5.00 Tv'),
            ([(-100, 100)], '-1.00 Tv'),
            ([(1, 0)], 'n/a'),
        ])
        self.assertEqual(format_shutter_speed_value(500, 100), '5.00 Tv')
        self.assertEqual(format_shutter_speed_value(1, 0), 'n/a')

    def test_brightness_value(self):
        self.check(BRIGHTNESS_VALUE, SRATIONAL, 'll', [
            ([(125, 100)], '1.25 Bv'),
            ([(-125, 100)], '-1.25 Bv'),
            ([(1, 0)], 'n/a'),
        ])
        self.assertEqual(format_brightness_value(125, 100), '1.25 Bv')
        self.assertEqual(format_brightness_value(1, 0), 'n/a')

    def test_decimal(self):
        self.assertEqual(format_decimal(125, 100), '1.25')
        self.assertEqual(format_decimal(1, 0), 'n/a')

    def test_exposure_compensation(self):
        self.check(EXPOSURE_BIAS, SRATIONAL, 'll', [
            ([(0, 100)], '+0'),
            ([(-300, 100)], '-3'),
            ([(1000, 100)], '+10'),
            ([(1, 2)], '+0.5'),
            ([(1, 3)], '+0.33'),
            ([(-2, 3)], '-0.67'),
            ([(-1, 1000)], '+0'),
            ([(1, 0)], 'n/a'),
        ])

    def test_multiple_values(self):
        self.check(ISO, SHORT, 'H', [
            ([125], 125),
            ([125, 200], '125, 200'),
        ])
        self.check(EXPOSURE_TIME, RATIONAL, 'LL', [
            ([(10, 1500), (1, 0)], '1/150, n/a'),
        ])


class ExifVersionTests(unittest.TestCase):
    EXIF_VERSION = 0x9000
    UNDEFINED = 7

    def version(self, order, payload):
        data = build_tiff(order, [(self.EXIF_VERSION, self.UNDEFINED, len(payload), payload)])
        return TIFF(data).tags['ExifVersion']

    def test_version_is_shown_as_text(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                tag = self.version(order, b'0232')
                assert tag is not None
                self.assertEqual(tag.display_name, 'Exif Version')
                self.assertEqual(tag.value, [b'0232'])
                self.assertEqual(tag.display_value, '2.32')
                self.assertEqual(format_exif_version(b'0232'), '2.32')

    def test_bytes_that_are_not_text(self):
        tag = self.version('<', b'\xff\x00\x01\x02')
        assert tag is not None
        self.assertEqual(tag.display_value, '\ufffd\x00\x01\x02')
        self.assertEqual(format_exif_version(b'\xff\x00\x01\x02'), '\ufffd\x00\x01\x02')

    def test_wrong_version_length_is_preserved(self):
        self.assertEqual(format_exif_version(b'023'), '023')
        self.assertEqual(format_exif_version(b'02320'), '02320')


class PackTests(unittest.TestCase):
    def tag(self, order, name, type_id, count, payload):
        tag_number = {'PhotographicSensitivity': ISO, 'FNumber': F_NUMBER, 'ExposureBiasValue': EXPOSURE_BIAS}[name]
        tag = TIFF(build_tiff(order, [(tag_number, type_id, count, payload)])).tags[name]
        assert tag is not None
        return tag

    def test_values_are_packed_like_the_tag(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                f_number = self.tag(order, 'FNumber', RATIONAL, 1, struct.pack(order + 'LL', 220, 100))
                self.assertEqual(f_number.pack(95, 100), struct.pack(order + 'LL', 95, 100))
                iso = self.tag(order, 'PhotographicSensitivity', SHORT, 1, struct.pack(order + 'H', 125))
                self.assertEqual(iso.pack(800), struct.pack(order + 'H', 800))
                bias = self.tag(order, 'ExposureBiasValue', SRATIONAL, 1, struct.pack(order + 'll', 0, 100))
                self.assertEqual(bias.pack(-300, 100), struct.pack(order + 'll', -300, 100))

    def test_wrong_number_of_values(self):
        f_number = self.tag('<', 'FNumber', RATIONAL, 1, struct.pack('<LL', 220, 100))
        for values in ((), (220,), (220, 100, 1)):
            with self.subTest(values=values):
                with self.assertRaisesRegex(ValueError, 'F Number'):
                    f_number.pack(*values)

    def test_value_out_of_range(self):
        iso = self.tag('<', 'PhotographicSensitivity', SHORT, 1, struct.pack('<H', 125))
        with self.assertRaisesRegex(ValueError, 'ISO'):
            iso.pack(70000)
        f_number = self.tag('<', 'FNumber', RATIONAL, 1, struct.pack('<LL', 220, 100))
        with self.assertRaisesRegex(ValueError, 'F Number'):
            f_number.pack(-1, 100)


class AsciiTests(unittest.TestCase):
    def check(self, payload, expected):
        for order in BYTE_ORDERS:
            with self.subTest(order=order, payload=payload):
                data = build_tiff(order, [(MAKE, ASCII, len(payload), payload)])
                self.assertEqual(TIFF(data).tags['Make'].value, expected)

    def test_stops_at_first_null(self):
        self.check(b'AB\x00CD\x00', 'AB')

    def test_missing_null_terminator(self):
        self.check(b'FUJIFILM', 'FUJIFILM')

    def test_multi_byte_characters(self):
        self.check('Caf\u00e9\x00'.encode('utf-8'), 'Caf\u00e9')


class DirectoryTests(unittest.TestCase):
    def test_empty_directory(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                self.assertEqual(TIFF(build_tiff(order, [])).tags, {})

    def test_tags_are_cached(self):
        tiff = TIFF(build_tiff('<', [ascii_entry(MAKE, 'FUJIFILM')]))
        self.assertIs(tiff.tags, tiff.tags)


class TagTests(unittest.TestCase):
    def setUp(self):
        self.tiff = TIFF(build_tiff('<', [ascii_entry(MAKE, 'FUJIFILM')]))

    def test_additional_ifd0_tags(self):
        for order in BYTE_ORDERS:
            with self.subTest(order=order):
                data = build_tiff(order, [
                    (ORIENTATION, SHORT, 1, struct.pack(order + 'H', 6)),
                    (X_RESOLUTION, RATIONAL, 1, struct.pack(order + 'LL', 300, 1)),
                    (Y_RESOLUTION, RATIONAL, 1, struct.pack(order + 'LL', 150, 1)),
                    (RESOLUTION_UNIT, SHORT, 1, struct.pack(order + 'H', 2)),
                    ascii_entry(SOFTWARE, 'Camera software'),
                ])
                tags = TIFF(data).tags
                self.assertEqual(tags['Orientation'].value, 6)
                self.assertEqual(tags['XResolution'].value, (300, 1))
                self.assertEqual(tags['XResolution'].display_value, '300.00')
                self.assertEqual(tags['YResolution'].value, (150, 1))
                self.assertEqual(tags['YResolution'].display_value, '150.00')
                self.assertEqual(tags['ResolutionUnit'].value, 2)
                self.assertEqual(tags['Software'].value, 'Camera software')

    def test_fields(self):
        tag = self.tiff.tags['Make']
        self.assertIsInstance(tag, Tag)
        self.assertEqual(
            (tag.display_name, tag.tag_number, tag.type, tag.tiff_count, tag.format),
            ('Make', MAKE, ASCII, 9, '<s'))
        self.assertEqual(self.tiff.read('9s', tag.value_offset), b'FUJIFILM\x00')

    def test_value_by_type(self):
        cases = [
            ('text', ASCII, 9, b'FUJIFILM\x00', 'FUJIFILM'),  # the null is left out
            ('one number', SHORT, 1, struct.pack('<H', 5), 5),
            ('several numbers', SHORT, 3, struct.pack('<3H', 1, 2, 3), [1, 2, 3]),
            ('raw bytes', 7, 6, b'abcdef', [b'abcdef']),
        ]
        for name, type_id, count, payload, value in cases:
            with self.subTest(name):
                tag = TIFF(build_tiff('<', [(MAKE, type_id, count, payload)])).tags['Make']
                self.assertEqual(tag.value, value)

    def test_fields_cannot_be_reassigned(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            self.tiff.tags['Make'].value = 'other'

    def test_missing_tag(self):
        self.assertNotIn('Model', self.tiff.tags)


if __name__ == '__main__':
    unittest.main()

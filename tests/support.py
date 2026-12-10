"""Shared helpers for the tests: the import path, and builders for TIFF, JPEG and RAF files in memory."""
import pathlib
import struct
import sys

SRC = pathlib.Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(SRC))  # so that the tests can import split_fuji_mraw without installing it
WEB = pathlib.Path(__file__).resolve().parents[1] / 'web'
sys.path.insert(0, str(WEB))  # and web_split, the Python half of the web page

# --- TIFF ---

BYTE_ORDERS = ('<', '>')

MAKE = 0x010f
MODEL = 0x0110
ORIENTATION = 0x0112
X_RESOLUTION = 0x011a
Y_RESOLUTION = 0x011b
RESOLUTION_UNIT = 0x0128
SOFTWARE = 0x0131
EXIF_IFD = 0x8769

ASCII = 2
SHORT = 3
LONG = 4
RATIONAL = 5
SRATIONAL = 10

EXPOSURE_TIME = 0x829A
F_NUMBER = 0x829D
ISO = 0x8827
SHUTTER_SPEED_VALUE = 0x9201
APERTURE_VALUE = 0x9202
BRIGHTNESS_VALUE = 0x9203
EXPOSURE_BIAS = 0x9204


def build_tiff(order, entries, ifd0_offset=8):
    """Build a TIFF byte string with a single IFD.

    entries is a list of (tag, type, count, payload) tuples, where payload is
    the value already packed in the given byte order.
    """
    magic = b'II' if order == '<' else b'MM'
    header = magic + struct.pack(order + 'HL', 42, ifd0_offset)
    data_offset = ifd0_offset + 2 + 12 * len(entries) + 4

    directory = struct.pack(order + 'H', len(entries))
    data = b''
    for tag, type_id, count, payload in entries:
        directory += struct.pack(order + 'HHL', tag, type_id, count)
        if len(payload) <= 4:
            directory += payload.ljust(4, b'\x00')
        else:
            directory += struct.pack(order + 'L', data_offset + len(data))
            data += payload + b'\x00' * (len(payload) % 2)
    directory += struct.pack(order + 'L', 0)  # no next IFD

    padding = b'\x00' * (ifd0_offset - len(header))
    return header + padding + directory + data


def ascii_entry(tag, text):
    payload = text.encode('utf-8') + b'\x00'
    return (tag, ASCII, len(payload), payload)


# --- RAF ---

# The layout, written out here instead of imported, so that the tests check the code against it
HEADER_SIZE = 60
FIRST_SECTION_OFFSET = 148  # the header and the directory (88 bytes)
MRAW_HEADER_SIZE = 44
MRAW_TAG_AREA_SIZE = 64  # the tags in each entry, after its four numbers
MRAW_ENTRY_SIZE = 16 + MRAW_TAG_AREA_SIZE
IS_MRAW_OFFSET = 64  # of the is_mraw field of the directory
CAMERA_NAME_OFFSET = 28  # of the camera name in the header

# (exposure bias, exposure time, f number, ISO) for each image
EXPOSURES = [
    ((0, 100), (10, 1500), (220, 100), 125),
    ((-300, 100), (10, 12500), (220, 100), 125),
    ((300, 100), (10, 180), (220, 100), 125),
]
# (shutter speed, aperture, brightness) of the preview, which is the first image
PREVIEW_APEX = ((720, 100), (230, 100), (570, 100))
CFA_LENGTHS = [400, 200, 300]
CFA_HEADER_LENGTH = 40
SEGMENT_CFA_HEADER_OFFSET = 268  # as in X100VI files: 120 zero bytes after the directory
GAP_AFTER_PREVIEW = 157


def jpeg_segment(marker, payload):
    return b'\xff' + bytes([marker]) + struct.pack('>H', len(payload) + 2) + payload


def preview_jpeg(exposure, app0=False, f_number=True, camera=None, apex=True):
    """A JPEG with EXIF. With app0, other segments come first; one holds bytes that look like an APP1 marker."""
    bias, time, f_number_value, iso = exposure
    entries = []
    if camera:  # (make, model)
        entries += [ascii_entry(0x010F, camera[0]), ascii_entry(0x0110, camera[1])]
    entries += [(0x829A, RATIONAL, 1, struct.pack('<LL', *time))]
    if f_number:
        entries.append((0x829D, RATIONAL, 1, struct.pack('<LL', *f_number_value)))
    entries.append((0x8827, SHORT, 1, struct.pack('<H', iso)))
    if apex:  # the camera's own values for the first image: 1/150 s is 7.2 Tv, f/2.2 is 2.3 Av
        entries += [
            (0x9201, SRATIONAL, 1, struct.pack('<ll', *PREVIEW_APEX[0])),
            (0x9202, RATIONAL, 1, struct.pack('<LL', *PREVIEW_APEX[1])),
            (0x9203, SRATIONAL, 1, struct.pack('<ll', *PREVIEW_APEX[2])),
        ]
    entries.append((0x9204, SRATIONAL, 1, struct.pack('<ll', *bias)))
    before = b''
    if app0:
        before = (jpeg_segment(0xE0, b'JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00')
                  + jpeg_segment(0xFE, b'\xff\xe1\x00\x02 a comment')
                  + jpeg_segment(0xE1, b'http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>'))
    exif = jpeg_segment(0xE1, b'Exif\x00\x00' + build_tiff('<', entries))
    return b'\xff\xd8' + before + exif + b'\xff\xd9'


def raf_header():
    return struct.pack('>16s4s8s32s', b'FUJIFILMCCD-RAW ', b'0201', b'FF179503', b'X100VI')


def raf_directory(is_mraw=0, mraw=(0, 0), preview=(0, 0), cfa_header=(0, 0), cfa=(0, 0)):
    return struct.pack('>4s21L', b'0101', is_mraw, 0, *mraw, 0, *preview, *cfa_header, *cfa,
                       2, cfa[1], *([0] * 8))  # compression, second copy of the CFA length


def cfa_header(index):
    return bytes([0x10 + index]) * CFA_HEADER_LENGTH


def cfa_data(index):
    return bytes([0x20 + index]) * CFA_LENGTHS[index]


def segment(index):
    """An additional raw image as embedded in a multiple-RAW file."""
    cfa_offset = SEGMENT_CFA_HEADER_OFFSET + CFA_HEADER_LENGTH
    start = raf_header() + raf_directory(
        cfa_header=(SEGMENT_CFA_HEADER_OFFSET, CFA_HEADER_LENGTH),
        cfa=(cfa_offset, CFA_LENGTHS[index]))
    return start.ljust(SEGMENT_CFA_HEADER_OFFSET, b'\x00') + cfa_header(index) + cfa_data(index)


UNKNOWN_MRAW_TAG = struct.pack('>BBH', 0, 99, 6) + b'\x01\x02\x03\x04\x05\x06'


def mraw_segment_entry(offset, length, exposure, unknown_tag=False, tag_area=MRAW_TAG_AREA_SIZE):
    bias, time, f_number, iso = exposure
    tags = UNKNOWN_MRAW_TAG if unknown_tag else b''
    tags += b''.join(
        struct.pack('>BBH', 0, number, struct.calcsize(fmt)) + struct.pack(fmt, *value)
        for number, fmt, value in [
            (3, '>hh', bias), (5, '>ll', time), (6, '>ll', f_number), (7, '>L', (iso,)),
        ])
    return (struct.pack('>LLLL', 0, offset, 0, length) + tags).ljust(16 + tag_area, b'\x00')


def build_mraw(unknown_mraw_tag=False, tag_area=MRAW_TAG_AREA_SIZE, **preview_options):
    jpeg = preview_jpeg(EXPOSURES[0], **preview_options)
    mraw_offset = FIRST_SECTION_OFFSET
    mraw_length = MRAW_HEADER_SIZE + (16 + tag_area) * len(EXPOSURES)
    preview_offset = mraw_offset + mraw_length
    cfa_header_offset = preview_offset + len(jpeg) + GAP_AFTER_PREVIEW
    cfa_offset = cfa_header_offset + CFA_HEADER_LENGTH
    first_length = cfa_offset + CFA_LENGTHS[0]

    segments = [segment(1), segment(2)]
    entries = mraw_segment_entry(0, first_length, EXPOSURES[0], unknown_mraw_tag, tag_area)
    offset = first_length
    for data, exposure in zip(segments, EXPOSURES[1:]):
        entries += mraw_segment_entry(offset, len(data), exposure, unknown_mraw_tag, tag_area)
        offset += len(data)

    mraw_header = struct.pack('>16s4sLL4sHHHHHH', b'FUJIFILMM-RAW   ', b'0100', len(segments),
                              len(EXPOSURES), b'0100', 0, 0, 0, 0, tag_area, 5 if unknown_mraw_tag else 4) + entries
    directory = raf_directory(
        is_mraw=1, mraw=(mraw_offset, mraw_length), preview=(preview_offset, len(jpeg)),
        cfa_header=(cfa_header_offset, CFA_HEADER_LENGTH), cfa=(cfa_offset, CFA_LENGTHS[0]))
    first = (raf_header() + directory + mraw_header + jpeg + bytes(GAP_AFTER_PREVIEW)
             + cfa_header(0) + cfa_data(0))
    return first + b''.join(segments)


def build_single_raf(with_preview=True):
    """A RAF with one image and no multiple-RAW header."""
    jpeg = preview_jpeg(EXPOSURES[0]) if with_preview else b''
    cfa_header_offset = FIRST_SECTION_OFFSET + len(jpeg)
    cfa_offset = cfa_header_offset + CFA_HEADER_LENGTH
    directory = raf_directory(
        preview=(FIRST_SECTION_OFFSET, len(jpeg)) if with_preview else (0, 0),
        cfa_header=(cfa_header_offset, CFA_HEADER_LENGTH), cfa=(cfa_offset, CFA_LENGTHS[0]))
    return raf_header() + directory + jpeg + cfa_header(0) + cfa_data(0)

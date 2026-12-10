"""A small reader for the EXIF data in a JPEG.

EXIF is a TIFF structure. This reads only the tags in EXIF_TAGS, which are the ones the tool shows
or changes, and skips the others and the tag types it does not support.
"""

import enum
import functools
import struct
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, NamedTuple, cast


class Kind(enum.Enum):
    NUMBER = 'number'  # a sequence of numbers, each read with fmt
    TEXT = 'text'  # a UTF-8 string, stored with a terminating null
    RAW = 'raw'  # bytes that are kept as they are


class TiffType(NamedTuple):
    name: str
    fmt: str  # struct format of one value, without the byte order
    kind: Kind = Kind.NUMBER

    @property
    def size(self) -> int:
        """The size in bytes of one value."""
        return struct.calcsize('=' + self.fmt)


# The types that can be read. Tags of other types are skipped.
TIFF_TYPES: Mapping[int, TiffType] = MappingProxyType(
    {
        1: TiffType('BYTE', 'B'),
        2: TiffType('ASCII', 's', Kind.TEXT),
        3: TiffType('SHORT', 'H'),
        4: TiffType('LONG', 'L'),
        5: TiffType('RATIONAL', 'LL'),
        6: TiffType('SBYTE', 'b'),
        7: TiffType('UNDEFINED', 'B', Kind.RAW),
        8: TiffType('SSHORT', 'h'),
        9: TiffType('SLONG', 'l'),
        10: TiffType('SRATIONAL', 'll'),
        11: TiffType('FLOAT', 'f'),
        12: TiffType('DOUBLE', 'd'),
        13: TiffType('IFD', 'L'),
        16: TiffType('LONG8', 'Q'),
        17: TiffType('SLONG8', 'q'),
        18: TiffType('IFD8', 'Q'),
    }
)


def rational(show: Callable[[int, int], str]) -> Callable[[int, int], str]:
    """Wrap a formatter of a rational, so that a zero denominator, which gives no value, shows as 'n/a'."""

    @functools.wraps(show)
    def checked(n: int, d: int) -> str:
        return 'n/a' if d == 0 else show(n, d)

    return checked


def decimal(suffix: str = '') -> Callable[[int, int], str]:
    """A formatter that shows a rational with two decimals and then suffix."""

    @rational
    def show(n: int, d: int) -> str:
        return f'{n / d:.2f}{suffix}'

    return show


format_decimal = decimal()
format_aperture_value = decimal(' Av')
format_shutter_speed_value = decimal(' Tv')
format_brightness_value = decimal(' Bv')


@rational
def format_exposure_time(n: int, d: int) -> str:
    """Show a quarter of a second or less as a fraction, such as 1/150, and longer times in seconds, such as 2.5."""
    if n == 0:
        return '0'
    seconds = n / d
    if 0 < seconds <= 0.25:
        return f'1/{round(1 / seconds)}'
    return f'{seconds:.1f}'


@rational
def format_f_number(n: int, d: int) -> str:
    return f'{n / d:.2f}' if n / d <= 1 else f'{n / d:.1f}'


@rational
def format_exposure_bias(n: int, d: int) -> str:
    bias = round(n / d, 2) + 0.0  # adding 0.0 turns -0.0 into 0.0
    return f'{bias:+.2f}'.rstrip('0').rstrip('.')


def apply_formatter(display_function: Callable[..., object], value: object) -> object:
    """Apply display_function to a value, or to each value of a multi-value tag."""
    values = cast(list[object], value) if isinstance(value, list) else [value]
    # Rationals are (numerator, denominator) tuples
    shown = [display_function(*v) if isinstance(v, tuple) else display_function(v) for v in values]
    return shown[0] if len(shown) == 1 else ', '.join(str(v) for v in shown)


def format_integer(value: int) -> int:
    """Leave a number as it is. Having a display function is what joins a tag with several values into one text."""
    return value


def format_exif_version(value: bytes) -> str:
    """Show the version, stored as four ASCII digits such as 0232, as text."""
    text = value.decode('ascii', errors='replace')
    if len(text) != 4 or not text.isdigit():
        return text
    return f'{int(text[:2])}.{int(text[2:])}'


class TagDef(NamedTuple):
    name: str
    display_name: str | None = None  # defaults to name
    display_function: Callable[..., object] | None = None


# The tags to read, by tag number. To read another tag, add it here.
EXIF_TAGS: Mapping[int, TagDef] = MappingProxyType(
    {
        0x010F: TagDef('Make'),
        0x0110: TagDef('Model'),
        0x0112: TagDef('Orientation'),
        0x011A: TagDef('XResolution', display_function=format_decimal),
        0x011B: TagDef('YResolution', display_function=format_decimal),
        0x0128: TagDef('ResolutionUnit'),
        0x0131: TagDef('Software'),
        0x829A: TagDef('ExposureTime', 'Exposure Time', format_exposure_time),
        0x829D: TagDef('FNumber', 'F Number', format_f_number),
        0x8827: TagDef('PhotographicSensitivity', 'ISO', format_integer),
        0x9000: TagDef('ExifVersion', 'Exif Version', format_exif_version),
        0x9201: TagDef('ShutterSpeedValue', 'Shutter Speed Value', format_shutter_speed_value),
        0x9202: TagDef('ApertureValue', 'Aperture Value', format_aperture_value),
        0x9203: TagDef('BrightnessValue', 'Brightness Value', format_brightness_value),
        0x9204: TagDef('ExposureBiasValue', 'Exposure Compensation', format_exposure_bias),
    }
)

# Tags whose value is the offset of another directory, which is read as well.
SUB_DIRECTORY_TAGS = frozenset(
    [
        0x8769,  # Exif IFD
    ]
)


@dataclass(frozen=True)
class Tag:
    """A parsed TIFF tag."""

    display_name: str
    tag_number: int
    type: int  # key into TIFF_TYPES
    tiff_count: int
    value_offset: int  # position of the value, relative to the TIFF header. This is where the value is written
    format: str  # struct format of one value, including the byte order
    value: Any  # a number, a tuple for a rational, a list of them, or a string
    display_value: object

    def pack(self, *values: int) -> bytes:
        """The bytes of a new value for this tag, in its type and byte order, to be written over the old one.

        A tag with several values is packed as one, which replaces the first. Raises ValueError if there
        are not as many numbers as the type has, or if one does not fit.
        """
        layout = struct.Struct(self.format)
        expected = len(layout.unpack(bytes(layout.size)))
        if len(values) != expected:
            raise ValueError(f'The {self.display_name} tag takes {expected} numbers, not {len(values)}.')
        try:
            return layout.pack(*values)
        except struct.error as error:
            raise ValueError(f'The value of the {self.display_name} tag does not fit: {error}') from error


class TIFF:
    """A TIFF structure: a header, then directories of tags. Offsets in the file are from the header."""

    def __init__(self, data: bytes | bytearray):
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError('TIFF bytes must be of type bytes or bytearray')
        if len(data) < 8:
            raise ValueError('TIFF bytes must be at least 8 bytes long')
        if data.startswith(b'MM\x00*'):
            self.byte_order = '>'
        elif data.startswith(b'II*\x00'):
            self.byte_order = '<'
        else:
            raise ValueError('Invalid TIFF file format')

        self.bytes = data
        self.ifd0_offset = self.read('L', 4)
        self._check_dir_offset(self.ifd0_offset)

    def read(self, fmt: str, offset: int) -> Any:
        """Read data from the TIFF bytes at the given offset: one value, or a tuple if fmt has several."""
        if offset < 0 or offset + struct.calcsize(self.byte_order + fmt) > len(self.bytes):
            raise ValueError('Offset is out of bounds')

        unpacked_data = struct.unpack_from(self.byte_order + fmt, self.bytes, offset)
        if len(unpacked_data) == 1:
            return unpacked_data[0]
        return unpacked_data

    @functools.cached_property
    def tags(self) -> dict[str, Tag]:
        """The tags of the first directory, and of the directories that its tags point to."""
        tags: dict[str, Tag] = {}
        pending = [self.ifd0_offset]
        visited: set[int] = set()  # so that a directory that points back to one already read does not loop
        while pending:
            dir_offset = pending.pop()
            if dir_offset in visited:
                continue
            visited.add(dir_offset)
            dir_tags, sub_dirs = self._read_dir(dir_offset)
            tags.update(dir_tags)
            pending.extend(sub_dirs)
        return tags

    def _check_dir_offset(self, dir_offset: int) -> None:
        if dir_offset < 8 or dir_offset + 2 > len(self.bytes):
            raise ValueError(f'Directory offset {dir_offset} is out of bounds')
        if dir_offset % 2 != 0:
            raise ValueError(f'Directory offset {dir_offset} must be even')

    def _read_dir(self, dir_offset: int) -> tuple[dict[str, Tag], list[int]]:
        """Read the tags of the directory at dir_offset, and the offsets of the directories its tags point to.

        A directory is a 2-byte entry count and then 12-byte entries: tag (2 bytes), type (2),
        count (4) and the value (4). A value that does not fit in 4 bytes is stored elsewhere,
        and the entry has its offset instead.
        """
        self._check_dir_offset(dir_offset)
        entries = self.read('H', dir_offset)
        tags: dict[str, Tag] = {}
        sub_dirs: list[int] = []
        for entry_offset in range(dir_offset + 2, dir_offset + 2 + 12 * entries, 12):
            tag, type_id, count = self.read('HHL', entry_offset)
            tag_def = EXIF_TAGS.get(tag)
            tiff_type = TIFF_TYPES.get(type_id)
            if (tag_def is None and tag not in SUB_DIRECTORY_TAGS) or tiff_type is None:
                continue  # skip tags that are not in EXIF_TAGS, and types that are not supported

            if count * tiff_type.size > 4:  # the entry holds an offset, not the value
                value_offset = self.read('L', entry_offset + 8)
            else:
                value_offset = entry_offset + 8
            value = self._read_value(tiff_type, count, value_offset)

            if tag_def is None:
                # the value is the offset of another directory; anything but one whole number is not one
                if count == 1 and isinstance(value, int):
                    sub_dirs.append(value)
                continue
            tags[tag_def.name] = Tag(
                display_name=tag_def.display_name or tag_def.name,
                tag_number=tag,
                type=type_id,
                tiff_count=count,
                value_offset=value_offset,
                format=self.byte_order + tiff_type.fmt,
                value=value,
                display_value=apply_formatter(tag_def.display_function, value) if tag_def.display_function else value,
            )
        return tags, sub_dirs

    def _read_value(self, tiff_type: TiffType, count: int, offset: int) -> Any:
        """The value of a tag: count values of tiff_type at offset."""
        size = tiff_type.size
        if tiff_type.kind is Kind.TEXT:
            # invalid UTF-8 is replaced, so that one bad tag does not stop the others from being read
            text = self.read(f'{count}s', offset).decode('utf-8', errors='replace')
            return text.split('\x00', 1)[0]
        if tiff_type.kind is Kind.RAW:
            if offset + size * count > len(self.bytes):
                raise ValueError('Offset is out of bounds')
            raw = self.bytes[offset : offset + size * count]
            return [raw]
        values = [self.read(tiff_type.fmt, offset + i * size) for i in range(count)]
        return values[0] if count == 1 else values


class EXIF:
    """The payload of a JPEG's EXIF segment: the bytes 'Exif' and two nulls, then a TIFF structure."""

    def __init__(self, data: bytes | bytearray):
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError('EXIF bytes must be of type bytes or bytearray')
        if len(data) < 14:
            raise ValueError('EXIF bytes must be at least 14 bytes long')
        if not data.startswith(b'Exif\x00\x00'):
            raise ValueError('Invalid EXIF file format')
        self.tiff = TIFF(data[6:])

    @property
    def tags(self) -> dict[str, Tag]:
        return self.tiff.tags

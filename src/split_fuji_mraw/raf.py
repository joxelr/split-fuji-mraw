"""A Fujifilm RAF file, and splitting a Multiple-RAW file into RAF files with one image each.

The layout is described in docs/raf-format.md. In short, a RAF has a header, a directory with the
offsets and lengths of its sections, a preview JPEG and the sensor data. A Multiple-RAW file adds a
header with one entry per image, and stores each additional image as a complete RAF after the first.
"""

import dataclasses
import functools
import math
import struct
from collections.abc import Buffer, Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import NamedTuple, Self
from .exif import Tag
from .jpeg import JPEG

RAF_FILE_ID = 'FUJIFILMCCD-RAW '

HEADER_SIZE = 60
HEADER_FORMAT = '>16s4s8s32s'
DIRECTORY_SIZE = 88
FIRST_SECTION_OFFSET = HEADER_SIZE + DIRECTORY_SIZE  # where the data starts in a file with one image
DIRECTORY_FORMAT = '>4s21L'  # a 4-byte version, then 21 four-byte numbers
MRAW_HEADER_FORMAT = '>16s4sLL4sHHHHHH'
MRAW_HEADER_SIZE = struct.calcsize(MRAW_HEADER_FORMAT)
MRAW_ENTRY_NUMBERS_SIZE = 16  # the four 4-byte numbers at the start of each entry; the tags follow
MRAW_ID = 'FUJIFILMM-RAW   '


def decode_field(data: bytes | bytearray) -> str:
    """Fixed-size text fields as a string. Latin-1 maps every byte to a character, so writing it back is exact."""
    return data.decode('latin-1')


def encode_field(value: str) -> bytes:
    return value.encode('latin-1')


@dataclass(frozen=True)
class RAFHeader:
    """The header at the start of every RAF file: file ID, version, camera number and camera model."""

    # The fields are in file order
    file_id: str
    format_version: str
    camera_number: str
    camera_model: str

    @classmethod
    def from_bytes(cls, data: bytes | bytearray) -> Self:
        if len(data) != HEADER_SIZE:
            raise ValueError(f'RAF Header must be exactly {HEADER_SIZE} bytes long')
        file_id, *fields = struct.unpack(HEADER_FORMAT, data)
        if decode_field(file_id) != RAF_FILE_ID:
            raise ValueError('This is not a supported Fujifilm RAW file.')
        return cls(RAF_FILE_ID, *(decode_field(field) for field in fields))

    def __bytes__(self) -> bytes:
        return struct.pack(HEADER_FORMAT, *(encode_field(field) for field in dataclasses.astuple(self)))


def preview_padding(preview_length: int) -> int:
    """The padding after a preview JPEG in a file with one image: 1 to 4 bytes, so 4 if already aligned.

    This rule is not from a specification. It is how the split files are written, and the RAW readers
    tried so far accept it.
    """
    return 4 - preview_length % 4


@dataclass(frozen=True)
class RAFDirectory:
    """The directory after the header, with the offset and length of each section.

    An offset of 0 means the section is not there. The fields called undef are of unknown purpose and
    are kept as they are, except undef3, which repeats cfa_length in the files seen so far, so a
    changed cfa_length must be copied into it too.
    """

    # The fields are in file order
    rafdir_version: str
    is_mraw: int
    undef1: int
    mraw_header_offset: int
    mraw_header_length: int
    undef2: int
    preview_offset: int
    preview_length: int
    cfa_header_offset: int
    cfa_header_length: int
    cfa_offset: int
    cfa_length: int
    raf_compression: int
    undef3: int
    undef4: int
    undef5: int
    undef6: int
    undef7: int
    undef8: int
    undef9: int
    undef10: int
    undef11: int

    @classmethod
    def from_bytes(cls, data: bytes | bytearray) -> Self:
        if len(data) != DIRECTORY_SIZE:
            raise ValueError(f'RAF Directory must be exactly {DIRECTORY_SIZE} bytes long')
        version, *fields = struct.unpack(DIRECTORY_FORMAT, data)
        return cls(decode_field(version), *fields)

    def __bytes__(self) -> bytes:
        version, *fields = dataclasses.astuple(self)
        return struct.pack(DIRECTORY_FORMAT, encode_field(version), *fields)

    def without_mraw(self, preview_length: int | None = None) -> Self:
        """The directory of a file with one image, where the preview JPEG follows the directory.

        The preview length defaults to this directory's, and is the only thing that moves the sections.
        """
        if preview_length is None:
            preview_length = self.preview_length
        cfa_header_offset = FIRST_SECTION_OFFSET + preview_length + preview_padding(preview_length)
        return dataclasses.replace(
            self,
            is_mraw=0,
            mraw_header_offset=0,
            mraw_header_length=0,
            preview_offset=FIRST_SECTION_OFFSET,
            preview_length=preview_length,
            cfa_header_offset=cfa_header_offset,
            cfa_offset=cfa_header_offset + self.cfa_header_length,
        )


# The tags in the entry of each image in a Multiple-RAW header
class MRAWTag(NamedTuple):
    name: str
    fmt: str  # struct format of the value, including the byte order
    exif_tag: str | None = None  # the name of the EXIF tag in EXIF_TAGS that holds the same value


# By tag number. Tags that are not here are skipped. 'ExposureComp2' repeats 'ExposureCompensation' in
# the sample file, and the purpose of 'Tag8' is unknown.
MRAW_TAGS: Mapping[int, MRAWTag] = MappingProxyType(
    {
        1: MRAWTag('ImageNumber', '>L'),
        3: MRAWTag('ExposureCompensation', '>hh', 'ExposureBiasValue'),
        4: MRAWTag('ExposureComp2', '>hh'),
        5: MRAWTag('ExposureTime', '>ll', 'ExposureTime'),
        6: MRAWTag('FNumber', '>ll', 'FNumber'),
        7: MRAWTag('ISO', '>L', 'PhotographicSensitivity'),
        8: MRAWTag('Tag8', '>L'),
    }
)


def shutter_speed_value(numerator: int, denominator: int) -> tuple[int, int]:
    """Tv, the number of stops below 1 second."""
    return round(math.log2(denominator / numerator) * 100), 100


def aperture_value(numerator: int, denominator: int) -> tuple[int, int]:
    """Av, twice the number of stops above f/1."""
    return round(2 * math.log2(numerator / denominator) * 100), 100


# The APEX values that follow from a setting of the entry: the EXIF tag to write, the EXIF tag it follows,
# and how to work it out. The scale is 100, as the camera writes them. BrightnessValue is not here: it is
# the brightness of the scene, which is the same in every image, and the settings do not give it.
APEX_TAGS: Mapping[str, tuple[str, Callable[[int, int], tuple[int, int]]]] = MappingProxyType(
    {
        'ShutterSpeedValue': ('ExposureTime', shutter_speed_value),
        'ApertureValue': ('FNumber', aperture_value),
    }
)


@dataclass(frozen=True)
class MRAWEntry:
    """The entry for one image in a Multiple-RAW header: where the image is, and its exposure settings.

    The first image is stored in the file itself, so its offset is 0 and its length is the offset of the second.
    """

    image_offset: int
    image_length: int
    tags: dict[str, tuple[int, ...]]  # by tag name, for the tags in MRAW_TAGS

    @classmethod
    def from_bytes(cls, data: bytes | bytearray, tag_count: int) -> Self:
        """Read an entry: four 4-byte numbers, then the tags, each with a 4-byte header and its value."""
        image_offset, image_length = struct.unpack_from('>4xL4xL', data)
        tags: dict[str, tuple[int, ...]] = {}
        offset = MRAW_ENTRY_NUMBERS_SIZE
        for _ in range(tag_count):
            if offset + 4 > len(data):
                raise ValueError('A tag in the MRAW Header is outside its entry.')
            tag_no, size = struct.unpack_from('>xBH', data, offset)
            offset += 4
            mraw_tag = MRAW_TAGS.get(tag_no)
            if mraw_tag:  # Skip tags that are not known; their size says where the next one starts
                if size < struct.calcsize(mraw_tag.fmt) or offset + size > len(data):
                    raise ValueError(f'The {mraw_tag.name} tag in the MRAW Header has the wrong size.')
                tags[mraw_tag.name] = struct.unpack_from(mraw_tag.fmt, data, offset)
            offset += size
        return cls(image_offset, image_length, tags)


@dataclass(frozen=True)
class MRAWHeader:
    """The header of a Multiple-RAW file, with one entry for each image, the first one included.

    entries_data is what is written back, so that the tags this code does not know, and any bytes after
    the entries, come out unchanged. entries is read from it, and cannot be changed.
    """

    # The fields are in file order. The fields called undef are of unknown purpose.
    id: str
    version: str
    additional_images: int
    image_count: int
    meta_version: str
    undef1: int
    undef2: int
    undef3: int
    undef4: int
    tag_area_size: int  # the size of the tags in each entry, which follow the four numbers
    tag_count: int
    entries_data: bytes

    @classmethod
    def from_bytes(cls, data: bytes | bytearray) -> Self:
        if len(data) < MRAW_HEADER_SIZE:
            raise ValueError(f'MRAW Header must be at least {MRAW_HEADER_SIZE} bytes long')
        (
            id,
            version,
            additional_images,
            image_count,
            meta_version,
            undef1,
            undef2,
            undef3,
            undef4,
            tag_area_size,
            tag_count,
        ) = struct.unpack_from(MRAW_HEADER_FORMAT, data)
        if decode_field(id) != MRAW_ID:
            raise ValueError('This is not a supported Fujifilm Multiple-RAW file.')
        header = cls(
            decode_field(id),
            decode_field(version),
            additional_images,
            image_count,
            decode_field(meta_version),
            undef1,
            undef2,
            undef3,
            undef4,
            tag_area_size,
            tag_count,
            bytes(data[MRAW_HEADER_SIZE:]),
        )
        if header.image_count != header.additional_images + 1:
            raise ValueError(
                f'The MRAW Header has {header.image_count} images and {header.additional_images} additional images.'
            )
        if len(header.entries_data) < header.image_count * header.entry_size:
            raise ValueError('MRAW Header is shorter than its entries.')
        _ = header.entries  # read the entries now, so that a damaged header is an error now
        return header

    @property
    def entry_size(self) -> int:
        return MRAW_ENTRY_NUMBERS_SIZE + self.tag_area_size

    @functools.cached_property
    def entries(self) -> tuple[MRAWEntry, ...]:
        size = self.entry_size
        return tuple(
            MRAWEntry.from_bytes(self.entries_data[offset : offset + size], self.tag_count)
            for offset in range(0, self.image_count * size, size)
        )

    def __bytes__(self) -> bytes:
        id, version, additional_images, image_count, meta_version, *fields, entries_data = dataclasses.astuple(self)
        return (
            struct.pack(
                MRAW_HEADER_FORMAT,
                encode_field(id),
                encode_field(version),
                additional_images,
                image_count,
                encode_field(meta_version),
                *fields,
            )
            + entries_data
        )


def join_sections(
    header: RAFHeader,
    directory: RAFDirectory,
    *,
    mraw_header: bytes = b'',
    preview: bytes,
    cfa_header: Buffer,
    cfa: Buffer,
    extra_data: Buffer = b'',
) -> bytes:
    """The bytes of a RAF file, with zeros up to where the directory says the CFA header starts."""
    start = b''.join((bytes(header), bytes(directory), mraw_header, preview))
    padding = bytes(directory.cfa_header_offset - len(start))
    return b''.join((start, padding, cfa_header, cfa, extra_data))


class RAF:
    """A RAF file. Reading is done once, when the object is made; bytes(raf) writes it back.

    The sensor data is not copied: cfa_header, cfa and extra_data are views into the data given,
    unless that can be changed, such as a bytearray, which is copied first.
    """

    def __init__(self, data: bytes | bytearray | memoryview):
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError('RAF bytes must be of type bytes, bytearray or memoryview')
        view = memoryview(data)
        if not view.readonly:
            view = memoryview(bytes(view))
        if len(view) < FIRST_SECTION_OFFSET:
            raise ValueError(f'RAF bytes must be at least {FIRST_SECTION_OFFSET} bytes long')
        self.header = RAFHeader.from_bytes(bytes(view[:HEADER_SIZE]))
        directory = self.directory = RAFDirectory.from_bytes(bytes(view[HEADER_SIZE:FIRST_SECTION_OFFSET]))
        self.preview_jpeg: JPEG | None = None
        if directory.preview_offset:
            section = self._section(view, 'preview', directory.preview_offset, directory.preview_length)
            self.preview_jpeg = JPEG(bytes(section))
        self.mraw_header: MRAWHeader | None = None
        if directory.mraw_header_offset:
            section = self._section(view, 'MRAW Header', directory.mraw_header_offset, directory.mraw_header_length)
            self.mraw_header = MRAWHeader.from_bytes(bytes(section))

        self.cfa_header = self._section(view, 'CFA header', directory.cfa_header_offset, directory.cfa_header_length)
        self.cfa = self._section(view, 'CFA data', directory.cfa_offset, directory.cfa_length)

        # extra_data is any data after the CFA data. For MRAW files this is typically the additional RAWs.
        self._extra_data_offset = directory.cfa_offset + directory.cfa_length
        self.extra_data = view[self._extra_data_offset :]

    @staticmethod
    def _section(view: memoryview, name: str, offset: int, length: int) -> memoryview:
        """The bytes of a section, which must lie inside the file."""
        if offset + length > len(view):
            raise ValueError(f'The {name} is beyond the end of the file.')
        return view[offset : offset + length]

    @functools.cached_property
    def images(self) -> list['RAF']:
        """The images of a Multiple-RAW file, each as a RAF with one image. Empty for other files.

        They are built the first time this is used, and kept.
        """
        if not self.is_mraw:
            return []
        if self.mraw_header is None:
            raise ValueError('The file is marked as Multiple-RAW but has no Multiple-RAW header.')
        preview = self.preview_jpeg
        if preview is None:
            raise ValueError('A Multiple-RAW file must have a preview JPEG.')
        header = self.mraw_header
        return [self._build_first_image(preview)] + [
            self._build_additional_image(entry, preview) for entry in header.entries[1:]
        ]

    def _build_first_image(self, preview: JPEG) -> 'RAF':
        """The first image, which is stored the usual way: only the directory has to change."""
        return RAF(
            join_sections(
                self.header,
                self.directory.without_mraw(),
                preview=preview.bytes,
                cfa_header=self.cfa_header,
                cfa=self.cfa,
            )
        )

    def _build_additional_image(self, entry: MRAWEntry, preview: JPEG) -> 'RAF':
        """An additional image, which is stored as a complete RAF without a preview."""
        # The additional images follow the first one in extra_data
        start = entry.image_offset - self._extra_data_offset
        if start < 0 or start + entry.image_length > len(self.extra_data):
            raise ValueError('An additional image is outside the data of the file.')
        stored = RAF(self.extra_data[start : start + entry.image_length])
        # Start from the entry's own directory, which has its sensor data lengths,
        # and move the offsets to make room for the preview JPEG
        return RAF(
            join_sections(
                stored.header,
                stored.directory.without_mraw(self.directory.preview_length),
                preview=self._preview_with_exposure(entry, preview),
                cfa_header=stored.cfa_header,
                cfa=stored.cfa,
                extra_data=stored.extra_data,
            )
        )

    def _preview_with_exposure(self, entry: MRAWEntry, preview: JPEG) -> bytes:
        """The preview JPEG with the exposure settings of the entry."""
        tiff_offset = preview.tiff_offset
        if tiff_offset is None:
            return preview.bytes
        jpeg_bytes = bytearray(preview.bytes)
        exif_tags = preview.exif_tags

        def write(name: str, *values: int) -> bool:
            """Write the numbers over the value of the tag of the preview. False if it is not there or they do not fit."""
            exif_tag = exif_tags.get(name)
            if exif_tag is None:
                return False
            try:
                packed = exif_tag.pack(*values)
            except ValueError:
                return False
            start = tiff_offset + exif_tag.value_offset
            jpeg_bytes[start : start + len(packed)] = packed
            return True

        # Tags that are not in the preview, or not in the entry of the image, are left as they are.
        # So is a tag whose new value does not fit; the preview is a copy for display, and the sensor
        # data matters more than a number in it.
        changed: dict[str, tuple[int, ...]] = {}
        for mraw_tag in MRAW_TAGS.values():
            name = mraw_tag.exif_tag
            if name is None or mraw_tag.name not in entry.tags:
                continue
            values = entry.tags[mraw_tag.name]
            if write(name, *values):
                changed[name] = values
        # The APEX values follow the setting that was written. A setting the preview already has stays as it
        # was, with the camera's own APEX value, which is rounded in its own way.
        for name, (source, work_out) in APEX_TAGS.items():
            values = changed.get(source)
            old = exif_tags.get(source)
            if values and old and old.value != values and values[0] > 0 and values[1] > 0:
                write(name, *work_out(*values))
        return bytes(jpeg_bytes)

    @property
    def is_mraw(self) -> bool:
        return self.directory.is_mraw == 1

    def __bytes__(self) -> bytes:
        return join_sections(
            self.header,
            self.directory,
            mraw_header=bytes(self.mraw_header) if self.mraw_header else b'',
            preview=self.preview_jpeg.bytes if self.preview_jpeg else b'',
            cfa_header=self.cfa_header,
            cfa=self.cfa,
            extra_data=self.extra_data,
        )

    @property
    def exif_tags(self) -> dict[str, Tag]:
        if self.preview_jpeg:
            return self.preview_jpeg.exif_tags
        return {}

    def get_exif_tag_display_value(self, tag_name: str) -> object:
        tag = self.exif_tags.get(tag_name)
        return tag.display_value if tag else None

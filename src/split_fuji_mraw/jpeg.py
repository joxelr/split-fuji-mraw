"""The preview JPEG of a RAF file, and where its EXIF data is."""

import functools
import struct
from .exif import EXIF, Tag

EXIF_HEADER = b'Exif\x00\x00'  # starts the payload of the APP1 segment that holds EXIF; TIFF data follows
START_OF_IMAGE = b'\xff\xd8'
END_OF_IMAGE = b'\xff\xd9'
START_OF_SCAN = 0xDA
APP1 = 0xE1
# Markers that are not followed by a length: TEM, RST0-RST7 and SOI/EOI
NO_LENGTH_MARKERS = frozenset([0x01, *range(0xD0, 0xDA)])


class JPEG:
    """A JPEG file. Only the marker segments are read, and the image data is kept as it is."""

    def __init__(self, data: bytes | bytearray):
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError('JPEG bytes must be of type bytes or bytearray')
        if len(data) < 6:
            raise ValueError('JPEG bytes must be at least 6 bytes long')
        if not data.startswith(START_OF_IMAGE) or not data.endswith(END_OF_IMAGE):
            raise ValueError('Invalid JPEG file format')

        self.bytes = bytes(data)  # a copy, so that later changes to data do not change the JPEG

    @functools.cached_property
    def _exif_range(self) -> tuple[int, int] | None:
        """The start and end of the EXIF segment in bytes (start is at 'Exif'), or None if there is none.

        The segments are read in order, because the bytes FF E1 can also appear inside other segments.
        A file can have several APP1 segments; the EXIF one is the one that starts with 'Exif'.
        """
        data = self.bytes
        stop = len(data) - len(END_OF_IMAGE)
        offset = len(START_OF_IMAGE)
        while offset + 2 <= stop and data[offset] == 0xFF:
            marker = data[offset + 1]
            if marker == START_OF_SCAN:
                break  # the image data starts here
            if marker == 0xFF:  # padding before a marker
                offset += 1
            elif marker in NO_LENGTH_MARKERS:
                offset += 2
            else:
                if offset + 4 > stop:
                    break
                start = offset + 4
                end = offset + 2 + struct.unpack_from('>H', data, offset + 2)[0]  # the length includes its own 2 bytes
                if end > stop:
                    break  # the segment runs past the end of the file
                if marker == APP1 and data[start : start + len(EXIF_HEADER)] == EXIF_HEADER:
                    return start, end
                offset = end
        return None

    @property
    def tiff_offset(self) -> int | None:
        """Where the TIFF data of the EXIF block starts in bytes, or None if there is no EXIF.

        The value offsets of the tags in exif_tags are relative to this.
        """
        if self._exif_range is None:
            return None
        return self._exif_range[0] + len(EXIF_HEADER)

    @functools.cached_property
    def exif_tags(self) -> dict[str, Tag]:
        """The EXIF tags that the tool reads, by name; empty if there is no EXIF."""
        if self._exif_range is None:
            return {}
        start, end = self._exif_range
        return EXIF(self.bytes[start:end]).tags

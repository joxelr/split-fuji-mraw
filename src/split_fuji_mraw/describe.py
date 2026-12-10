"""A text report about a RAF file, for people. Nothing here reads or writes files or prints.

The report only has what the parsers read. The EXIF tags are those in EXIF_TAGS and the Multiple-RAW tags
are those in MRAW_TAGS, so a tag that this tool does not know is not shown.
"""

import dataclasses
from typing import TYPE_CHECKING
from .exif import TIFF_TYPES
from .raf import RAF
from .split import CAMERA_TAGS, Exposure, camera_name

if TYPE_CHECKING:
    from _typeshed import DataclassInstance  # only the type checker has it


def text(value: str) -> str:
    """A fixed-size text field, with the padding that fills it left out."""
    return repr(value.rstrip('\x00 '))


def fields(title: str, obj: 'DataclassInstance', leave_out: tuple[str, ...] = ()) -> list[str]:
    """The fields of a dataclass, one to a line, in file order."""
    lines = [title]
    for field in dataclasses.fields(obj):
        if field.name not in leave_out:
            value = getattr(obj, field.name)
            lines.append(f'  {field.name}: {text(value) if isinstance(value, str) else value}')
    return lines


def summary(raf: RAF) -> list[str]:
    lines: list[str] = []
    camera = camera_name(raf)
    if camera:
        lines.append(f'Camera: {camera}')
    images = raf.images or [raf]  # a file with one image has no list of its own
    lines.append(f'Type: Multiple-RAW, {len(images)} images' if raf.is_mraw else 'Type: Single image')
    lines.append('Preview JPEG: yes' if raf.preview_jpeg else 'Preview JPEG: none')
    lines.extend(f'Image {number}: {Exposure.from_raf(image)}' for number, image in enumerate(images, 1))
    shown = [
        f'  {tag.display_name}: {tag.display_value}'
        for name, tag in raf.exif_tags.items()
        if name not in CAMERA_TAGS  # already on the Camera line
    ]
    if shown:
        lines += ['', 'Preview EXIF'] + shown
    return lines


def details(raf: RAF) -> list[str]:
    lines = fields('RAF header', raf.header)
    lines += fields('RAF directory', raf.directory)
    header = raf.mraw_header
    if header:
        lines += fields('MRAW header', header, ('entries_data',))
        lines.append('MRAW entries')
        for number, entry in enumerate(header.entries, 1):
            lines += [
                f'  Entry {number}',
                f'    image_offset: {entry.image_offset}',
                f'    image_length: {entry.image_length}',
            ]
            lines += [f'    {name}: {value}' for name, value in entry.tags.items()]
    tags = raf.exif_tags
    if tags:
        lines.append('Preview EXIF tags, as read')
        for name, tag in tags.items():
            value = f'{tag.value!r}'
            if str(tag.display_value) != str(tag.value):
                value += f' -> {tag.display_value}'
            lines.append(
                f'  0x{tag.tag_number:04X} {name} {TIFF_TYPES[tag.type].name} x{tag.tiff_count}'
                f' at {tag.value_offset} = {value}'
            )
    lines += ['', 'The offsets are in bytes. Only the tags this tool knows are shown.']
    return lines


def describe(raf: RAF, detailed: bool = False) -> str:
    """The report for one file: a summary, and with detailed the layout and the tags that were read.

    Raises ValueError if the images of a Multiple-RAW file cannot be read.
    """
    lines = summary(raf)
    if detailed:
        lines += [''] + details(raf)
    return '\n'.join(lines)

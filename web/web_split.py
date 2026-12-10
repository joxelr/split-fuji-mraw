"""The Python half of the web page: splits an uploaded file and returns plain data for the JavaScript half.

Errors in the file are returned in the result, not raised, so that the page can show them.
"""

import dataclasses
import pathlib
from typing import Any, TypedDict
from split_fuji_mraw.raf import RAF
from split_fuji_mraw.split import Exposure, camera_name, split_images


class Settings(TypedDict):
    """The exposure settings as the page shows them. A setting that the file does not have is None."""

    shutter_speed: str | None
    aperture: str | None
    iso: str | None
    compensation: str | None


class UploadedFile(TypedDict):
    name: str
    data: bytes
    exposure: str
    settings: Settings


class UploadResult(TypedDict):
    error: str | None
    camera: str | None
    exposure: str
    is_mraw: bool
    preview: bytes | None  # the preview JPEG of the input file, which all the images share
    files: list[UploadedFile]


def split_upload(name: str, data: bytes) -> UploadResult:
    """Split the file called name, which has the contents data."""
    try:
        raf = RAF(data)
        files = split_images(raf, pathlib.PurePath(name).stem)
    except ValueError as error:
        return {'error': str(error), 'camera': None, 'exposure': '', 'is_mraw': False, 'preview': None, 'files': []}
    return {
        'error': None,
        'camera': camera_name(raf),
        'exposure': str(Exposure.from_raf(raf)),
        'is_mraw': raf.is_mraw,
        'preview': raf.preview_jpeg.bytes if raf.preview_jpeg else None,
        'files': [
            {
                'name': file.name,
                'data': file.data,
                'exposure': str(file.exposure),
                'settings': Settings(**dataclasses.asdict(file.exposure)),
            }
            for file in files
        ],
    }


def split_js_upload(name: str, js_data: Any) -> UploadResult:
    """As split_upload, for the contents as a JavaScript Uint8Array, which is how the page has them."""
    return split_upload(name, js_data.to_bytes())

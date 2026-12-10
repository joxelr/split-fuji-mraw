"""What to write for a Multiple-RAW file: one RAF per image, and the preview JPEG.

Nothing here reads or writes files or prints, so that the command line and other programs can use it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self
from .raf import RAF

CAMERA_TAGS = ('Make', 'Model')


@dataclass(frozen=True)
class Exposure:
    """The exposure settings from a preview JPEG, as text. A setting that the preview does not have is None."""

    shutter_speed: str | None
    aperture: str | None
    iso: str | None
    compensation: str | None

    @classmethod
    def from_raf(cls, raf: RAF) -> Self:
        def shown(tag_name: str) -> str | None:
            value = raf.get_exif_tag_display_value(tag_name)
            return None if value is None else str(value)

        return cls(
            shutter_speed=shown('ExposureTime'),
            aperture=shown('FNumber'),
            iso=shown('PhotographicSensitivity'),
            compensation=shown('ExposureBiasValue'),
        )

    def __str__(self) -> str:
        """As in '1/150 sec at f/2.2, ISO 125 (+0)', leaving out what is missing."""
        exposure: list[str] = []
        if self.shutter_speed is not None:
            exposure.append(f'{self.shutter_speed} sec')
        if self.aperture is not None:
            exposure.append(f'f/{self.aperture}')
        parts: list[str] = [' at '.join(exposure)] if exposure else []
        if self.iso is not None:
            parts.append(f'ISO {self.iso}')
        summary = ', '.join(parts)
        if self.compensation is not None:
            summary = f'{summary} ({self.compensation})'.strip()
        return summary or 'no exposure data'


@dataclass(frozen=True)
class SplitFile:
    """A file to write: its name, its contents and the exposure settings of its picture."""

    name: str
    data: bytes
    exposure: Exposure


def camera_name(raf: RAF) -> str | None:
    """The make and model from the preview JPEG, or None if it has neither."""
    names = [raf.get_exif_tag_display_value(name) for name in CAMERA_TAGS]
    return ' '.join(str(name) for name in names if name is not None) or None


def bias_labels(exposures: Sequence[Exposure]) -> list[str]:
    """The part of each file name that tells the images apart by exposure compensation, such as '-EV+3'.

    The labels are empty unless there are several images and each has a different compensation. Then it is
    what sets them apart, as in a bracket. If not, the image number alone names the files.
    """
    biases = [exposure.compensation for exposure in exposures]
    if len(biases) < 2 or None in biases or len(set(biases)) < len(biases):
        return [''] * len(biases)
    return [f'-EV{bias}' for bias in biases]


def split_images(raf: RAF, stem: str) -> list[SplitFile]:
    """One RAF for each image of a Multiple-RAW file, named after stem. Empty for any other file."""
    images = raf.images
    exposures = [Exposure.from_raf(image) for image in images]
    labels = bias_labels(exposures)
    return [
        SplitFile(f'{stem}-Image-{number}{label}.RAF', bytes(image), exposure)
        for number, (image, exposure, label) in enumerate(zip(images, exposures, labels), 1)
    ]


def preview_jpeg_file(raf: RAF, stem: str) -> SplitFile:
    """The embedded preview JPEG, named after stem. Raises ValueError if there is none."""
    if not raf.preview_jpeg:
        raise ValueError('This file has no embedded JPEG preview.')
    return SplitFile(f'{stem}.JPG', raf.preview_jpeg.bytes, Exposure.from_raf(raf))

"""Split Fujifilm Multiple-RAW files into one RAF file per image."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version('split-fuji-mraw')
except PackageNotFoundError:  # run from the source without being installed
    __version__ = 'unknown'

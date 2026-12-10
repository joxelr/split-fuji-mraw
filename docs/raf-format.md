# Fujifilm RAF and Multiple-RAW layout

These notes describe the parts of the format that the code reads and writes. They come from
reading one Fujifilm X100VI Multiple-RAW file and from the code, not from a specification, so
treat them as observations. The numbers in the examples are from that file, which holds three images.

All numbers in the RAF structures are **big-endian**. The EXIF data inside the preview JPEG is
little-endian in the sample file; the code reads either.

## A file with one image

```
offset   size       section
0        60         header
60       88         directory
148      ...        preview JPEG (with EXIF)
         padding    zero bytes, up to the CFA header
         ...        CFA header
         ...        CFA data (the sensor data)
```

The directory says where each section is, so the code uses its offsets and lengths and doesn't assume
the order above.

### Header (60 bytes)

| Bytes | Content | Sample |
|---|---|---|
| 16 | File ID, always `FUJIFILMCCD-RAW ` | |
| 4 | Format version | `0201` |
| 8 | Camera number | `FF179503` |
| 32 | Camera name, padded with nulls | `X100VI` |

### Directory (88 bytes)

A 4-byte version (`0101`) followed by 21 four-byte numbers:

| # | Field | Sample (whole file) | Notes |
|---|---|---|---|
| 1 | `is_mraw` | 1 | 1 for a Multiple-RAW file |
| 2 | `undef1` | 0 | unknown |
| 3 | `mraw_header_offset` | 148 | 0 if there is no Multiple-RAW header |
| 4 | `mraw_header_length` | 284 | |
| 5 | `undef2` | 0 | unknown |
| 6 | `preview_offset` | 432 | 0 if there is no preview |
| 7 | `preview_length` | 3,843,775 | |
| 8 | `cfa_header_offset` | 3,844,364 | |
| 9 | `cfa_header_length` | 22,260 | |
| 10 | `cfa_offset` | 3,866,624 | |
| 11 | `cfa_length` | 38,406,848 | |
| 12 | `raf_compression` | 2 | |
| 13 | `undef3` | 38,406,848 | the same as `cfa_length` in every directory in the sample |
| 14-21 | `undef4` to `undef11` | 0 | unknown |

The fields marked unknown are copied as they are.

### Padding after the preview

In the sample, 157 zero bytes sit between the end of the preview and the CFA header. When the code
writes a single-image file, it pads the preview to a multiple of 4 bytes, using 1 to 4 bytes, so a
preview that is already aligned gets 4. This is a guess that matches how the code has always written
the files, and the converters tested accept it. When the code writes the original back, it pads up to
the CFA header offset in the directory, which restores the original bytes.

## A Multiple-RAW file

The first image is stored the usual way. After its CFA data, each additional image follows as a
complete RAF file, with its own header and directory:

```
0            header and directory of the whole file
148          Multiple-RAW header (284 bytes for 3 images)
432          preview JPEG (shared by all images)
...          CFA header and CFA data of image 1
42,273,472   image 2: a complete RAF file (29,688,528 bytes)
71,962,000   image 3: a complete RAF file (41,924,752 bytes)
```

The first image ends where the second begins, which is also the offset the Multiple-RAW header gives
for the second image. The code reads the additional images from the data after the first image's CFA
data, and reports an error if the header points outside it.

### Multiple-RAW header

44 bytes, then one entry for each image. The size of an entry is 16 bytes plus the size of the tags
in the header (64 in the sample, so 80 bytes):

| Bytes | Content | Sample |
|---|---|---|
| 16 | ID, always `FUJIFILMM-RAW   ` | |
| 4 | Version | `1.00` |
| 4 | Number of additional images | 2 |
| 4 | Number of images | 3 |
| 4 | Meta version | `1.00` |
| 8 | Four unknown 2-byte numbers | 0 |
| 2 | Size of the tags in each entry | 64 |
| 2 | Number of tags in each entry | 7 |

Each entry:

| Bytes | Content |
|---|---|
| 0-3 | unknown (0) |
| 4-7 | offset of the image in the file (0 for the first image) |
| 8-11 | unknown (0) |
| 12-15 | length of the image in bytes. For the first image this is the offset of the second |
| 16-... | the tags, as many bytes as the header says (the last 2 are unknown, 0, in the sample) |

Each tag is a 4-byte header (1 unknown byte, the tag number, and a 2-byte size) and then its value.
The code skips tag numbers it doesn't know, using the size. It reports an error if the number of images
is not the number of additional images plus one, or if the tags don't fit in their entry.

| Tag | Content | Image 1 | Image 2 | Image 3 |
|---|---|---|---|---|
| 1 | Image number, from 0 (one number) | 0 | 1 | 2 |
| 3 | Exposure compensation (two signed numbers: numerator, denominator) | 0/100 | -300/100 | 300/100 |
| 4 | Same as tag 3 in the sample | | | |
| 5 | Exposure time (two numbers) | 10/1500 | 10/12500 | 10/180 |
| 6 | F number (two numbers) | 220/100 | 220/100 | 220/100 |
| 7 | ISO | 125 | 125 | 125 |
| 8 | unknown | 0 | 0 | 0 |

The preview in the file shows the settings of the first image. The tags for the other images are what
the tool writes into their copies of the preview.

### Additional images

An additional image is a RAF file with the structure above, with these differences from a normal file:

- Its directory has no preview (`preview_offset` and `preview_length` are 0).
- The CFA header starts at byte 268, not 148. The 120 bytes in between are zeros.
- Its own directory has the correct `cfa_length`, and the same value in `undef3`. A splitter must keep
  these. Using the first image's lengths, or working them out from the file length as if the CFA header
  started at byte 148, gives values that are too large.

## What the split writes

For each image, the tool writes a single-image file:

1. The header of the original file.
2. A directory with `is_mraw` and the Multiple-RAW header fields set to 0, the preview at byte 148 and
   the other sections after it. Everything else, including the lengths and `undef3`, is the image's own.
3. The preview JPEG of the original file. For images other than the first, the exposure time, f number,
   ISO and exposure compensation in its EXIF data are replaced with the image's tags. The shutter speed
   value (Tv) and aperture value (Av) are then worked out again from the new time and f number, as
   log2(1/time) and 2 x log2(f number) in hundredths, but only when the time or f number changed.
   The brightness value (Bv) is left as it is, because it is the brightness of the scene.
4. Padding, then the image's CFA header and CFA data.

The sizes in the sample come out at 42,273,032, 33,532,184 and 45,768,408 bytes.

## EXIF in the preview

The preview JPEG has an APP1 segment starting with `Exif\0\0`, followed by a TIFF structure. The code
finds that segment by reading the JPEG's marker segments in order, up to the start of the image data,
because the bytes `FF E1` can also appear inside other segments. The offsets that the EXIF reader gives
for each value are relative to the start of the TIFF data, so writing a value into the JPEG needs the
offset of the TIFF data as well (`JPEG.tiff_offset`).

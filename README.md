# split-fuji-mraw

Splits a Fujifilm Multiple-RAW file into one regular `.RAF` file per image.

When you shoot in HDR mode with RAW output, some Fujifilm cameras save all the frames in one `.RAF` file. Adobe
calls this an "HDR RAF". Most RAW converters open only the first image and ignore the rest, and Adobe's DNG
conversion drops the others unless you embed the original. This tool writes each image to its own file, with its
own exposure settings (in the sample, three frames at -3, 0 and +3 EV). RAW converters can then open each file
like any other Fujifilm RAW, and you can merge the frames yourself.

The input file is never changed.

## Before you use it

The tool only reads your input files and never opens them for writing, and it refuses to overwrite one. But it has
been checked against files from one camera (see [What has been tested](#what-has-been-tested)), and it comes
with no warranty, as the [MIT license](LICENSE) says. With that in mind:

- Keep a copy of your original files somewhere else.
- Write the output to a different folder with `-o`.
- Use `--dry-run` to see what would be written, and `--info` to see what is in a file. Neither writes anything.

## Install

The tool has no dependencies. It needs Python 3.13 or later, and [uv](https://docs.astral.sh/uv/) takes care of
that: it installs the tool and a suitable Python together. So you only need uv and Git.

### 1. Install uv

Skip this step if `uv --version` already prints a version.

On macOS or Linux, in a terminal:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Or use a package manager: `brew install uv` on macOS, or `winget install --id=astral-sh.uv -e` on Windows.
There are more ways in [uv's installation guide](https://docs.astral.sh/uv/getting-started/installation/).

Then close the terminal and open a new one, so that it finds `uv`.

### 2. Install the tool

The tool is installed from this repository, so Git must be installed too. Check with `git --version`. If you
don't have it, macOS offers to install it the first time you run `git`, and on Windows you can use
`winget install --id Git.Git -e`.

```sh
uv tool install git+https://github.com/joxelr/split-fuji-mraw
```

If your computer has no Python 3.13, uv downloads one for the tool. It is kept apart from any other Python.

### 3. Run it

```sh
split-fuji-mraw DSCF0001.RAF -o out
```

If the shell says the command is not found, run `uv tool update-shell` and open a new terminal.

To update the tool, or to remove it:

```sh
uv tool install --reinstall git+https://github.com/joxelr/split-fuji-mraw
uv tool uninstall split-fuji-mraw
```

To run it once without installing it, use
`uvx --from git+https://github.com/joxelr/split-fuji-mraw split-fuji-mraw DSCF0001.RAF -o out`.

## Quick start

Give it a Multiple-RAW file. Without `-o`, the files are written to the current folder:

```sh
split-fuji-mraw DSCF0001.RAF -o out
```

The output looks like this:

```
Read DSCF0001.RAF, Size 113.9 MB : 1/150 sec at f/2.2, ISO 125 (+0)
	Camera: FUJIFILM X100VI

Contains 3 raw images.
Wrote out/DSCF0001-Image-1-EV+0.RAF, Size 42.3 MB : 1/150 sec at f/2.2, ISO 125 (+0)
Wrote out/DSCF0001-Image-2-EV-3.RAF, Size 33.5 MB : 1/1250 sec at f/2.2, ISO 125 (-3)
Wrote out/DSCF0001-Image-3-EV+3.RAF, Size 45.8 MB : 1/18 sec at f/2.2, ISO 125 (+3)
```

The last number in brackets is the exposure compensation, in EV.

The files are named after the input file and the image number. If the images have different exposure
compensations, as in an exposure bracket, the compensation is added to the name, as in `-EV-3`. If not,
for example when the images differ in some other way, only the number is used: `DSCF0001-Image-2.RAF`.

### Several files

Give it any number of files, or a folder, or a wildcard:

```sh
split-fuji-mraw DSCF0001.RAF DSCF0002.RAF -o out
split-fuji-mraw photos -o out
split-fuji-mraw "photos/*.RAF" -o out
```

A folder means the `.RAF` files directly in it, not those in its subfolders. Each file is read once, even
if it is named twice. A problem with one file does not stop the others: it is reported at the end, and the
exit status is 1. The overwrite checks are made for each file: a file whose output already exists is skipped
as a whole, and a file that would overwrite one of the inputs, or an output of another input, is skipped.

### Looking inside a file

`--info` shows what is in each file and writes nothing:

```
$ split-fuji-mraw --info DSCF0001.RAF
DSCF0001.RAF, Size 113.9 MB
Camera: FUJIFILM X100VI
Type: Multiple-RAW, 3 images
Preview JPEG: yes
Image 1: 1/150 sec at f/2.2, ISO 125 (+0)
Image 2: 1/1250 sec at f/2.2, ISO 125 (-3)
Image 3: 1/18 sec at f/2.2, ISO 125 (+3)

Preview EXIF
  Orientation: 1
  XResolution: 72.00
  YResolution: 72.00
  ResolutionUnit: 2
  Software: Digital Camera X100VI Ver1.01
  Exposure Time: 1/150
  F Number: 2.2
  ISO: 125
  Exif Version: 2.32
  Shutter Speed Value: 7.20 Tv
  Aperture Value: 2.30 Av
  Brightness Value: 5.70 Bv
  Exposure Compensation: +0
```

Add `-v` for the layout of the file (the directory with the offset and length of each section, the
Multiple-RAW header and its entries) and the EXIF tags as they were read, with their type and position. It only
shows the tags the tool reads, so a tag that it does not know is not listed.

### Options

| Option | Effect |
|---|---|
| `-o DIR`, `--output-dir DIR` | Write the files to `DIR`, which is created if needed |
| `-f`, `--force` | Overwrite existing files. Without it, nothing is written if any output file already exists |
| `-n`, `--dry-run` | Show what would be written, and write nothing. The overwrite checks still apply |
| `--info` | Show what is in each file, and write nothing. It cannot be used with `--dry-run` |
| `-v`, `--verbose` | With `--info`, also show the layout of the file and the tags that were read |
| `--extract-jpeg` | Also write the embedded JPEG preview, such as `DSCF0001.JPG`, for each Multiple-RAW file |
| `--version` | Show the version and exit |

A `.RAF` file that is not a Multiple-RAW file is reported and skipped: nothing is written for it, not even
the preview, and it is not an error. Files not named `.RAF` are left out without a message, so a wildcard such
as `"photos/*"` can be used on a mixed folder.

## What the output contains

Each split file is a complete single-image RAF with the sensor data and exposure settings of its image.
All of them carry the preview JPEG of the original file, with only the exposure time, f number, ISO and
exposure compensation changed to match the image, and the shutter speed and aperture values (Tv and Av)
worked out again when the time or f number changed. The brightness value (Bv) is the scene's, so it stays.

## What has been tested

Everything here was checked against one file from a Fujifilm X100VI, which holds three images at
0, -3 and +3 EV:

- The CFA header and sensor data in each split file are byte-for-byte those of its image in the original.
- LibRaw decodes the split files, and they open in Lightroom Classic.
- Reading the original and writing it back gives the same bytes.

Other camera models, and other ways of shooting Multiple-RAW, may store things differently. If a file
doesn't work, please check it before relying on the output. The notes in [docs/raf-format.md](docs/raf-format.md)
describe what the code assumes.

## How the code is organized

| Module | What it does |
|---|---|
| [`__main__.py`](src/split_fuji_mraw/__main__.py) | The command line: reads the file, checks the output paths, writes the files |
| [`split.py`](src/split_fuji_mraw/split.py) | What to write: the name, bytes and exposure settings of each split image. No file access, so other programs can use it |
| [`raf.py`](src/split_fuji_mraw/raf.py) | The RAF file: header, directory, Multiple-RAW header, and the split into single images |
| [`describe.py`](src/split_fuji_mraw/describe.py) | The text of `--info`. No file access, like `split.py` |
| [`jpeg.py`](src/split_fuji_mraw/jpeg.py) | The preview JPEG, and where its EXIF data is |
| [`exif.py`](src/split_fuji_mraw/exif.py) | A small EXIF reader. It only reads the few tags the tool needs |
| [`web/`](web) | The web page: `index.html`, `worker.js` that runs Pyodide, and `web_split.py`, the Python it calls |

## Web page

`web/` has a page that splits a file in the browser, without uploading it. It runs the same Python code with
[Pyodide](https://pyodide.org/), which is Python compiled to WebAssembly. The page only passes the file in and
shows the results, with the preview JPEG stored in the file; the code that reads the format is the package in `src/`.

You can use it online at <https://joxelr.github.io/split-fuji-mraw/>. The file stays on your computer: the page
doesn't upload it. If you would rather not trust a hosted page, run it yourself:

```sh
tools/build_web.sh
python3 -m http.server -d web
```

Then open <http://localhost:8000>. `tools/build_web.sh` downloads Pyodide (13 MB) once, checks it against the checksums
in the script, and the page loads it from its own folder, so nothing comes from another site. The browser keeps it after
the first visit.
Splitting a file takes the Python side roughly five to six times the size of the file in memory (measured on one
114 MB file), so very large files, or phones, may not work.

## Acknowledgments

Some of the tag names and their meanings were learned from the code of [ExifTool](https://exiftool.org/)
by Phil Harvey. The output was checked with [LibRaw](https://www.libraw.org/).

## Not affiliated with Fujifilm

This is an independent project. It is not made by, affiliated with or endorsed by FUJIFILM Corporation. Fujifilm,
X100VI and RAF are names used only to say which files the tool works with, and belong to their owners.

## License

[MIT](LICENSE)

## Development

To run the code in a clone of this repository, without installing it:

```sh
uv run split-fuji-mraw samples/DSCF0001.RAF -o out
PYTHONPATH=src python3 -m split_fuji_mraw samples/DSCF0001.RAF -o out   # without uv
```

To install the clone as a command, use `uv tool install .`, and `uv tool install --reinstall .` after changing the code.

To run the tests:

```sh
python3 -m unittest discover -s tests
```

The tests build small RAF files in memory, laid out like the real thing, so no sample images are needed.
Keep your own sample files in `samples/` and the output in `out/`. Git ignores both folders, and it
ignores `.RAF` files everywhere, so none of them is committed by accident.

The code has type annotations, checked with [pyright](https://github.com/microsoft/pyright) in strict mode.
It is a development tool only, so the tool itself still has no dependencies:

```sh
uv run pyright
```

GitHub runs the tests and pyright on every pull request, on Linux, macOS and Windows.

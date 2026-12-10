"""The command line: split Fujifilm Multiple-RAW files into one RAF file per image."""

import argparse
import glob
import pathlib
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple, NoReturn, override
from . import __version__
from .describe import describe
from .raf import RAF
from .split import Exposure, SplitFile, camera_name, preview_jpeg_file, split_images


@dataclass(frozen=True)
class Options:
    """The command line arguments."""

    paths: list[str]
    output_dir: pathlib.Path
    force: bool
    dry_run: bool
    extract_jpeg: bool
    info: bool
    verbose: bool


class Output(NamedTuple):
    """A file to write, and the summary to show when it is written."""

    path: pathlib.Path
    data: bytes
    summary: str


def megabytes(size: int) -> str:
    return f'{size / 1000 / 1000:,.1f} MB'


def kilobytes(size: int) -> str:
    return f'{size / 1000:,.1f} kB'


class HelpfulParser(argparse.ArgumentParser):
    """Shows the full help with a usage error, because the short usage line does not say what the options are."""

    @override
    def error(self, message: str) -> NoReturn:
        self.print_help(sys.stderr)
        self.exit(2, f'\n{self.prog}: error: {message}\n')


def parse_args(argv: Sequence[str] | None) -> Options:
    parser = HelpfulParser(
        prog='split-fuji-mraw',  # not __main__.py, which is what python -m would show
        description='Split Fujifilm Multiple-RAW files into one RAF file per image. The input files are never changed.',
        epilog='Examples:\n'
        '  split-fuji-mraw DSCF0001.RAF -o out\n'
        '  split-fuji-mraw photos -o out --extract-jpeg\n'
        '  split-fuji-mraw -n "photos/*.RAF"\n'
        '  split-fuji-mraw --info -v DSCF0001.RAF',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        'paths',
        metavar='PATH',
        nargs='+',
        help='Fujifilm Multiple-RAW RAF files, or folders with RAF files in them. '
        'A wildcard such as "photos/*.RAF" is expanded if your shell does not do it.',
    )
    parser.add_argument(
        '-o',
        '--output-dir',
        type=pathlib.Path,
        default=pathlib.Path('.'),
        help='Folder for the output files, created if needed. Default: the current folder.',
    )
    parser.add_argument('-f', '--force', action='store_true', help='Overwrite output files that already exist.')
    parser.add_argument('-n', '--dry-run', action='store_true', help='Show what would be written, and write nothing.')
    parser.add_argument(
        '--extract-jpeg', action='store_true', help='Also write the embedded JPEG preview of each Multiple-RAW file.'
    )
    parser.add_argument('--info', action='store_true', help='Show what is in each file, and write nothing.')
    parser.add_argument(
        '-v',
        '--verbose',
        action='store_true',
        help='With --info, also show the layout of the file and the tags that were read.',
    )
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    args = parser.parse_args(argv)
    if args.verbose and not args.info:
        parser.error('-v needs --info')
    if args.info and args.dry_run:
        parser.error('--info and --dry-run cannot be used together')
    return Options(**vars(args))


def is_raf(path: pathlib.Path) -> bool:
    return path.suffix.lower() == '.raf'


def expand_inputs(paths: Sequence[str]) -> tuple[list[pathlib.Path], list[str]]:
    """The RAF files to read, once each, and the messages about what could not be found.

    A file is read as it is. A folder stands for the .RAF files directly in it. A path that does not exist
    is taken as a wildcard, for a shell that does not expand them, such as the Windows one. Files that are
    not named .RAF are left out, so that a wildcard like "photos/*" can be used on a mixed folder.
    """
    files: list[pathlib.Path] = []
    errors: list[str] = []
    for argument in paths:
        path = pathlib.Path(argument)
        if path.is_dir():
            found = sorted(item for item in path.iterdir() if item.is_file() and is_raf(item))
            if not found:
                errors.append(f'{path}: There are no .RAF files in this folder.')
        elif path.exists():
            found = [path] if is_raf(path) else []
        else:
            matches = sorted(pathlib.Path(match) for match in glob.glob(argument) if pathlib.Path(match).is_file())
            if not matches:
                errors.append(f'File {path.name} not found.')
            found = [match for match in matches if is_raf(match)]
        files.extend(found)

    unique: dict[pathlib.Path, pathlib.Path] = {}  # by full path, so that a file given twice is read once
    for file in files:
        unique.setdefault(file.resolve(), file)
    return list(unique.values()), errors


def planned_outputs(options: Options, in_file: pathlib.Path, raf: RAF, images: list[SplitFile]) -> list[Output]:
    """The files to write. A file that is not Multiple-RAW has none, not even its preview."""

    def output(file: SplitFile, size: str) -> Output:
        return Output(options.output_dir / file.name, file.data, f'Size {size} : {file.exposure}')

    if not raf.is_mraw:
        return []
    outputs = [output(file, megabytes(len(file.data))) for file in images]
    if options.extract_jpeg:
        file = preview_jpeg_file(raf, in_file.stem)
        outputs.append(output(file, kilobytes(len(file.data))))
    return outputs


def check_overwrites(
    outputs: list[Output], inputs: list[pathlib.Path], written: set[pathlib.Path], force: bool
) -> None:
    """Raise ValueError if writing the outputs would overwrite something that must be kept."""
    # samefile, and not a comparison of paths, also catches a hard link to an input
    if any(output.path.exists() and any(other.samefile(output.path) for other in inputs) for output in outputs):
        raise ValueError('An output file would overwrite an input file. Nothing was written.')
    if any(output.path.resolve() in written for output in outputs):
        raise ValueError('An output file would overwrite the output of another input. Nothing was written.')
    existing = [output.path for output in outputs if output.path.exists()]
    if existing and not force:
        raise ValueError(
            'Not overwriting existing files (use --force to overwrite):\n' + '\n'.join(f'  {path}' for path in existing)
        )


def show_info(in_file: pathlib.Path, verbose: bool) -> None:
    """Print what is in a file. Raises OSError or ValueError if it cannot be read."""
    file_bytes = in_file.read_bytes()
    raf = RAF(file_bytes)
    print(f'{in_file}, Size {megabytes(len(file_bytes))}')
    print(describe(raf, verbose))


def split_file(options: Options, in_file: pathlib.Path, inputs: list[pathlib.Path], written: set[pathlib.Path]) -> None:
    """Read one file and write its images. Raises OSError or ValueError if the file cannot be read, or its
    outputs cannot be written; nothing is written if one of the checks fails. inputs are all the files
    being read, and written holds the paths written so far, which this adds to.
    """
    file_bytes = in_file.read_bytes()
    raf = RAF(file_bytes)
    images = split_images(raf, in_file.stem)  # first, so that a damaged file is reported before anything is printed
    print(f'Read {in_file}, Size {megabytes(len(file_bytes))} : {Exposure.from_raf(raf)}')
    camera = camera_name(raf)
    if camera:
        print(f'\tCamera: {camera}')
    print()
    if raf.is_mraw:
        print(f'Contains {len(images)} raw images.')
    else:
        print(f'{in_file} is not a Multiple-RAW file.')

    outputs = planned_outputs(options, in_file, raf, images)
    check_overwrites(outputs, inputs, written, options.force)  # all of them, before the first is written

    if options.dry_run:
        for output in outputs:
            print(f'Would write {output.path}, {output.summary}')
        return

    try:
        if outputs:
            options.output_dir.mkdir(parents=True, exist_ok=True)
        for output in outputs:
            output.path.write_bytes(output.data)
            written.add(output.path.resolve())
            print(f'Wrote {output.path}, {output.summary}')
    except OSError as error:
        raise ValueError(f'Could not write the files: {error}') from error


def main(argv: Sequence[str] | None = None) -> None:
    options = parse_args(argv)

    inputs, errors = expand_inputs(options.paths)
    written: set[pathlib.Path] = set()
    for number, in_file in enumerate(inputs):
        if number:
            print()
        try:
            if options.info:
                show_info(in_file, options.verbose)
            else:
                split_file(options, in_file, inputs, written)
        except (OSError, ValueError) as error:
            errors.append(f'{in_file}: {error}')
    if errors:
        sys.exit('\n'.join(errors))


if __name__ == '__main__':
    main()

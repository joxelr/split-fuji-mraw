import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

# support sets up the import path for split_fuji_mraw, so it is imported first
from support import EXPOSURES, SRC, build_mraw, build_single_raf, preview_jpeg
from split_fuji_mraw.__main__ import expand_inputs, main, parse_args, planned_outputs
from split_fuji_mraw.raf import RAF
from split_fuji_mraw.split import split_images

# what follows 'Image-' in the names of the three images of build_mraw: their number and their exposure bias
IMAGE_LABELS = ('1-EV+0', '2-EV-3', '3-EV+3')


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)
        self.mraw = self.dir / 'IMG_0001.RAF'
        self.mraw.write_bytes(build_mraw())
        self.work = self.dir / 'work'
        self.work.mkdir()
        previous = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(os.chdir, previous)

    def run_main(self, *args):
        """Run main(); return (exit status, output). A message from sys.exit is the status."""
        out = io.StringIO()
        status = 0
        with contextlib.redirect_stdout(out):
            try:
                main([str(a) for a in args])
            except SystemExit as exit:
                status = exit.code
        return status, out.getvalue()

    def names(self, folder=None):
        return sorted(p.name for p in (folder or self.work).iterdir())


class SplitTests(CliTestCase):
    def test_writes_each_image_to_the_current_folder(self):
        status, output = self.run_main(self.mraw)
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), [f'IMG_0001-Image-{label}.RAF' for label in IMAGE_LABELS])
        self.assertIn('Contains 3 raw images.', output)
        self.assertEqual(output.count('Wrote IMG_0001-Image-'), 3)
        self.assertIn('1/150 sec at f/2.2, ISO 125 (+0)', output)
        self.assertIn('1/1250 sec at f/2.2, ISO 125 (-3)', output)

    def test_missing_file(self):
        status, _ = self.run_main(self.dir / 'missing.RAF')
        self.assertEqual(status, 'File missing.RAF not found.')

    def test_file_that_is_not_a_raf(self):
        other = self.dir / 'OTHER.RAF'
        other.write_bytes(b'\xff' * 300)
        status, _ = self.run_main(other)
        self.assertEqual(status, f'{other}: This is not a supported Fujifilm RAW file.')
        self.assertEqual(self.names(), [])

    def test_damaged_file(self):
        damaged = self.dir / 'DAMAGED.RAF'
        damaged.write_bytes(build_mraw()[:-10])
        status, output = self.run_main(damaged)
        self.assertEqual(status, f'{damaged}: An additional image is outside the data of the file.')
        self.assertEqual(self.names(), [])

    def test_file_with_one_image(self):
        single = self.dir / 'SINGLE.RAF'
        single.write_bytes(build_single_raf())
        status, output = self.run_main(single)
        self.assertEqual(status, 0)
        self.assertIn('is not a Multiple-RAW file.', output)
        self.assertEqual(self.names(), [])


class ProblemTests(CliTestCase):
    def test_file_without_exposure_data(self):
        single = self.dir / 'NOPREVIEW.RAF'
        single.write_bytes(build_single_raf(with_preview=False))
        status, output = self.run_main(single)
        self.assertEqual(status, 0)
        self.assertNotIn('None', output)

    @unittest.skipIf(sys.platform == 'win32', 'chmod cannot take away read access on Windows')
    def test_file_that_cannot_be_read(self):
        self.mraw.chmod(0)
        self.addCleanup(self.mraw.chmod, 0o644)
        status, _ = self.run_main(self.mraw)
        self.assertIsInstance(status, str)
        self.assertIn(str(self.mraw), status)
        self.assertEqual(self.names(), [])

    def test_output_folder_is_a_file(self):
        blocker = self.dir / 'blocker'
        blocker.write_bytes(b'')
        status, _ = self.run_main(self.mraw, '-o', blocker)
        self.assertIsInstance(status, str)
        self.assertIn(blocker.name, status)  # Windows doubles the backslashes in the error

    def test_file_that_is_not_named_raf_is_ignored(self):
        other = self.work / 'IMG_0001.JPG'  # even if it is a RAF inside
        other.write_bytes(self.mraw.read_bytes())
        status, output = self.run_main(other, '--extract-jpeg')
        self.assertEqual(status, 0)
        self.assertEqual(output, '')
        self.assertEqual(self.names(), ['IMG_0001.JPG'])


class OutputFolderTests(CliTestCase):
    def test_output_dir_is_created(self):
        target = self.dir / 'out' / 'split'
        for flag in ('-o', '--output-dir'):
            with self.subTest(flag=flag):
                status, output = self.run_main(self.mraw, flag, target, '--force')
                self.assertEqual(status, 0)
                self.assertEqual(self.names(target), [f'IMG_0001-Image-{label}.RAF' for label in IMAGE_LABELS])
                self.assertIn(f'Wrote {target / "IMG_0001-Image-1-EV+0.RAF"}', output)
        self.assertEqual(self.names(), [])


class OverwriteTests(CliTestCase):
    def test_refuses_to_overwrite(self):
        existing = self.work / 'IMG_0001-Image-2-EV-3.RAF'
        existing.write_bytes(b'keep me')
        status, _ = self.run_main(self.mraw)
        self.assertIn('IMG_0001-Image-2-EV-3.RAF', status)
        self.assertIn('--force', status)
        self.assertEqual(existing.read_bytes(), b'keep me')
        self.assertEqual(self.names(), ['IMG_0001-Image-2-EV-3.RAF'])  # nothing else was written

    def test_force_overwrites(self):
        existing = self.work / 'IMG_0001-Image-2-EV-3.RAF'
        existing.write_bytes(b'replace me')
        status, _ = self.run_main(self.mraw, '--force')
        self.assertEqual(status, 0)
        self.assertNotEqual(existing.read_bytes(), b'replace me')


    def test_short_force_flag(self):
        existing = self.work / 'IMG_0001-Image-2-EV-3.RAF'
        existing.write_bytes(b'replace me')
        status, _ = self.run_main(self.mraw, '-f')
        self.assertEqual(status, 0)
        self.assertNotEqual(existing.read_bytes(), b'replace me')


    def test_never_overwrites_an_input_through_a_hard_link(self):
        before = self.mraw.read_bytes()
        os.link(self.mraw, self.work / 'IMG_0001-Image-1-EV+0.RAF')
        status, _ = self.run_main(self.mraw, '--force')
        self.assertIn('input file', status)
        self.assertEqual(self.mraw.read_bytes(), before)


class DryRunTests(CliTestCase):
    def test_writes_nothing_and_says_what_it_would_write(self):
        status, output = self.run_main(self.mraw, '--dry-run', '-o', self.dir / 'new')
        self.assertEqual(status, 0)
        self.assertFalse((self.dir / 'new').exists())
        self.assertEqual(self.names(), [])
        self.assertEqual(output.count('Would write '), 3)
        self.assertNotIn('Wrote ', output)

    def test_still_refuses_to_overwrite(self):
        (self.work / 'IMG_0001-Image-2-EV-3.RAF').write_bytes(b'keep me')
        status, _ = self.run_main(self.mraw, '-n')
        self.assertIn('--force', status)


class InfoTests(CliTestCase):
    def test_shows_a_summary_and_writes_nothing(self):
        status, output = self.run_main(self.mraw, '--info', '-o', self.dir / 'new')
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), [])
        self.assertFalse((self.dir / 'new').exists())
        self.assertIn(f'{self.mraw}, Size ', output)
        self.assertIn('Type: Multiple-RAW, 3 images', output)
        self.assertIn('Image 2: 1/1250 sec at f/2.2, ISO 125 (-3)', output)
        self.assertNotIn('RAF directory', output)

    def test_verbose_adds_the_details(self):
        status, output = self.run_main(self.mraw, '--info', '-v')
        self.assertEqual(status, 0)
        self.assertIn('Type: Multiple-RAW, 3 images', output)
        self.assertIn('RAF directory', output)
        self.assertEqual(self.run_main(self.mraw, '--info', '--verbose')[1], output)

    def test_works_on_a_file_that_is_not_multiple_raw(self):
        single = self.dir / 'SINGLE.RAF'
        single.write_bytes(build_single_raf())
        status, output = self.run_main(single, '--info')
        self.assertEqual(status, 0)
        self.assertIn('Type: Single image', output)

    def test_several_files_are_separated_by_a_blank_line(self):
        other = self.dir / 'OTHER.RAF'
        other.write_bytes(build_single_raf())
        _, output = self.run_main(self.mraw, other, '--info')
        self.assertEqual(output.count(', Size '), 2)
        self.assertIn('\n\n', output)

    def test_damaged_file_is_reported(self):
        damaged = self.dir / 'DAMAGED.RAF'
        damaged.write_bytes(build_mraw()[:-10])
        status, _ = self.run_main(damaged, '--info')
        self.assertEqual(status, f'{damaged}: An additional image is outside the data of the file.')

    def test_ignores_files_that_are_not_raf(self):
        other = self.dir / 'notes.txt'
        other.write_text('not a RAF file')
        status, output = self.run_main(other, '--info')
        self.assertEqual(status, 0)
        self.assertEqual(output, '')


class ExtractJpegTests(CliTestCase):
    def test_extract_jpeg(self):
        status, output = self.run_main(self.mraw, '--extract-jpeg')
        self.assertEqual(status, 0)
        self.assertEqual(self.names()[-1], 'IMG_0001.JPG')
        self.assertEqual((self.work / 'IMG_0001.JPG').read_bytes(), preview_jpeg(EXPOSURES[0]))
        self.assertIn('Wrote IMG_0001.JPG', output)

    def test_no_jpeg_from_a_file_that_is_not_multiple_raw(self):
        single = self.dir / 'SINGLE.RAF'
        single.write_bytes(build_single_raf())
        status, output = self.run_main(single, '--extract-jpeg')
        self.assertEqual(status, 0)
        self.assertIn('is not a Multiple-RAW file.', output)
        self.assertEqual(self.names(), [])

    def test_no_jpeg_by_default(self):
        self.run_main(self.mraw)
        self.assertNotIn('IMG_0001.JPG', self.names())

    def test_jpeg_is_checked_for_overwrite(self):
        (self.work / 'IMG_0001.JPG').write_bytes(b'keep me')
        status, _ = self.run_main(self.mraw, '--extract-jpeg')
        self.assertIn('IMG_0001.JPG', status)


class ManyInputsTests(CliTestCase):
    def setUp(self):
        super().setUp()
        self.folder = self.dir / 'folder'
        self.folder.mkdir()
        for name in ('A.RAF', 'B.raf'):  # the extension can be in any case
            (self.folder / name).write_bytes(build_mraw())
        (self.folder / 'notes.txt').write_text('not a RAF file')

    def images(self, *stems):
        return sorted(f'{stem}-Image-{label}.RAF' for stem in stems for label in IMAGE_LABELS)

    def test_several_files(self):
        status, output = self.run_main(self.folder / 'A.RAF', self.folder / 'B.raf')
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), self.images('A', 'B'))
        self.assertEqual(output.count('Read '), 2)

    def test_folder(self):
        status, _ = self.run_main(self.folder)
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), self.images('A', 'B'))  # notes.txt is not a RAF file, so it is left out

    def test_folder_is_not_searched_in_subfolders(self):
        sub = self.folder / 'sub'
        sub.mkdir()
        (sub / 'C.RAF').write_bytes(build_mraw())
        self.run_main(self.folder)
        self.assertEqual(self.names(), self.images('A', 'B'))

    def test_wildcard_that_the_shell_did_not_expand(self):
        status, _ = self.run_main(self.folder / 'A*')
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), self.images('A'))

    def test_wildcard_leaves_out_files_that_are_not_raf(self):
        status, output = self.run_main(self.folder / '*')
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), self.images('A', 'B'))
        self.assertEqual(output.count('Read '), 2)

    def test_file_that_is_not_raf_is_left_out(self):
        status, output = self.run_main(self.folder / 'notes.txt', self.folder / 'A.RAF')
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), self.images('A'))
        self.assertEqual(output.count('Read '), 1)

    def test_extract_jpeg_only_for_multiple_raw_files(self):
        (self.folder / 'C.RAF').write_bytes(build_single_raf())
        status, _ = self.run_main(self.folder, '--extract-jpeg')
        self.assertEqual(status, 0)
        self.assertEqual(self.names(), sorted(self.images('A', 'B') + ['A.JPG', 'B.JPG']))

    def test_folder_without_raf_files(self):
        empty = self.dir / 'empty'
        empty.mkdir()
        status, _ = self.run_main(empty)
        self.assertEqual(status, f'{empty}: There are no .RAF files in this folder.')

    def test_wildcard_without_matches(self):
        status, _ = self.run_main(self.folder / '*.XYZ')
        self.assertEqual(status, 'File *.XYZ not found.')

    def test_same_file_twice_is_read_once(self):
        status, output = self.run_main(self.folder / 'A.RAF', self.folder / '..' / 'folder' / 'A.RAF')
        self.assertEqual(status, 0)
        self.assertEqual(output.count('Read '), 1)

    def test_problem_with_one_file_does_not_stop_the_others(self):
        (self.folder / 'BAD.RAF').write_bytes(b'\xff' * 300)
        status, _ = self.run_main(self.folder, self.dir / 'missing.RAF')
        self.assertIsInstance(status, str)
        self.assertIn(f'{self.folder / "BAD.RAF"}: This is not a supported', status)
        self.assertIn('File missing.RAF not found.', status)
        self.assertEqual(self.names(), self.images('A', 'B'))

    def test_existing_output_only_stops_its_own_file(self):
        (self.work / 'A-Image-2-EV-3.RAF').write_bytes(b'keep me')
        status, _ = self.run_main(self.folder)
        self.assertIsInstance(status, str)
        self.assertIn('--force', status)
        self.assertEqual((self.work / 'A-Image-2-EV-3.RAF').read_bytes(), b'keep me')
        self.assertEqual(self.names(), sorted(self.images('B') + ['A-Image-2-EV-3.RAF']))  # nothing of A is written

    def test_two_inputs_with_the_same_name(self):
        other = self.dir / 'other'
        other.mkdir()
        (other / 'A.RAF').write_bytes(build_mraw())
        status, _ = self.run_main(self.folder / 'A.RAF', other / 'A.RAF', '--force')
        self.assertIsInstance(status, str)
        self.assertIn(f'{other / "A.RAF"}: ', status)
        self.assertIn('another input', status)
        self.assertEqual(self.names(), self.images('A'))

    def test_never_overwrites_any_input_file(self):
        # A.RAF would write A-Image-1-EV+0.RAF, which is also one of the inputs
        (self.folder / 'A-Image-1-EV+0.RAF').write_bytes(build_single_raf())
        before = (self.folder / 'A-Image-1-EV+0.RAF').read_bytes()
        status, _ = self.run_main(self.folder / 'A.RAF', self.folder / 'A-Image-1-EV+0.RAF', '-o', self.folder, '--force')
        self.assertIn('input file', status)
        self.assertEqual((self.folder / 'A-Image-1-EV+0.RAF').read_bytes(), before)

    def test_exit_status_after_a_failure(self):
        (self.folder / 'BAD.RAF').write_bytes(b'\xff' * 300)
        result = ModuleEntryPointTests.run_module(self, str(self.folder), '-o', str(self.work))
        self.assertEqual(result.returncode, 1)
        self.assertIn('BAD.RAF', result.stderr)
        self.assertEqual(self.names(), self.images('A', 'B'))


class ExpandInputsTests(CliTestCase):
    def test_gives_each_file_once_and_a_message_for_what_is_missing(self):
        files, errors = expand_inputs([str(self.mraw), str(self.dir / 'missing.RAF'), str(self.mraw)])
        self.assertEqual(files, [self.mraw])
        self.assertEqual(errors, ['File missing.RAF not found.'])


class PlannedOutputsTests(unittest.TestCase):
    def planned(self, data, *args):
        options = parse_args(['IMG_0001.RAF', '-o', 'out', *args])
        raf = RAF(data)
        return planned_outputs(options, pathlib.Path('IMG_0001.RAF'), raf, split_images(raf, 'IMG_0001'))

    def test_one_output_for_each_image(self):
        self.assertEqual(
            [output.path for output in self.planned(build_mraw())],
            [pathlib.Path('out', f'IMG_0001-Image-{label}.RAF') for label in IMAGE_LABELS],
        )

    def test_extract_jpeg_adds_the_preview(self):
        preview = self.planned(build_mraw(), '--extract-jpeg')[-1]
        self.assertEqual(preview.path, pathlib.Path('out', 'IMG_0001.JPG'))
        size = f'{len(preview.data) / 1000:,.1f} kB'
        self.assertEqual(preview.summary, f'Size {size} : 1/150 sec at f/2.2, ISO 125 (+0)')

    def test_nothing_for_a_file_that_is_not_multiple_raw(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(self.planned(build_single_raf(), '--extract-jpeg'), [])
        self.assertEqual(out.getvalue(), '')  # planning prints nothing


class ModuleEntryPointTests(unittest.TestCase):
    def run_module(self, *args):
        env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE='1')
        return subprocess.run([sys.executable, '-m', 'split_fuji_mraw', *args],
                              env=env, capture_output=True, text=True)

    def test_run_as_module(self):
        result = self.run_module('--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        for option in ('PATH', '--output-dir', '--force', '--extract-jpeg', '--dry-run', '--info', '--verbose', '--version', 'Examples:'):
            self.assertIn(option, result.stdout)
        self.assertIn('usage: split-fuji-mraw', result.stdout)

    def test_version(self):
        result = self.run_module('--version')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith('split-fuji-mraw '), result.stdout)

    def test_no_arguments_shows_the_full_help(self):
        result = self.run_module()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, '')
        for text in ('usage: split-fuji-mraw', '--output-dir', 'Examples:'):
            self.assertIn(text, result.stderr)

    def test_usage_errors_show_the_full_help_and_then_the_error(self):
        for args, message in ((('-o', 'out'), 'the following arguments are required: PATH'),
                              (('--forse', 'x.RAF'), 'unrecognized arguments: --forse')):
            with self.subTest(args=args):
                result = self.run_module(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn('--output-dir', result.stderr)
                self.assertIn('Examples:', result.stderr)
                self.assertTrue(result.stderr.rstrip().endswith(message), result.stderr)

    def test_verbose_needs_info(self):
        result = self.run_module('x.RAF', '-v')
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.rstrip().endswith('-v needs --info'), result.stderr)

    def test_info_does_not_go_with_dry_run(self):
        result = self.run_module('x.RAF', '--info', '--dry-run')
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.rstrip().endswith('--info and --dry-run cannot be used together'), result.stderr)

    def test_exit_status_on_error(self):
        result = self.run_module('does-not-exist.RAF')
        self.assertEqual(result.returncode, 1)
        self.assertIn('does-not-exist.RAF not found', result.stderr)


if __name__ == '__main__':
    unittest.main()

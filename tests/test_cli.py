"""What the command line promises: the exit status, what is printed, and what the options pass on.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amendiff import __version__, cli, pipeline
from amendiff.reader import Failure


def call(*args: str, result: object = None) -> tuple[int, str, str, mock.Mock]:
    """The status, the two outputs, and the call of run(), which gives `result` or raises it."""
    out, err = io.StringIO(), io.StringIO()
    done = {'side_effect': result} if isinstance(result, BaseException) else {'return_value': result}
    with mock.patch.object(cli, 'run', **done) as run, mock.patch.object(cli, 'fetch', side_effect=lambda name, to: Path(name)), \
            mock.patch.object(sys, 'argv', ['amendiff', *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = cli.main()
        except SystemExit as e:
            status = int(e.code or 0)
    return status, out.getvalue(), err.getvalue(), run


def result(**changed: object) -> SimpleNamespace:
    return SimpleNamespace(**({'marks': [1, 2], 'unmarked': 0, 'faults': [], 'pages': [], 'errors': []} | changed))


class CommandLine(unittest.TestCase):
    def test_the_status_tells_what_became_of_the_marked_file(self) -> None:
        for name, given, status, out, err in (
            ('a file that compiles', result(), 0, '2 marks\n', ''),
            ('a fault is no error', result(faults=['a word'], pages=['off the page']), 0, 'to check by eye: a word\nto check by eye: off the page\n', ''),
            ('changes without a mark', result(unmarked=3), 0, '3 changes without a mark are in changes.md', ''),
            ('an error is left', result(errors=[('marked.tex', 7, 'Missing $ inserted.')]), 1, '2 marks\n', 'Missing $ inserted.'),
            ('the input cannot be worked on', Failure('new.tex has no \\begin{document}'), 2, '', 'amendiff: new.tex has no \\begin{document}\n'),
            ('it was stopped', KeyboardInterrupt(), 130, '', 'amendiff: stopped\n'),
        ):
            with self.subTest(name):
                got = call('old.tex', 'new.tex', result=given)
                self.assertEqual(got[0], status)
                self.assertIn(out, got[1])
                self.assertIn(err, got[2])
                self.assertEqual(bool(got[2]), bool(err))

    def test_every_option_reaches_the_run(self) -> None:
        plain = {'style': 'line', 'deletions': True, 'engine': None, 'colours': None, 'bbl': None, 'source_changes': False, 'with_list': True}
        for args, changed in ((['--shade'], {'style': 'shade'}), (['--only-new'], {'deletions': False}), (['--engine', 'xelatex'], {'engine': 'xelatex'}),
                              (['--source-changes'], {'source_changes': True}), (['--no-list'], {'with_list': False}), (['--bbl', 'out/b.bbl'], {'bbl': Path('out/b.bbl')}),
                              (['--colors', '#274762,a56b7A'], {'colours': ((39, 71, 98), (165, 107, 122))}), ([], {})):
            with self.subTest(args):
                run = call('a.tex', 'b.tex', '-o', 'there', *args, result=result())[3]
                run.assert_called_once_with(Path('a.tex'), Path('b.tex'), Path('there'), **(plain | changed), tell=mock.ANY)

    def test_without_a_folder_the_results_go_into_one_of_their_own(self) -> None:
        # In the current folder they could replace a CHANGES.md of the user, where the case of a name does not count.
        self.assertEqual(call('a.tex', 'b.tex', result=result())[3].call_args.args[2], Path('amendiff-out'))

    def test_what_begins_is_told_on_a_terminal_only(self) -> None:
        for terminal in (True, False):
            err = io.StringIO()
            with (self.subTest(terminal), mock.patch.object(sys, 'argv', ['amendiff', 'a.tex', 'b.tex']), mock.patch.object(err, 'isatty', lambda terminal=terminal: terminal),
                  mock.patch('amendiff.cli.run', side_effect=lambda *a, **how: how['tell']('comparing them') or result()), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err)):
                self.assertEqual(cli.main(), 0)
                self.assertEqual(err.getvalue(), f'   0 s  comparing them\n   0 s  wrote {Path("amendiff-out/marked.pdf")}\n' if terminal else '')

    def test_a_wrong_call_ends_before_any_work(self) -> None:
        for args in (['old.tex'], ['old.tex', 'new.tex', '--engine', 'tex'], ['old.tex', 'new.tex', '--unknown'], ['old.tex', 'new.tex', '--no-list', '--source-changes'],
                     ['old.tex', 'new.tex', '--colors', '274762'], ['old.tex', 'new.tex', '--colors', 'blue,red'], ['old.tex', 'new.tex', '--colors', 'a56b7a,A56B7A']):
            with self.subTest(args):
                status, _, err, run = call(*args)
                self.assertEqual((status, run.called), (2, False))
                self.assertIn('usage: amendiff', err)
        self.assertEqual(call('--version')[:2], (0, f'amendiff {__version__}\n'))

    def test_a_file_that_is_missing_is_told_in_a_sentence(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(sys, 'argv', ['amendiff', f'{t}/old.tex', f'{t}/new.tex', '-o', t]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(), 2)
        self.assertRegex(err.getvalue(), r'^amendiff: .*old\.tex.*\n$')

    def test_a_document_without_a_pdf_or_an_aux_file_is_told_in_a_sentence(self) -> None:
        # Neither ends in a traceback.
        text = '\\documentclass{article}%s\\begin{document}A walk.\\end{document}\n'
        for setting, missing in (('\\pdfoutput=0 ', 'no PDF'), ('\\nofiles', 'no .aux file')):
            with self.subTest(missing), tempfile.TemporaryDirectory() as t, mock.patch.object(sys, 'argv', ['amendiff', f'{t}/old.tex', f'{t}/new.tex', '-o', f'{t}/out']):
                (Path(t) / 'old.tex').write_text(text % '', encoding='utf-8')
                (Path(t) / 'new.tex').write_text(text % setting, encoding='utf-8')
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(cli.main(), 2)
                self.assertRegex(err.getvalue(), rf'^amendiff: .*new\.tex: the new version does not compile by itself with pdflatex: {missing}\n$')

    def test_a_message_can_quote_what_the_output_cannot_print(self) -> None:
        # A pipe on Windows has an encoding with few characters. The message must not end the command after all its work.
        out = io.TextIOWrapper(io.BytesIO(), encoding='cp1252')
        with mock.patch.object(cli, 'run', return_value=result(faults=['\u6cb3 is not marked'])), mock.patch.object(cli, 'fetch', side_effect=lambda name, to: Path(name)), \
                mock.patch.object(sys, 'argv', ['amendiff', 'a', 'b']), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(), 0)
        out.seek(0)
        self.assertIn('\\u6cb3 is not marked', out.read())

    def test_a_place_that_cannot_take_the_results_is_told_before_any_work(self) -> None:
        # It is told before any run of TeX.
        with tempfile.TemporaryDirectory() as t, mock.patch.object(pipeline, 'mark', side_effect=AssertionError('the work began')):
            (Path(t) / 'taken').write_text('', encoding='utf-8')
            for out in ('taken', 'taken/below'):
                with self.subTest(out), mock.patch.object(sys, 'argv', ['amendiff', 'old.tex', 'new.tex', '-o', f'{t}/{out}']):
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err):
                        self.assertEqual(cli.main(), 2)
                    self.assertRegex(err.getvalue(), rf'^amendiff: .*{out.replace("/", "[/\\\\]")}: the results cannot be written there, since .*taken is a file\n$')


if __name__ == '__main__':
    unittest.main()

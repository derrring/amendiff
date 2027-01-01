"""Mark the changes between two versions of a LaTeX document in a PDF, and list them.

    amendiff old.tex new.tex [-o DIR] [--only-new] [--no-list] [--shade] [--colors ADDED,DELETED] [--source-changes]
    amendiff HEAD~3:paper.tex paper.tex

A version is a file, or a revision in git and a file in it, written REVISION:PATH.

Writes marked.pdf, marked.tex and changes.md into a folder of their own. The new version has to compile without errors by itself. The words of the
result are compared with those of the two versions, and a difference is printed as something to check by eye.

Exit status: 0 when the marked file compiled, 1 when an error is left in it (what TeX made of it is still written), and
2 when the input could not be worked on.
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import tempfile
import time
from pathlib import Path

from . import __version__
from .git import fetch
from .marks import Colour
from .pipeline import run
from .reader import Failure
from .tex import ENGINES


def colours(text: str) -> tuple[Colour, Colour]:
    if not (m := re.fullmatch(r'#?([0-9a-fA-F]{6}),#?([0-9a-fA-F]{6})', text)):
        raise argparse.ArgumentTypeError(f'{text}: two colors of six hexadecimal digits are wanted, as in 2660A4,B03A48')
    added, deleted = (tuple(bytes.fromhex(x)) for x in m.groups())
    if added == deleted:
        raise argparse.ArgumentTypeError(f'{text}: the two colors have to differ, since the pages are read back by them')
    return added, deleted


def main() -> int:
    parser = argparse.ArgumentParser(prog='amendiff', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--version', action='version', version=f'amendiff {__version__}')
    parser.add_argument('old', help='the main file of the old version')
    parser.add_argument('new', help='the main file of the new version')
    parser.add_argument('-o', '--output', type=Path, default=Path('amendiff-out'), metavar='DIR', help='the folder for the results, %(default)s without this option; results of an earlier run in it are replaced')
    parser.add_argument('--only-new', action='store_true', help='mark what is new and leave out what was deleted')
    parser.add_argument('--engine', choices=ENGINES, help='the TeX to run; without it, the one that the document is written for')
    parser.add_argument('--shade', action='store_true', help='put changed displayed formulas on a pale background')
    parser.add_argument('--colors', type=colours, metavar='ADDED,DELETED', help='the colors of the marks, as in 2660A4,B03A48, which are the usual ones')
    parser.add_argument('--bbl', type=Path, metavar='FILE', help='the bibliography of the new version, when it is not the .bbl file beside it')
    end = parser.add_mutually_exclusive_group()
    end.add_argument('--no-list', action='store_true', help='end the PDF with the last page of the document; the list of changes is in changes.md only')
    end.add_argument('--source-changes', action='store_true', help='end the PDF with the other changes too, as LaTeX source: those that the text does not mark, and the lines that changed in code or pictures')
    a = parser.parse_args()
    if isinstance(sys.stdout, io.TextIOWrapper):  # a pipe or a file on Windows takes few letters, and a message can quote any
        sys.stdout.reconfigure(errors='backslashreplace')
    started = time.monotonic()

    def tell(what: str) -> None:
        """What begins now, for someone who waits: a long document takes minutes. A program that reads the output does not get it."""
        if sys.stderr.isatty():
            print(f'{time.monotonic() - started:4.0f} s  {what}', file=sys.stderr)

    try:
        with tempfile.TemporaryDirectory() as t:
            old, new = fetch(a.old, Path(t) / 'old'), fetch(a.new, Path(t) / 'new')
            r = run(old, new, a.output, style='shade' if a.shade else 'line', deletions=not a.only_new, engine=a.engine, colours=a.colors, bbl=a.bbl, source_changes=a.source_changes, with_list=not a.no_list, tell=tell)
    except Failure as e:
        print(f'amendiff: {e}', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('amendiff: stopped', file=sys.stderr)
        return 130
    if not r.errors:
        tell(f'wrote {a.output / "marked.pdf"}')
    hint = '' if a.source_changes or a.no_list else ' (--source-changes puts them into the PDF)'
    print(f'{len(r.marks)} marks' + (f'; {r.unmarked} changes without a mark are in changes.md{hint}' if r.unmarked and not r.errors else ''))
    for x in r.faults + r.pages:
        print(f'to check by eye: {x}')
    if r.errors:
        print(f'amendiff: the marked file has an error: {r.errors[0][2]}', file=sys.stderr)
        return 1
    return 0

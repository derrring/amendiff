"""Mark the changes between two versions of a LaTeX document in a PDF, and list them.

    amentex old.tex new.tex [-o DIR] [--only-new] [--shade] [--source-changes]
    amentex HEAD~3:paper.tex paper.tex

A version is a file, or a revision in git and a file in it, written REVISION:PATH.

Writes marked.pdf, marked.tex and changes.md. The new version has to compile without errors by itself. The words of the
result are compared with those of the two versions, and a difference is printed as something to check by eye.

Exit status: 0 when the marked file compiled, 1 when an error is left in it (what TeX made of it is still written), and
2 when the input could not be worked on.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from . import __version__
from .git import fetch
from .pipeline import run
from .reader import Failure
from .tex import ENGINES


def main() -> int:
    parser = argparse.ArgumentParser(prog='amentex', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--version', action='version', version=f'amentex {__version__}')
    parser.add_argument('old')
    parser.add_argument('new')
    parser.add_argument('-o', '--output', type=Path, default=Path('.'), metavar='DIR')
    parser.add_argument('--only-new', action='store_true', help='mark what is new and leave out what was deleted')
    parser.add_argument('--engine', choices=ENGINES, help='the TeX to run; without it, the one that the document is written for')
    parser.add_argument('--shade', action='store_true', help='put changed displayed formulas on a pale background')
    parser.add_argument('--source-changes', action='store_true', help='end the PDF with the other changes too, as LaTeX source: those that the text does not mark, and the lines that changed in code or pictures')
    a = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as t:
            old, new = fetch(a.old, Path(t) / 'old'), fetch(a.new, Path(t) / 'new')
            r = run(old, new, a.output, style='shade' if a.shade else 'line', deletions=not a.only_new, engine=a.engine, source_changes=a.source_changes)
    except Failure as e:
        print(f'amentex: {e}', file=sys.stderr)
        return 2
    hint = '' if a.source_changes else ' (--source-changes puts them into the PDF)'
    print(f'{len(r.marks)} marks' + (f'; {r.unmarked} changes without a mark are in changes.md{hint}' if r.unmarked else ''))
    for x in r.faults + r.pages:
        print(f'to check by eye: {x}')
    if r.errors:
        print(f'amentex: the marked file has an error: {r.errors[0][2]}', file=sys.stderr)
        return 1
    return 0

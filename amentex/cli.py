"""Mark the changes between two LaTeX files in a PDF, and list them.

    python3 -m amentex old.tex new.tex [-o DIR] [--only-new] [--shade]

Writes marked.pdf, marked.tex and changes.md. The new version has to compile without errors by itself.
"""
from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

from .engine import compare
from .repair import Repair
from .report import finish
from .tex import flatten, latex, old_aux, undefined


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path)
    parser.add_argument('-o', '--output', type=Path, default=Path('.'), metavar='DIR')
    parser.add_argument('--only-new', action='store_true', help='mark what is new and leave out what was deleted')
    parser.add_argument('--shade', action='store_true', help='put changed displayed formulas on a pale background')
    a = parser.parse_args()
    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / 'work'
        shutil.copytree(a.new.resolve().parent, d)
        flatten(a.old.resolve(), d / 'old.tex')
        flatten(a.new.resolve(), d / 'new.tex')
        shutil.copy(d / 'new.tex', d / 'clean.tex')
        bbl, old_bbl = ((p if p.exists() else None) for p in (a.new.with_suffix('.bbl'), a.old.with_suffix('.bbl')))
        if bbl:
            shutil.copy(bbl, d / 'clean.bbl')
        for _ in range(2):
            if found := latex(d, 'clean'):
                raise SystemExit(f'the new version does not compile: {found[0][:3]}')
        old, new = ((d / f).read_text(errors='surrogateescape') for f in ('old.tex', 'new.tex'))
        marks, missing, extra = compare(old, new, 'shade' if a.shade else 'line', old_aux(d, old_bbl, a.old.resolve().parent), not a.only_new, undefined(d, old, new))
        Repair(d, new, marks, extra, bbl).run()
        found = finish(d, new, marks, missing, extra)
        a.output.mkdir(parents=True, exist_ok=True)
        for f in ('marked.pdf', 'marked.tex', 'changes.md'):
            if (d / f).exists():
                shutil.copy(d / f, a.output / f)
    lost = len(missing) + sum(not e.shown for e in marks)
    print(f'{len(marks)} marks, {lost} changes listed without a mark' + (f'; the marked file has an error: {found[0][:3]}' if found else ''))

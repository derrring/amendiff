"""The whole way to a PDF, on made-up papers. Needs pdflatex, latexpand and mutool; skipped without them.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

import made  # noqa: E402
from amentex import engine, pipeline, repair  # noqa: E402
from amentex.check import source_kept  # noqa: E402

TOOLS = all(shutil.which(x) for x in ('pdflatex', 'latexpand', 'mutool'))


def poisoned(d: Path, seed: int) -> tuple[pipeline.Result, engine.Edit]:
    """A made-up paper compared in d/work, with one added passage whose mark cannot compile at any level."""
    for name, source in zip(('old.tex', 'new.tex'), made.Paper(random.Random(seed)).write()):
        (d / name).write_text(source)
    r = pipeline.prepare(d / 'old.tex', d / 'new.tex', d / 'work')
    victim = next(e for e in r.marks if e.kind == 'add')
    at, *levels = victim.pieces[0]
    victim.pieces[0] = (at, *('\\TCcannotcompile ' + x for x in levels))
    return r, victim


@unittest.skipUnless(TOOLS, 'needs pdflatex, latexpand and mutool')
class Build(unittest.TestCase):
    def test_planted_changes_are_printed_in_the_colour_of_their_mark(self) -> None:
        for seed in (1, 2, 3):
            planted, shown, wrong, _, _ = made.check(seed)
            self.assertEqual((shown, wrong), (planted, []), f'seed {seed}')

    def test_without_rounds_the_edit_at_the_error_goes_out_and_the_others_stay(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 0):
            r, victim = poisoned(Path(t), 4)
            pipeline.build(r)
            self.assertEqual(r.errors, [])
            self.assertFalse(victim.shown)
            self.assertGreater(sum(e.shown for e in r.marks), len(r.marks) // 2)

    def test_with_no_edit_to_blame_every_edit_goes_out_and_is_listed(self) -> None:
        # The worst case: the file that is left is the new source, the definitions of the marks, and the list.
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 0), mock.patch.object(repair, 'blame', lambda *a, **k: None):
            r, _ = poisoned(Path(t), 4)
            pipeline.build(r)
            self.assertEqual(r.errors, [])
            self.assertTrue((r.tex.d / 'marked.pdf').exists())
            self.assertFalse([e for e in r.marks if e.shown])
            self.assertTrue(source_kept(r.new, r.marks, r.extra))
            listed = (r.tex.d / 'changes.md').read_text().partition('## Not marked in the PDF')[2]
            self.assertGreaterEqual(listed.count('\n- '), len(r.marks))


if __name__ == '__main__':
    unittest.main()

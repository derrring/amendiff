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
from amentex import engine, repair, tex  # noqa: E402
from amentex.check import source_kept  # noqa: E402
from amentex.report import finish  # noqa: E402

TOOLS = all(shutil.which(x) for x in ('pdflatex', 'latexpand', 'mutool'))


def poisoned(d: Path, seed: int) -> tuple[str, list[engine.Edit], list[engine.Missing], str, engine.Edit]:
    """A made-up paper ready in d, with one added passage whose mark cannot compile at any level."""
    old, new = made.Paper(random.Random(seed)).write()
    for name, source in (('old.tex', old), ('new.tex', new), ('clean.tex', new)):
        (d / name).write_text(source)
    for _ in range(2):
        assert not tex.latex(d, 'clean'), 'the made-up paper does not compile'
    marks, missing, extra = engine.compare(old, new, old_aux=tex.old_aux(d, None), undefined=tex.undefined(d, old, new))
    victim = next(e for e in marks if e.kind == 'add')
    at, *levels = victim.pieces[0]
    victim.pieces[0] = (at, *('\\TCcannotcompile ' + x for x in levels))
    return new, marks, missing, extra, victim


@unittest.skipUnless(TOOLS, 'needs pdflatex, latexpand and mutool')
class Build(unittest.TestCase):
    def test_planted_changes_are_printed_in_the_colour_of_their_mark(self) -> None:
        for seed in (1, 2, 3):
            planted, shown, wrong, _, _ = made.check(seed)
            self.assertEqual((shown, wrong), (planted, []), f'seed {seed}')

    def test_without_rounds_the_edit_at_the_error_goes_out_and_the_others_stay(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 0):
            d = Path(t)
            new, marks, missing, extra, victim = poisoned(d, 4)
            repair.Repair(d, new, marks, extra, None).run()
            self.assertEqual(finish(d, new, marks, missing, extra), [])
            self.assertFalse(victim.shown)
            self.assertGreater(sum(e.shown for e in marks), len(marks) // 2)

    def test_with_no_edit_to_blame_every_edit_goes_out_and_is_listed(self) -> None:
        # The worst case: the file that is left is the new source, the definitions of the marks, and the list.
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 0), mock.patch.object(repair, 'blame', lambda *a, **k: None):
            d = Path(t)
            new, marks, missing, extra, _ = poisoned(d, 4)
            repair.Repair(d, new, marks, extra, None).run()
            self.assertEqual(finish(d, new, marks, missing, extra), [])
            self.assertTrue((d / 'marked.pdf').exists())
            self.assertFalse([e for e in marks if e.shown])
            self.assertTrue(source_kept(new, marks, extra))
            listed = (d / 'changes.md').read_text().partition('## Not marked in the PDF')[2]
            self.assertGreaterEqual(listed.count('\n- '), len(marks))


if __name__ == '__main__':
    unittest.main()

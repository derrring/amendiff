"""The whole way to a PDF, on made-up papers. Needs pdflatex, latexpand and mutool; skipped without them.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

import made

from amentex import engine, pipeline, repair
from amentex.check import source_kept
from amentex.tex import ENGINES, overfull

TOOLS = all(shutil.which(x) for x in ('pdflatex', 'latexpand', 'mutool'))


def poisoned(d: Path, seed: int) -> tuple[pipeline.Result, engine.Edit]:
    """A made-up paper compared in d/work, with one added passage whose mark cannot compile at any level."""
    for name, source in zip(('old.tex', 'new.tex'), made.Paper(random.Random(seed)).write()):
        (d / name).write_text(source)
    r = pipeline.prepare(d / 'old.tex', d / 'new.tex', d / 'work')
    victim = next(e for e in r.marks if e.kind == 'add')
    at, levels = victim.pieces[0]
    victim.pieces[0] = engine.Piece(at, tuple('\\TCcannotcompile ' + x for x in levels))
    return r, victim


@unittest.skipUnless(TOOLS, 'needs pdflatex, latexpand and mutool')
class Build(unittest.TestCase):
    def test_planted_changes_are_printed_in_the_colour_of_their_mark(self) -> None:
        for seed in (1, 2, 3):
            planted, shown, wrong, _, _ = made.check(seed)
            self.assertEqual((shown, wrong), (planted, []), f'seed {seed}')

    def test_every_engine_gives_the_same_marks(self) -> None:
        for name in ENGINES:
            if shutil.which(name):
                planted, shown, wrong, _, _ = made.check(5, name)
                self.assertEqual((shown, wrong), (planted, []), name)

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

    @unittest.skipUnless(subprocess.run(['kpsewhich', 'CJKutf8.sty', 'CJKulem.sty', 'gbsnu4e.tfm'], capture_output=True, check=False).stdout.count(b'\n') == 3, 'needs CJKutf8 and its fonts')
    def test_a_marked_passage_without_blanks_stays_on_the_page(self) -> None:
        # ulem breaks lines at blanks only: a long passage of Chinese ran off the page, and what stood there was lost
        # without an error (made-up document, 2026-12-27).
        old = ('\\documentclass{article}\n\\usepackage{CJKutf8}\n\\begin{document}\n\\begin{CJK}{UTF8}{gbsn}\n'
               '本文研究一类方程的数值方法我们首先回顾连续问题的基本性质然后给出一种有限差分格式这一格式保持质量守恒。\n\\end{CJK}\n\\end{document}\n')
        new = old.replace('守恒', '守恒' + '而不需要额外的修正步骤这在以往的工作中往往是必须的' * 2)
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'old.tex').write_text(old)
            (d / 'new.tex').write_text(new)
            r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work')
            self.assertEqual(r.errors, [])
            self.assertEqual(overfull(r.tex.d / 'marked.log'), [])
            self.assertEqual((len(r.marks), r.unmarked), (1, 0))

    def test_the_list_gives_the_page_of_a_table_in_an_argument_and_none_in_the_title(self) -> None:
        # TeX records no page for a line that a command takes as its argument, such as a table inside
        # \\resizebox{...}{!}{...}: it is set where the argument ends. The list said "title" for a change in such a
        # line, in 198 of the 12101 entries of the 51 evaluated papers (2026-12-27). In the title block "title" is
        # right, and a line there got a page whenever \\maketitle stood close below it.
        rows = ''.join(f'row {n} & stays \\\\\n' for n in range(30))
        old = ('\\documentclass{article}\n\\usepackage{graphicx}\n\\title{A title}\n\\author{An author of this note}\n\\begin{document}\n\\maketitle\n'
               'The first page.\n\\newpage\nThe second page.\n\n\\resizebox{!}{3cm}{%\n\\begin{tabular}{ll}\nfirst & the old value of this cell \\\\\n' + rows + '\\end{tabular}}\n\\end{document}\n')
        new = old.replace('the old value', 'the new value').replace('An author', 'Another author')
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'old.tex').write_text(old)
            (d / 'new.tex').write_text(new)
            r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work')
            listed = (r.tex.d / 'changes.md').read_text().splitlines()
        self.assertEqual(r.errors, [])
        self.assertEqual(listed[2:4], ['- title: "An" changed to "Another"', '- p. 2: "old" changed to "new"'])


if __name__ == '__main__':
    unittest.main()

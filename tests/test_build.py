"""The whole way to a PDF, on made-up papers. Needs pdflatex, latexpand and mutool; skipped without them.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Unpack
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

import made

from amentex import engine, pipeline, repair
from amentex.check import source_kept
from amentex.tex import ENGINES, labels, overfull

TOOLS = all(shutil.which(x) for x in ('pdflatex', 'latexpand', 'mutool'))
FONT = 'HaranoAjiMincho-Regular.otf'


def poisoned(d: Path, seed: int, step: int) -> tuple[pipeline.Result, list[engine.Edit]]:
    """A made-up paper compared in d/work, with every step-th mark one that cannot compile at any level."""
    for name, source in zip(('old.tex', 'new.tex'), made.Paper(random.Random(seed)).write()):
        (d / name).write_text(source)
    r = pipeline.prepare(d / 'old.tex', d / 'new.tex', d / 'work')
    victims = r.marks[::step]
    for e in victims:
        at, levels = e.pieces[0]
        e.pieces[0] = engine.Piece(at, tuple('\\TCcannotcompile ' + x for x in levels))
    return r, victims


def marked(d: Path, old: str, new: str, **how: Unpack[pipeline.How]) -> pipeline.Result:
    (d / 'old.tex').write_text(old)
    (d / 'new.tex').write_text(new)
    return pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', **how)


@unittest.skipUnless(TOOLS, 'needs pdflatex, latexpand and mutool')
class Build(unittest.TestCase):
    def test_planted_changes_are_printed_in_the_colour_of_their_mark(self) -> None:
        for seed in (1, 2, 3):
            planted, shown, wrong, _, _ = made.check(seed)
            self.assertEqual((shown, wrong), (planted, []), f'seed {seed}')

    def test_the_example_of_the_readme(self) -> None:
        examples = Path(__file__).resolve().parents[1] / 'examples'
        with tempfile.TemporaryDirectory() as t:
            r = pipeline.mark(examples / 'old.tex', examples / 'new.tex', Path(t) / 'work')
            listed = (r.tex.d / 'changes.md').read_text()
            self.assertEqual((r.errors, r.unmarked), ([], 0))
            self.assertEqual(labels(r.tex.d / 'marked.aux'), {'sum': '1', 'main': '1'})
            self.assertIn('formula (1): added "$= 1 + 4 + \\dots + n^2$"', listed)
            self.assertIn('deleted "The bound (2) suggests', listed)  # the number that the deleted formula had

    def test_the_list_has_a_bookmark_and_no_line_in_the_contents(self) -> None:
        old = ('\\documentclass{article}\n\\usepackage{hyperref}\n\\begin{document}\n\\tableofcontents\n\\part{One}\n\\section{First}\nThe old text.\n'
               '\\subsection{Second}\nMore text.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('old', 'new'))
            shown = subprocess.run(['mutool', 'show', r.tex.d / 'marked.pdf', 'outline'], capture_output=True, text=True, check=True).stdout.splitlines()
            self.assertEqual([(x.count('\t'), x.split('"')[1]) for x in shown], [(2, 'I One'), (3, 'First'), (4, 'Second'), (2, 'Changes')])
            self.assertNotIn('Changes', (r.tex.d / 'marked.toc').read_text())

    def test_every_engine_gives_the_same_marks(self) -> None:
        levels = {}
        for name in ENGINES:
            if shutil.which(name):
                planted, shown, wrong, _, _ = made.check(5, name)
                self.assertEqual((shown, wrong), (planted, []), name)
                # A mark that an engine cannot print is lowered to plain colour, which the colours do not show.
                old, new = made.Paper(random.Random(5)).write()
                with tempfile.TemporaryDirectory() as t:
                    levels[name] = [e.level for e in marked(Path(t), old, new, engine=name).marks]
        for name, reached in levels.items():
            self.assertEqual(reached, levels['pdflatex'], name)

    def test_a_missing_bibliography_is_built(self) -> None:
        # Without it every citation is a question mark in the PDF, and the marked file compiles all the same.
        old = '\\documentclass{article}\n\\begin{document}\nAn old text on balls \\cite{abel}.\n\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / 'refs.bib').write_text('@misc{abel, author = {N. Abel}, title = {On balls}, year = 2001}\n')
            r = marked(Path(t), old, old.replace('old', 'new'))
            self.assertNotIn('undefined', (r.tex.d / 'marked.log').read_text(errors='replace'))

    @unittest.skipUnless(shutil.which('gs'), 'needs Ghostscript')
    def test_eps_pictures_are_converted_in_the_work_folder(self) -> None:
        # pdfTeX calls a program for them, which writes beside the picture by default. Two pictures of one name must not
        # become one, and a setting in the document must not lead the program back.
        eps = '%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 {0} {0}\n0 0 moveto {0} {0} lineto stroke\nshowpage\n%%EOF\n'
        # A document that loads graphicx alone has none of what epstopdf reads its options with.
        for name, package in (('pdflatex', ''), ('pdflatex', '\\usepackage[outdir=./]{epstopdf}\n'), ('lualatex', ''), ('lualatex', '\\usepackage[outdir=./]{epstopdf}\n')):
            if not shutil.which(name):
                continue
            old = (f'\\documentclass{{article}}\n\\usepackage{{graphicx}}\n{package}\\begin{{document}}\nAn old text. \\includegraphics{{a/line}}\n'
                   '\\includegraphics{b/line.eps}\n\\end{document}\n')
            with self.subTest(name, package=package), tempfile.TemporaryDirectory() as t:
                for folder, size in (('a', '30'), ('b', '60')):
                    (Path(t) / folder).mkdir()
                    (Path(t) / folder / 'line.eps').write_text(eps.replace('{0}', size))
                r = marked(Path(t), old, old.replace('old', 'new'), engine=name)
                self.assertEqual(r.errors, [])
                self.assertEqual(sorted(str(p.relative_to(t)) for p in Path(t).rglob('*') if 'work' not in p.parts), ['a', 'a/line.eps', 'b', 'b/line.eps', 'new.tex', 'old.tex'])
                self.assertEqual(len(list(r.tex.d.glob('line-*.pdf'))), 2)

    def test_packages_that_ask_the_shell_or_load_graphics_alone(self) -> None:
        # Each of them compiles by itself. The first two read the answer of kpsewhich, and the third loads no keyval
        # (found by the review of 2026-12-27).
        for start in ('\\documentclass{tufte-handout}\n', '\\documentclass{article}\n\\usepackage[automake]{glossaries}\n\\makeglossaries\n', '\\documentclass{article}\n\\usepackage{lscape}\n'):
            old = start + '\\begin{document}\nAn old text.\n\\end{document}\n'
            with self.subTest(start), tempfile.TemporaryDirectory() as t:
                self.assertEqual(marked(Path(t), old, old.replace('old', 'new')).errors, [])

    def test_the_colour_of_added_code_ends_with_the_code(self) -> None:
        # The end of the mark stood in the line of \\end{...}, where these packages drop it or stop (review of 2026-12-27).
        for start, name in (('\\usepackage{verbatim}', 'verbatim'), ('\\usepackage{fancyvrb}', 'Verbatim'), ('\\usepackage{listings}', 'lstlisting'),
                            ('\\usepackage{tcolorbox}\\tcbuselibrary{listings}\\newtcblisting{own-code}{}', 'own-code'),
                            ('\\usepackage{tcolorbox}\\tcbuselibrary{documentation}', 'dispExample')):
            old = f'\\documentclass{{article}}\n{start}\n\\begin{{document}}\nBefore.\n\\begin{{{name}}}\nolder\n\\end{{{name}}}\nAfter.\n\\end{{document}}\n'
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), old, old.replace('older', 'newer'))
                self.assertEqual((r.errors, [x.kind for x in r.missing]), ([], ['del']))
                seen = made.coloured(r.tex.d / 'marked.pdf')
                self.assertIn('newer', ''.join(text for colour, text in seen if colour == made.ADD))
                self.assertIn('After.', ''.join(text for colour, text in seen if colour == '#000000'))

    def test_the_search_paths_of_the_user_hold(self) -> None:
        # Without its package the document does not compile, and without the other two files its citation is a question
        # mark. The style is the smallest that writes a bibliography.
        old = ('\\documentclass{article}\n\\usepackage{elsewhere}\n\\begin{document}\nAn old text \\cite{abel}.\n\\bibliographystyle{elsewhere}\n'
               '\\bibliography{elsewhere}\n\\end{document}\n')
        style = ('ENTRY{title}{}{} FUNCTION{misc}{"\\bibitem{" cite$ * "} " * title * write$ newline$} READ\n'
                 'FUNCTION{all}{"\\begin{thebibliography}{9}" write$ newline$} EXECUTE{all} ITERATE{call.type$}\n'
                 'FUNCTION{end}{"\\end{thebibliography}" write$ newline$} EXECUTE{end}\n')
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as x, mock.patch.dict(os.environ, TEXINPUTS=f'{x}:', BIBINPUTS=f'{x}:', BSTINPUTS=f'{x}:'):
            for kind, text in (('sty', ''), ('bst', style), ('bib', '@misc{abel, title = {On balls}}\n')):
                (Path(x) / f'elsewhere.{kind}').write_text(text)
            r = marked(Path(t), old, old.replace('old', 'new'))
            self.assertNotIn('undefined', (r.tex.d / 'marked.log').read_text(errors='replace'))

    def test_a_changed_overlay_of_an_item_is_listed(self) -> None:
        # No mark shows it, and the list left it out, while the command counted it (made-up slides, 2026-12-27).
        old = '\\documentclass{beamer}\n\\begin{document}\n\\begin{frame}{T}\n\\begin{description}\n\\item<2-> A point.\n\\item<2->[Name] A point.\n\\end{description}\n\\end{frame}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('<2->', '<4->'))
            listed = (r.tex.d / 'changes.md').read_text()
            self.assertIn('- added: `\\item<4->`', listed)
            self.assertIn('- added: `\\item<4->[`', listed)

    def test_without_rounds_or_places_only_the_edits_that_fail_go_out(self) -> None:
        # Eight separate faults: a stretch that grew with each of them took every mark of a set of slides out.
        for name, value in (('ROUNDS', 0), ('blame', lambda *a, **k: None)):
            with self.subTest(name), tempfile.TemporaryDirectory() as t, mock.patch.object(repair, name, value):
                r, victims = poisoned(Path(t), 4, 4)
                pipeline.build(r)
                self.assertEqual(r.errors, [])
                self.assertGreater(len(victims), 7)
                self.assertEqual([e for e in r.marks if not e.shown], victims)

    def test_errors_in_a_title_that_is_typeset_later_do_not_cost_the_marks_of_the_text(self) -> None:
        # TeX reports them at \\maketitle, where no edit stands. One edit was looked for at a time, and a paper with many
        # new addresses ran out of rounds and lost all of its marks (2603.01463).
        old = ('\\documentclass{article}\n\\makeatletter\n\\def\\mail#1{\\g@addto@macro\\@author{\\csname x#1\\endcsname}}\n\\makeatother\n\\title{T}\\author{A}\n'
               '\\begin{document}\n' + ''.join(f'\\mail{{An old address with a number of words, {n}}}\n' for n in range(12)) + '\\maketitle\n' + ''.join(f'Text {n} with old words.\n\n' for n in range(30)) + '\\end{document}\n')
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 12):
            r = marked(Path(t), old, old.replace('old', 'new'))
            self.assertEqual(r.errors, [])
            title = r.new.index('\\maketitle')
            self.assertEqual([e for e in r.marks if e.at > title and not e.shown], [])

    def test_when_no_mark_compiles_every_edit_goes_out_and_is_listed(self) -> None:
        # The worst case: the file that is left is the new source, the definitions of the marks, and the list.
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 0):
            r, _ = poisoned(Path(t), 4, 1)
            pipeline.build(r)
            self.assertEqual(r.errors, [])
            self.assertTrue((r.tex.d / 'marked.pdf').exists())
            self.assertFalse([e for e in r.marks if e.shown])
            self.assertTrue(source_kept(r.new, r.marks, r.extra))
            listed = (r.tex.d / 'changes.md').read_text().partition('## Not marked in the PDF')[2]
            self.assertGreaterEqual(listed.count('\n- '), len(r.marks))

    def test_a_count_of_the_pages_is_not_a_wrong_number(self) -> None:
        # totpages writes the number of pages as the number of a label. Every edit that adds a page was taken out for it.
        old = '\\documentclass{article}\n\\usepackage{totpages}\n\\begin{document}\nThe text stays.\n\n' + 'Many words that go out. ' * 300 + '\n\nThe end.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('Many words that go out. ', ''))
            pages = [labels(r.tex.d / f'{x}.aux')['TotPages'] for x in ('clean', 'marked')]
            self.assertNotEqual(*pages)
            self.assertEqual((r.errors, r.rounds, [e for e in r.marks if not e.shown]), ([], 1, []))
            self.assertIn('Changes', (r.tex.d / 'marked.tex').read_text().partition('The end.')[2])

    def test_only_a_plain_count_of_the_pages_is_not_held(self) -> None:
        # A blank page before the chapter would take up one page in front. Text follows \\begin{document} without a blank.
        # The number of the equation holds its page and is no count of pages.
        source = ('\\documentclass{book}\n\\usepackage{totpages}\n\\renewcommand{\\theequation}{\\thepage.\\arabic{equation}}\n\\begin{document}Some old words.\n\\chapter{One}\n'
                  '\\begin{equation}\\label{e} x=1 \\end{equation}\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            for name, word in (('old.tex', 'old'), ('new.tex', 'new')):
                (Path(t) / name).write_text(source.replace('old', word))
            r = pipeline.prepare(Path(t) / 'old.tex', Path(t) / 'new.tex', Path(t) / 'work')
            self.assertEqual(labels(r.tex.d / 'clean.aux'), {'e': '3.1', 'TotPages': '3'})
            self.assertEqual(r.fixed, {'e': '3.1'})

    def test_a_number_that_equals_its_page_is_still_compared(self) -> None:
        # One problem on each page. The deleted one is longer than a page, so with its mark every later problem has a number
        # and a page too high by one. Taken for a count of pages, that passed without a word, however the label is written.
        head = ('\\documentclass{article}\n\\newcounter{problem}\n\\newcommand{\\problem}{\\refstepcounter{problem}\\textbf{Problem \\theproblem.} }\n'
                '\\newcommand{\\lab}[1]{\\label{p:#1}}\n\\begin{document}\n')
        body = [f'\\problem{x} Find the value.\n\n' for x in ('\\label{p:a}', '\\label {p:b}', '\\lab{c}')]
        long = '\\problem ' + 'Many words of a problem that goes out. ' * 130 + '\n\n'
        new = head + '\\newpage\n'.join(body) + '\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), new.replace(body[1], long + body[1]), new)
            self.assertEqual(labels(r.tex.d / 'marked.aux'), {'p:a': '1', 'p:b': '2', 'p:c': '3'})
            self.assertEqual([e.shown for e in r.marks], [False])

    def test_a_mark_that_compiles_stays_when_the_rounds_run_out(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 0):
            r = marked(Path(t), *(f'\\documentclass{{article}}\n\\begin{{document}}\nSome {x} words.\n\\end{{document}}\n' for x in ('old', 'new')))
            self.assertEqual([e.level for e in r.marks], [0, 0])

    def test_old_numbers_where_a_package_reads_five_entries(self) -> None:
        # kotex has a reading of labels of its own, which wants the five entries that LaTeX writes (2603.01381).
        old = ('\\documentclass{article}\n\\makeatletter\n\\def\\@setref#1#2#3{\\ifx#1\\relax ??\\else\\expandafter#2#1\\null\\fi}\n\\makeatother\n'
               '\\begin{document}\nA bound by \\ref{a}\\mbox{\\ref{a}}.\n\\begin{equation}\\label{a} x=1 \\end{equation}\nThe end.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('A bound by \\ref{a}\\mbox{\\ref{a}}.', 'Nothing.'))
            self.assertEqual((r.errors, r.rounds, r.unmarked), ([], 1, 0))

    def test_a_marked_passage_without_blanks_stays_on_the_page(self) -> None:
        # ulem breaks lines at blanks only: a long passage of Chinese ran off the page, and what stood there was lost
        # without an error (made-up document, 2026-12-27). Each engine has its own package for these scripts. The
        # characters are in the fonts of both languages.
        text = '本文ではある方程式の解を研究するまた一つの方法を提案しその方法は大切な量を保つ'
        for name, needs, preamble, begin, end in (
            ('pdflatex', ('CJKutf8.sty', 'CJKulem.sty', 'gbsnu4e.tfm'), '\\documentclass{article}\n\\usepackage{CJKutf8}', '\\begin{CJK}{UTF8}{gbsn}\n', '\\end{CJK}\n'),
            ('xelatex', ('xeCJKfntef.sty', FONT), f'\\documentclass{{article}}\n\\usepackage{{xeCJK}}\n\\setCJKmainfont{{{FONT}}}', '', ''),
            ('lualatex', ('ltjsarticle.cls', 'lua-ul.sty', FONT), '\\documentclass{ltjsarticle}', '', ''),
        ):
            found = subprocess.run(['kpsewhich', *needs], capture_output=True, text=True, check=False).stdout.splitlines()
            if not shutil.which(name) or len(found) < len(needs):
                continue
            old = f'{preamble}\n\\begin{{document}}\n{begin}{text}。\n{end}\\end{{document}}\n'
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), old, old.replace('を保つ', 'を保つ' + 'その方法はこれまでの研究では必要であった手直しを全く必要としない' * 2))
                self.assertEqual(r.errors, [])
                self.assertEqual(overfull(r.tex.d / 'marked.log'), [])
                self.assertEqual((r.tex.engine, len(r.marks), r.unmarked), (name, 1, 0))

    def test_the_list_gives_the_page_of_a_table_in_an_argument_and_none_in_the_title(self) -> None:
        # TeX records no page for a line that a command takes as its argument, such as a table inside
        # \\resizebox{...}{!}{...}: it is set where the argument ends. The list said "title" for a change in such a
        # line, in 198 of the 12101 entries of the 51 evaluated papers (2026-12-27). In the title block "title" is
        # right, and a line there got a page whenever \\maketitle stood close below it.
        # The page counts the lists before it: a job began without the list of algorithms, and every page was too low.
        rows = ''.join(f'row {n} & stays \\\\\n' for n in range(30))
        old = ('\\documentclass{article}\n\\usepackage{graphicx}\n\\title{A title}\n\\author{An author of this note}\n\\begin{document}\n\\maketitle\n'
               'The first page.\n\\newpage\nThe second page.\n\n\\resizebox{!}{3cm}{%\n\\begin{tabular}{ll}\nfirst & the old value of this cell \\\\\n' + rows + '\\end{tabular}}\n\\end{document}\n')
        new = old.replace('the old value', 'the new value').replace('An author', 'Another author')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, new)
            listed = (r.tex.d / 'changes.md').read_text().splitlines()
        self.assertEqual(r.errors, [])
        self.assertEqual(listed[2:4], ['- title: "An" changed to "Another"', '- p. 2: "old" changed to "new"'])
        old = ('\\documentclass{article}\n\\usepackage{algorithm}\n\\begin{document}\n\\listofalgorithms\n\\clearpage\n'
               + '\\addcontentsline{loa}{algorithm}{A step}\n' * 60 + 'The old end.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('old', 'new'))
            self.assertIn('- p. 3: "old" changed to "new"', (r.tex.d / 'changes.md').read_text())


if __name__ == '__main__':
    unittest.main()

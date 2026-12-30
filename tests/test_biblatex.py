"""The references of biblatex, on made-up entries. Those that print a page need pdflatex and biber; skipped without them.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1])]

from amentex import biblatex, pdf, pipeline
from amentex.check import in_colour
from amentex.marks import ADDED, DELETED

TOOLS = all(shutil.which(x) for x in ('pdflatex', 'biber'))
OLD = r'''
@article{beck, author={Beck, Anna and Moore, Carl}, title={A Simple Bound for Long Walks}, journaltitle={Journal of Walks}, volume={12}, number={3}, pages={101--120}, date={2001}, doi={10.1000/abc_1}}
@article{gone, author={Cole, Edith}, title={An Old Idea with $x^2$ Steps}, journaltitle={Annals of Steps}, volume={7}, pages={1--20}, date={1998}}
@book{hill, author={Hill, Max}, title={Walks and Graphs}, edition={2}, publisher={West Press}, location={Leeds}, date={2005-03}}
@inproceedings{young, author={Young, Ian}, title={Walks in the Plane}, booktitle={Proceedings of the Meeting}, pages={1--9}, date={2010}}
'''
NEW = r'''
@article{beck, author={Beck, Anna and Moore, Carl and Nash, Eva}, title={A Sharp Bound for Long Walks}, journaltitle={Journal of Walks}, volume={14}, number={3}, pages={101--125}, date={2003}, doi={10.1000/abc_2}}
@online{fresh, author={Frost, Per}, title={A New Idea}, url={https://example.org/a_new}, date={2020-05-04}}
@book{hill, author={Hill, Max}, title={Walks and Graphs}, edition={3}, publisher={East Press}, location={Leeds}, date={2005-04}}
@inproceedings{young, author={Young, Ian}, title={Walks in the Plane}, booktitle={Proceedings of the Meeting}, pages={1--9}, date={2010}}
'''
PAGE = r'''\documentclass{article}
\usepackage[backend=biber,style=%s]{biblatex}
\usepackage[colorlinks,allcolors=blue]{hyperref}
\begin{filecontents}[overwrite]{own.bib}%s\end{filecontents}
\addbibresource{own.bib}
\begin{document}
%s

\printbibliography
\end{document}
'''
BEFORE = r'It is bounded, as \textcite{beck} show, by the constant of \textcite{gone}. We follow \cite{hill} and \cite{young}.'
AFTER = r'It is bounded, as \textcite{beck} show. We follow \cite{hill} and \cite{young}, and also \cite{fresh}.'


def compared(d: Path, name: str, old: str = PAGE, new: str = PAGE, deletions: bool = True) -> tuple[pipeline.Result, str, str, str]:
    """The result for a style, and what the pages print as deleted, as added, and in no colour of ours, without the blanks."""
    (d / 'old.tex').write_text(old % (name, OLD, BEFORE), encoding='utf-8')
    (d / 'new.tex').write_text(new % (name, NEW, AFTER), encoding='utf-8')
    r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False, deletions=deletions)
    printed = {'gone': '', 'come': '', 'stays': ''}
    for g in (g for p in pdf.read(d / 'work' / 'marked.pdf') for g in p.glyphs):
        printed['gone' if in_colour(g, DELETED) else 'come' if in_colour(g, ADDED) else 'stays'] += g.text.strip()
    return r, printed['gone'], printed['come'], printed['stays']


@unittest.skipUnless(TOOLS, 'needs pdflatex and biber')
class Pages(unittest.TestCase):

    def test_each_style_prints_the_old_and_the_new(self) -> None:
        for style, gone, come, stays in (
            ('numeric', ['Cole[2]', 'Simple122001120', '[2]EdithCole.“AnOldIdeawithx2Steps”.In:AnnalsofSteps7(1998),pp.1–20.', '2nded.WestMar.2005'], ['[2]', 'EvaNashSharp142003125', '[2]PerFrost.ANewIdea.May4,2020.', '3rded.EastApr.2005'], ['[3]and[4]', '[1]AnnaBeck,CarlMoore,and.“ABoundforLongWalks”.', '[3]MaxHill.']),
            ('alphabetic', ['Cole[Col98]', '[Col98]EdithCole.'], ['[Fro20]PerFrost.', 'EvaNash'], ['[BMN03]', '[Hil05]']),
            ('authoryear', ['Cole(1998)', 'Cole,Edith(1998).', 'Mar.2005'], ['Frost2020', 'EvaNash2003', 'Apr.2005'], ['Beck,Moore,andNash(2003)', 'Hill,Max']),
            ('apa', ['Cole(1998)', 'Anoldideawithx2steps', '2nded.'], ['Frost,2020', 'NashE.', 'Anewidea', 'sharp'], ['boundforlongwalks']),  # titles in lower case, and two sorted lists in the file of biber
        ):
            with self.subTest(style), tempfile.TemporaryDirectory() as t:
                r, *printed = compared(Path(t), style)
                self.assertEqual((r.errors, r.faults, r.pages), ([], [], []))
                self.assertEqual([e.level for e in r.marks if e.entry], [0] * 4)
                for text, wanted in zip(printed, (gone, come, stays)):
                    for x in wanted:
                        self.assertIn(x, text)

    def test_what_was_deleted_is_left_out_when_only_the_new_is_wanted(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            r, gone, come, _ = compared(Path(t), 'numeric', deletions=False)
        self.assertEqual((r.errors, r.faults, r.pages, gone), ([], [], [], ''))
        self.assertIn('EvaNashSharp142003125', come)

    def test_bibtex_as_the_backend(self) -> None:
        page = PAGE.replace('backend=biber', 'backend=bibtex')
        with tempfile.TemporaryDirectory() as t:
            r, gone, _, _ = compared(Path(t), 'numeric', page, page)
        self.assertEqual((r.errors, r.faults, r.pages), ([], [], []))
        self.assertIn('AnOldIdea', gone)

    def test_a_mark_that_does_not_compile_costs_its_entry_only(self) -> None:
        real = biblatex.in_title
        with tempfile.TemporaryDirectory() as t, mock.patch.object(biblatex, 'in_title', lambda x: real(x) + '\\TCcannotcompile' * ('Sharp' in x)):
            r, gone, come, _ = compared(Path(t), 'numeric')
        self.assertEqual((r.errors, {e.entry: e.level for e in r.marks if e.entry}), ([], {'beck': 1, 'fresh': 0, 'TCold:gone': 0, 'hill': 0}))
        self.assertIn('AnOldIdea', gone)
        self.assertIn('ASharpBound', come)

    def test_the_list_of_the_new_version_is_left_when_nothing_else_compiles(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(biblatex.References, 'written', lambda self, bbl, cited: bbl.replace('\\entry{', '\\TCcannotcompile\\entry{')):
            r, _, _, stays = compared(Path(t), 'numeric')
        self.assertEqual(r.errors, [])
        self.assertIn('ASharpBoundforLongWalks', stays)

    def test_lists_for_each_chapter_are_not_marked_and_a_message_says_so(self) -> None:
        page = PAGE.replace('%s\n\n\\printbibliography', '\\begin{refsection}\n%s\n\\printbibliography\\end{refsection}\n\\begin{refsection}\nMore in \\cite{young}.\n\\printbibliography\\end{refsection}')
        with tempfile.TemporaryDirectory() as t:
            r, _, _, _ = compared(Path(t), 'numeric', page, page)
        self.assertEqual(r.errors, [])
        self.assertIn('the references are not marked: 1 new (fresh); 1 gone (gone); 2 changed (beck, hill)', r.faults)


class Fields(unittest.TestCase):

    def test_names_are_marked_one_by_one(self) -> None:
        def names(*x: tuple[str, str]) -> str:
            return ''.join(f'{{{{hash=1}}{{family={{{b}}}, given={{{a}}}, giveni={{{a[0]}\\bibinitperiod}}}}}}' for a, b in x)
        a, b, c, d = ('Anna', 'Beck'), ('Carl', 'Moore'), ('Eva', 'Nash'), ('Cora', 'Moore')
        for old, new, more, steps, there in (
            ((a, b), (a, b, c), 0, [('', 'Eva Nash')], ['family={Beck}', 'family={\\TCadd{Nash}}', 'giveni={\\TCadd{E\\bibinitperiod}}']),
            ((a, b, c), (a, c), 1, [('Carl Moore', '')], ['family={\\TCdel{Moore}}', 'family={Nash}']),
            ((a, b), (a, d), 0, [('Carl Moore', 'Cora Moore')], ['given={\\TCdel{Carl} \\TCadd{Cora}}', 'family={Moore}', 'giveni={C\\bibinitperiod}']),
            ((a, b), (a, c), 1, [('Carl Moore', ''), ('', 'Eva Nash')], ['family={\\TCdel{Moore}}', 'family={\\TCadd{Nash}}']),
        ):
            with self.subTest(steps):
                written, count, found = biblatex.both_names(names(*old), names(*new), True)
                self.assertEqual((count, found), (more, steps))
                for x in there:
                    self.assertIn(x, written)

    def test_a_name_can_have_braces_in_its_braces(self) -> None:
        # It was printed as nothing, and its change was not told (review of 2026-12-31).
        def team(x: str) -> str:
            return f'{{{{hash=1}}{{%\n family={{{{The {{{x}}} Team}}}},\n familyi={{T\\bibinitperiod}}}}}}'
        written, _, steps = biblatex.both_names(team('ATLAS'), team('LHCb'), True)
        self.assertEqual(steps, [('{The {ATLAS} Team}', '{The {LHCb} Team}')])
        self.assertIn('family={\\TCdel{{The {ATLAS} Team}} \\TCadd{{The {LHCb} Team}}}', written)

    def test_a_change_that_the_style_prints_in_its_own_words_is_told(self) -> None:
        # When another entry had a mark, nothing told these (review of 2026-12-31).
        def entry(kind: str, *fields: str) -> biblatex.Item:
            return biblatex.Item('beck', kind, '', ''.join(f'      \\{x}\n' for x in ('field{title}{Walks}', *fields)))
        german, russian = (f'list{{language}}{{1}}{{%\n        {{{x}}}%\n      }}' for x in ('german', 'russian'))
        year, end, proceedings = 'field{year}{2001}', 'field{endyear}{}', 'field{booktitle}{Meeting}'
        for old, new, steps, marked in (
            (entry('book', german), entry('book', russian), [('german', 'russian')], ''),
            (entry('book', year), entry('book', year, end), [('2001', '2001-')], '\\TCtwice{date}'),
            (entry('book'), entry('book', 'field{pagination}{section}'), [('', 'section')], '\\TConce{pagination}'),
            (entry('inbook', proceedings), entry('inbook'), [('Meeting', '')], '\\TCfield{booktitle}{\\TCdel'),
            (entry('inbook', proceedings), entry('article'), [('Meeting', '')], ''),  # with it mla left the title out
        ):
            with self.subTest(steps):
                marks, _ = biblatex.changed(old, new, True)
                self.assertEqual(marks.steps, steps)
                self.assertTrue(marks.full.startswith(marked) and bool(marks.full) == bool(marked), marks.full)

    def test_the_first_word_that_stays_keeps_its_capital(self) -> None:
        for marked, there in (('\\TCdel{The Simple} \\TCadd{A} Walk', '\\TCdel{\\empty The Simple} \\TCadd{\\NoCaseChange{A}} Walk'),
                              ('{\\TCadd{Modern City}} \\TCadd{Life} of {Rome}', '\\NoCaseChange{\\TCadd{Modern City}} \\TCadd{\\empty Life} of {Rome}'),
                              ('\\TCdel{An} Old Way', '\\TCdel{\\empty An} \\NoCaseChange{Old} Way'),
                              ('Of \\TCdel{Old }\\TCdelbox{$x$}\\TCdel{ Steps}', 'Of \\TCdel{\\empty Old }\\TCdelbox{$x$}\\TCdel{\\empty{} Steps}'),
                              ('A \\TCdel{Simple} \\TCadd{Sharp} Bound', 'A \\TCdel{\\empty Simple} \\TCadd{\\empty Sharp} Bound')):
            self.assertEqual(biblatex.in_title(marked), there)


if __name__ == '__main__':
    unittest.main()

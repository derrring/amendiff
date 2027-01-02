"""The references of biblatex, on made-up entries. Those that print a page need pdflatex and biber; skipped without them.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

import refs
from made import FRESH

from amendiff import biblatex, check, pdf, pipeline, report
from amendiff.check import in_colour
from amendiff.engine import Edit, Piece
from amendiff.marks import ADDED, DELETED
from amendiff.tex import BEFORE as BEFORE_JOB
from amendiff.tex import CLEAN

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
                # A citation that stays has no mark when its entry got another author: a message names what it prints now, or no longer.
                self.assertEqual((r.errors, [x.rsplit(': ')[-1] for x in r.faults], r.pages), ([], {'alphabetic': ['BMN (2)'], 'apa': ['Moore']}.get(style, []), []))
                self.assertEqual([e.level for e in r.marks if e.entry], [0] * 4)
                for text, wanted in zip(printed, (gone, come, stays)):
                    for x in wanted:
                        self.assertIn(x, text)

    def test_what_was_deleted_is_left_out_when_only_the_new_is_wanted(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            r, gone, come, _ = compared(Path(t), 'numeric', deletions=False)
        self.assertEqual((r.errors, r.faults, r.pages, gone), ([], [], [], ''))
        self.assertIn('EvaNashSharp142003125', come)

    def test_what_parts_the_names_is_that_of_each_version(self) -> None:
        # A name that went left its comma in black, and the "and" and "et al." of the new version were counted with it.
        def library(*lists: str) -> str:
            people = {'A': 'Ash, Ann', 'B': 'Beck, Bo', 'C': 'Cole, Cy', 'D': 'Dunn, Di'}
            return ''.join(f'\n@misc{{k{n}, author={{{" and ".join(people[x] for x in names)}}}, title={{Idea}}, year={{2001}}}}\n' for n, names in enumerate(lists))

        for style, shown in (
            ('numeric', ['[1]<AnnAsh,>BoBeckandCyCole.', 'AnnAsh<andBoBeck>.', 'AnnAsh<,BoBeck>andCyCole.', '<AnnAsh>BoBeck.']),
            ('authoryear', ['Ash,Ann<andBoBeck>(2001)', '<Ash,Ann>Beck,Bo(2001)', '<Beck,Boetal.>Dunn,Di(2001)']),
        ):
            with self.subTest(style), tempfile.TemporaryDirectory() as t:
                d = Path(t)
                for name, lists in (('old', ('ABC', 'AB', 'ABC', 'A', 'ABCD', 'BACD')), ('new', ('BC', 'A', 'AC', 'B', 'AB', 'D'))):
                    page = PAGE.replace('style=%s', 'style=%s,sorting=none,maxnames=3,minnames=1')
                    (d / f'{name}.tex').write_text(page % (style, library(*lists), r'\nocite{*}'), encoding='utf-8')
                r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False)
                clean, marked = ([g for p in pdf.read(d / 'work' / f'{x}.pdf') for g in p.glyphs if g.text.strip() and g.x > 125] for x in (CLEAN, 'marked'))  # without the numbers of the lines
                self.assertEqual((r.errors, r.pages), ([], []))
                self.assertEqual(''.join(g.text for g in marked if not in_colour(g, DELETED)), ''.join(g.text for g in clean))
                printed = ''.join(f'<{g.text}>' if in_colour(g, DELETED) else g.text for g in marked).replace('><', '')
                for x in shown:
                    self.assertIn(x, printed)

    def test_what_the_marks_need_inside_of_biblatex(self) -> None:
        # Each of these documents comes out wrong when the command has another name. The other ones
        # that the marks use are noticed by the tests below.
        def book(key: str, author: str, title: str, publisher: str = 'West', location: str = 'Leeds') -> str:
            return f'@book{{{key}, author={{{author}}}, title={{{title}}}, publisher={{{publisher}}}, location={{{location}}}, date={{2001}}}}\n'

        ash, beck, road = book('a', 'Ash, Ann', 'Idea'), book('b', 'Beck, Bo', 'Plan'), book('c', 'Ash, Ann', 'Road')
        for command, style, old, new, shown in (
            (r'\blx@listsetup', 'numeric', (book('a', 'Ash, Ann', 'Idea', 'West and North'), r'\nocite{*}'), (ash, r'\nocite{*}'), 'Leeds:West<andNorth>,2001.'),
            (r'\blx@mkbibfootnote', 'verbose', (ash + beck, r'One\footcite{a} is so.\nocite{*}'), (ash + beck, r'One is so.\nocite{*}'), '<1AnnAsh.Idea.Leeds:West,2001.>'),
            (r'\blx@mkbibfootnote', 'verbose', (ash + beck, r'One is so.\nocite{*}'), (ash + beck, r'One\footcite{a} is so.\nocite{*}'), '[1AnnAsh.Idea.Leeds:West,2001.]'),
            # The style prints a dash for the authors of the entry before, which are those of the old one in red, and of the new one in black.
            (r'\bbx@lasthash', 'authoryear', (ash + book('x', 'Ash, Ann', 'Gone') + beck + road, r'\nocite{*}'), (ash + road, r'\nocite{*}'), '<—(2001b).Gone.Leeds:West.Beck,Bo(2001).Plan.Leeds:West.>—(2001b).Road.'),
        ):
            with self.subTest(command), tempfile.TemporaryDirectory() as t:
                d = Path(t)
                for name, (entries, text) in (('old', old), ('new', new)):
                    (d / f'{name}.tex').write_text(PAGE.replace('style=%s', 'style=%s,sorting=none') % (style, f'\n{entries}', text), encoding='utf-8')
                r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False)
                glyphs = [g for p in pdf.read(d / 'work' / 'marked.pdf') for g in p.glyphs if g.text.strip()]
                self.assertEqual(r.errors, [])
                printed = ''.join(f'<{g.text}>' if in_colour(g, DELETED) else f'[{g.text}]' if in_colour(g, ADDED) else g.text for g in glyphs)
                self.assertIn(shown, printed.replace('><', '').replace('][', ''))

    def test_a_command_that_biblatex_no_longer_has_is_told(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(biblatex, 'MARKS', biblatex.MARKS.replace('blx@listsetup', 'blx@renamed')):
            r, *_ = compared(Path(t), 'numeric')
        self.assertEqual((r.errors, r.faults), ([], ['biblatex has no command \\blx@renamed, which the marks of the references need: they can be missing or wrong']))

    def test_text_behind_the_references_is_not_read_as_one(self) -> None:
        page = PAGE.replace('\\begin{document}', '\\newcommand{\\river}{%s}\n\\begin{document}').replace('\\printbibliography', '\\printbibliography\n\\section{More}\nThe \\river{} is long.\n\nAt night the \\river{} is quiet.')
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for name, entries, river in (('old', OLD, 'Rhine'), ('new', NEW, 'Danube')):
                (d / f'{name}.tex').write_text(page % ('numeric', entries, river, r'\nocite{*}'), encoding='utf-8')
            r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False)
        self.assertEqual((r.errors, [x.rsplit(': ')[-1] for x in r.faults], r.pages), ([], ['Rhine (2)', 'Danube (2)'], []))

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
        self.assertEqual((r.errors, {e.entry: e.level for e in r.marks if e.entry}), ([], {'beck': 2, 'fresh': 0, 'TCold:gone': 0, 'hill': 0}))
        self.assertIn('AnOldIdea', gone)
        self.assertIn('ASharpBound', come)

    def test_the_list_of_the_new_version_is_left_when_nothing_else_compiles(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(biblatex.References, 'written', lambda self, bbl, cited: bbl.replace('\\entry{', '\\TCcannotcompile\\entry{')):
            r, _, _, stays = compared(Path(t), 'numeric')
        self.assertEqual(r.errors, [])
        self.assertIn('ASharpBoundforLongWalks', stays)

    def test_what_is_printed_and_not_compared_is_in_a_message(self) -> None:
        # The words of the .bbl file counted as told when any entry had a mark, so nothing said that an annotation changed. A note
        # of two paragraphs did not compile, and five of them took the marks from all entries (reviews of 2026-12-31).
        entry = '@book{%s, author={Beck, Anna}, title={%s Walks}, date={2001}, note={%s years.\\par Then rain.}, annotation={It was %s.}}\n'
        with tempfile.TemporaryDirectory() as t:
            for name, words in (('old', ('Simple', 'Two', 'quiet')), ('new', ('Sharp', 'Six', 'loud'))):
                (Path(t) / f'{name}.tex').write_text(PAGE % ('reading', '\n' + ''.join(entry % (key, *words) for key in 'abcdef'), '\\nocite{*}'), encoding='utf-8')
            r = pipeline.mark(Path(t) / 'old.tex', Path(t) / 'new.tex', Path(t) / 'work')
        self.assertEqual((r.errors, [e.level for e in r.marks]), ([], [0] * 6))
        self.assertEqual([x.rsplit(': ')[-1] for x in r.faults], ['quiet (6)', 'loud (6)'])

    def test_a_deleted_entry_keeps_a_title_with_a_displayed_formula(self) -> None:
        gone = '@book{gone, author={Cole, Edith}, title={Regularity of $$x^2$$ solutions}, date={1998}}\n'  # it was printed empty
        with tempfile.TemporaryDirectory() as t:
            for name, more in (('old', gone), ('new', '')):
                (Path(t) / f'{name}.tex').write_text(PAGE % ('numeric', '\n@book{beck, author={Beck, Anna}, title={Walks}, date={2001}}\n' + more, '\\nocite{*}'), encoding='utf-8')
            r = pipeline.mark(Path(t) / 'old.tex', Path(t) / 'new.tex', Path(t) / 'work', with_list=False)
            printed = ''.join(g.text for q in pdf.read(Path(t) / 'work' / 'marked.pdf') for g in q.glyphs if in_colour(g, DELETED))
        self.assertEqual((r.errors, r.faults), ([], []))
        self.assertIn('Regularity', printed)

    def test_a_capital_in_braces_stays_in_an_entry_that_came_or_went(self) -> None:
        # Such a style prints titles in lower case. In a mark the braces did not count, and a deleted "PDE" was "pde" with no message.
        entry = '@article{%s, author={Hill, Max}, title={%s}, journaltitle={Annals}, date={2001}}\n'
        titles = 'The {D}irichlet Problem and {PDE}s of {Euler}', '{B}ayesian {MCMC} at Large'  # the second was "BAyesian"
        with tempfile.TemporaryDirectory() as t:
            for name in ('old', 'new'):
                (Path(t) / f'{name}.tex').write_text(PAGE % ('apa', '\n' + ''.join(entry % (f'{name}{k}', x) for k, x in enumerate(titles)), '\\nocite{*}'), encoding='utf-8')
            r = pipeline.mark(Path(t) / 'old.tex', Path(t) / 'new.tex', Path(t) / 'work', with_list=False)
            text = ''.join(g.text for q in pdf.read(Path(t) / 'work' / 'marked.pdf') for g in q.glyphs)
        self.assertEqual((r.errors, r.faults, text.count('DirichletproblemandPDEsofEuler'), text.count('BayesianMCMCatlarge')), ([], [], 2, 2))

    def test_what_the_document_clears_is_not_printed(self) -> None:
        # The marks came after the \clearfield of the document, and brought the series and the number back (met in a manuscript).
        page = PAGE.replace('\\begin{filecontents}', '\\AtEveryBibitem{\\clearfield{series}\\clearfield{number}\\clearlist{location}\\clearfield{month}}\n\\begin{filecontents}', 1)
        entry = '@book{%s, author={Da Silva, Eva}, title={%s}, series={Classics}, number={77}, publisher={Press}, location={%s}, date={%s}}\n'
        with tempfile.TemporaryDirectory() as t:
            for name, x in (('old', entry % ('hill', 'Old Walks', 'Leeds', '2001-03') + entry % ('gone', 'Idle Steps', 'Bath', '2001')), ('new', entry % ('hill', 'New Walks', 'York', '2004-05') + entry % ('fresh', 'The {D}irichlet Walk', 'Oslo', '2001'))):
                (Path(t) / f'{name}.tex').write_text(page % ('numeric', '\n' + x, '\\nocite{*}'), encoding='utf-8')
            r = pipeline.mark(Path(t) / 'old.tex', Path(t) / 'new.tex', Path(t) / 'work', with_list=False)
            text = ''.join(g.text for q in pdf.read(Path(t) / 'work' / 'marked.pdf') for g in q.glyphs)
            listed = (Path(t) / 'work' / 'changes.md').read_text(encoding='utf-8')
        self.assertEqual((r.errors, r.faults), ([], []))
        self.assertEqual([x for x in ('Classics', '77', 'Leeds', 'York', 'Bath', 'Oslo', 'Mar', 'May') if x in text], [])
        self.assertRegex(listed, r'(?m)^- References: \[reference \d\]: added "Da Silva, The Dirichlet Walk, 2001"$')  # and no page, which is not known

    def test_the_halves_of_a_broken_word_of_the_references_are_not_named(self) -> None:
        # The old page breaks functionals, and the marked one has it in one piece.
        pages: dict[str, list[tuple[str, bool]]] = {'old': [('Function', True), ('als', False)], 'new': [('Equations', False)], 'marked': [('Functionals', False), ('Equations', False)]}
        with tempfile.TemporaryDirectory() as t, mock.patch.object(report, 'read_pages', return_value='old'), \
             mock.patch.object(check, 'parts', side_effect=lambda of, skip, ends: pages[of]), \
             mock.patch.object(check, 'running', return_value=set()):
            for name, title in ((BEFORE_JOB, 'Functionals'), (CLEAN, 'Equations')):
                (Path(t) / f'{name}.bbl').write_text(f'\\field{{title}}{{{title}}}\n', encoding='utf-8')
            (Path(t) / f'{BEFORE_JOB}.pdf').touch()
            self.assertEqual(report.unsaid(Path(t), cast(Any, 'new'), cast(Any, 'marked'), '', '', [], True, (ADDED, DELETED), in_list=True), [])

    def test_lists_for_each_chapter_are_not_marked_and_a_message_says_so(self) -> None:
        page = PAGE.replace('%s\n\n\\printbibliography', '\\begin{refsection}\n%s\n\\printbibliography\\end{refsection}\n\\begin{refsection}\nMore in \\cite{young}.\n\\printbibliography\\end{refsection}')
        with tempfile.TemporaryDirectory() as t:
            r, _, _, _ = compared(Path(t), 'numeric', page, page)
        self.assertEqual(r.errors, [])
        self.assertIn('the references are not marked: 1 new (fresh); 1 gone (gone); 2 changed (beck, hill)', r.faults)


@unittest.skipUnless(TOOLS, 'needs pdflatex and biber')
class Random(unittest.TestCase):
    def test_a_made_up_list_holds_the_rules_or_the_place_is_told(self) -> None:
        # 106: a name was printed the other way round. 112: the style shortens a range of pages. 236815: the capital that a style
        # gives to "de la" did not compile in a mark. Each run takes another document too.
        for seed in (106, 112, 236815, FRESH):
            with self.subTest(seed):
                broken, said = refs.check(seed)
                self.assertEqual(refs.untold(broken, said) if seed == FRESH else broken, [], f'seed {seed}: {said}')
                self.assertEqual([x for x in broken if x.startswith('marks')], [], f'seed {seed}')


class Fields(unittest.TestCase):

    def test_names_are_marked_one_by_one(self) -> None:
        def names(*x: tuple[str, str]) -> str:
            return ''.join(f'{{{{hash=1}}{{family={{{b}}}, given={{{a}}}, giveni={{{a[0]}\\bibinitperiod}}}}}}' for a, b in x)
        a, b, c, d = ('Anna', 'Beck'), ('Carl', 'Moore'), ('Eva', 'Nash'), ('Cora', 'Moore')
        for old, new, signs, steps, there in (
            ((a, b), (a, b, c), '==+', [('', 'Eva Nash')], ['family={Beck}', 'family={\\TCadd{Nash}}', 'giveni={\\TCadd{E\\bibinitperiod}}']),
            ((a, b, c), (a, c), '=-=', [('Carl Moore', '')], ['family={\\TCdel{Moore}}', 'family={Nash}']),
            ((a, b), (a, d), '==', [('Carl Moore', 'Cora Moore')], ['given={\\TCdel{Carl} \\TCadd{Cora}}', 'family={Moore}', 'giveni={C\\bibinitperiod}']),
            ((a, b), (a, c), '=-+', [('Carl Moore', ''), ('', 'Eva Nash')], ['family={\\TCdel{Moore}}', 'family={\\TCadd{Nash}}']),
        ):
            with self.subTest(steps):
                written, versions, found = biblatex.both_names(names(*old), names(*new), True)
                self.assertEqual((versions, found), (signs, steps))
                for x in there:
                    self.assertIn(x, ''.join(written))
        self.assertEqual(biblatex.places('=-+=-'), r'\or1\or-2\or2\or3\or-4')

    def test_a_name_can_have_braces_in_its_braces(self) -> None:
        # It was printed as nothing, and its change was not told (review of 2026-12-31).
        def team(x: str) -> str:
            return f'{{{{hash=1}}{{%\n family={{{{The {{{x}}} Team}}}},\n familyi={{T\\bibinitperiod}}}}}}'
        written, _, steps = biblatex.both_names(team('ATLAS'), team('LHCb'), True)
        self.assertEqual(steps, [('The ATLAS Team', 'The LHCb Team')])
        self.assertIn('family={\\TCdel{{The {ATLAS} Team}} \\TCadd{{The {LHCb} Team}}}', ''.join(written))

    def test_an_organisation_that_gets_its_braces_is_marked(self) -> None:
        # The style prints "W. H. Organization" for the first and the whole name for the second.
        one, two = '{{hash=1}{family={Organization}, given={World Health}}}', '{{hash=2}{family={{World Health Organization}}}}'
        written, _, steps = biblatex.both_names(one, two, True)
        self.assertEqual(steps, [('World Health Organization', ''), ('', 'World Health Organization')])
        self.assertIn('\\TCadd{{World Health Organization}}', ''.join(written))

    def test_a_change_in_any_field_is_told(self) -> None:
        # When another entry had a mark, nothing told that of a language, a label or the like; and an editor who went when the
        # entry got another type was told as biber writes the name (reviews of 2026-12-31).
        def entry(kind: str, name: str, value: str | None) -> biblatex.Item:
            how, field = name.split()
            body = {'field': f'{{{value}}}', 'verb': f'\n      \\verb {value}\n      \\endverb', 'list': f'{{1}}{{%\n        {{{value}}}%\n      }}',
                    'name': f'{{1}}{{}}{{%\n        {{{{hash=1}}{{%\n           family={{{value}}},\n           familyi={{X}}}}}}%\n      }}'}[how]
            return biblatex.Item('beck', kind, '', '      \\field{title}{Walks}\n' + f'      \\{how}{{{field}}}{body}\n' * (value is not None))
        for name, one, two in (('name editor', 'Beck', 'Moore'), ('list publisher', 'North', 'East'), ('list language', 'german', 'russian'), ('verb url', 'example.org/a_b%20c', 'example.org/d_e%20f'),
                               ('field volume', '7', '8'), ('field label', 'Beck', 'Moore'), ('field usera', 'North', 'East'), ('field note', 'Old words.', 'Old \\begin{quote}words\\end{quote}'), ('field note', 'Old words. More.', 'Old words.\n\nMore.'),
                               ('field pagination', 'page', 'section'), ('field year', '2001', '2002'), ('field endyear', '2001', '')):
            for old, new in ((one, two), (None, two), (one, None)):
                for kind in ('book', 'article'):
                    with self.subTest(name, old=old, new=new, kind=kind):
                        marks, body = biblatex.changed(entry('book', name, old), entry(kind, name, new), True)
                        self.assertEqual(marks.steps, [tuple(f'\\url{{{x}}}' if x and 'url' in name else x or '' for x in (old, new))])
                        if new is None and kind == 'article' and 'year' not in name:  # with a mark for it, mla left the title out
                            self.assertEqual((marks.full, body), ('', ''))
        closed, still = (biblatex.Item('beck', 'book', '', '      \\field{year}{2001}\n' + x) for x in ('', '      \\field{endyear}{}\n'))
        self.assertEqual(biblatex.changed(closed, still, True)[0].steps, [('2001', '2001-')])

    def test_the_list_keeps_a_formula_in_a_title(self) -> None:
        self.assertEqual([biblatex.as_read(x) for x in ('{D}irichlet and {PDE}s', 'On $W^{1,p}$ and $L^{10}$', r'Da\bibnamedelima Silva')],
                         ['Dirichlet and PDEs', 'On $W^{1,p}$ and $L^{10}$', 'Da Silva'])

    def test_the_label_of_an_entry_has_no_braces(self) -> None:
        # One brace was left, and the list lost its formulas for it (review of 2026-12-31).
        quotes = mock.Mock(known={'add': {'b:x': '{{The {ATLAS} Team} 2012}', 'b:y': "{{\\'E}mile 2012}"}})
        self.assertEqual([report.referred(quotes, Edit('entry', [Piece(0, ('',))], 0, entry=x)) for x in 'xyz'],
                         [[('formula', f'[reference {x}]')] for x in ('The ATLAS Team 2012', "{\\'E}mile 2012", 'z')])

    def test_the_first_word_that_stays_keeps_its_capital(self) -> None:
        for marked, there in (('\\TCdel{The Simple} \\TCadd{A} Walk', '\\TCdel{\\empty The Simple} \\TCadd{\\NoCaseChange{A}} Walk'),
                              ('{\\TCadd{Modern City}} \\TCadd{Life} of {Rome}', '\\NoCaseChange{\\TCadd{Modern City}} \\TCadd{\\empty Life} of {Rome}'),
                              ('\\TCdel{An} Old Way', '\\TCdel{\\empty An} \\NoCaseChange{Old} Way'),
                              ('Of \\TCdel{Old }\\TCdelbox{$x$}\\TCdel{ Steps}', 'Of \\TCdel{\\empty Old }\\TCdelbox{$x$}\\TCdel{\\empty{} Steps}'),
                              ('A \\TCdel{Simple} \\TCadd{Sharp} Bound', 'A \\TCdel{\\empty Simple} \\TCadd{\\empty Sharp} Bound')):
            self.assertEqual(biblatex.in_title(marked), there)


if __name__ == '__main__':
    unittest.main()

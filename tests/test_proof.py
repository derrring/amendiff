"""The marked pages against those of the two versions (proof.py), and what the repair does where they differ.

The first tests make the pages by hand and run no TeX.
"""
from __future__ import annotations

import itertools
import re
import shutil
import sys
import tempfile
import threading
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amendiff import check, engine, pages, pdf, pipeline, proof, repair, report
from amendiff.check import in_colour, running
from amendiff.marks import ADDED, DELETED
from amendiff.proof import (
    Spot,
    against,
    against_old,
    head_again,
    is_label,
    mark_at,
    only_numbers,
    plain,
    together,
    unlisted,
    words,
)
from amendiff.tex import BEFORE, CLEAN, MARKED, Tex

BLACK = (0.0, 0.0, 0.0)
RED = (DELETED[0] / 255, DELETED[1] / 255, DELETED[2] / 255)
WIDTH, SIZE = 5.0, 10.0


def page(*lines: str) -> pdf.Page:
    """A page with these lines. What stands between two ~ is in the colour of deletions."""
    glyphs = []
    for n, line in enumerate(lines):
        x, colour = 50.0, BLACK
        for c in line:
            if c == '~':
                colour = RED if colour == BLACK else BLACK
                continue
            if c != ' ':
                glyphs.append(pdf.Glyph(c, x, 700 - 12.0 * n, WIDTH, SIZE, colour, 'F'))
            x += WIDTH
    return pdf.Page([0, 0, 600, 800], glyphs)


def black(*pages: pdf.Page) -> list[str]:
    return [x.text for x in words(pages, lambda g: in_colour(g, DELETED))]


def differ(new: list[str], marked: list[str]) -> list[str]:
    """The first rule, for the lines of one page of each version."""
    return [str(s) for s in against('new', words([page(*new)]), words([page(*marked)], lambda g: in_colour(g, DELETED)))]


class Read(unittest.TestCase):
    def test_letters_digits_and_signs_are_words_of_their_own(self) -> None:
        self.assertEqual(black(page('see x2, or [14].')), ['see', 'x', '2', ',', 'or', '[', '14', ']', '.'])

    def test_a_red_word_does_not_join_the_black_ones_beside_it(self) -> None:
        self.assertEqual(black(page('the ~old~new bound')), ['the', 'new', 'bound'])

    def test_what_agrees_gives_no_difference(self) -> None:
        for new, marked in (
            (['a sharp bound'], ['a ~simple~ sharp bound']),
            (['a sharp', 'bound holds'], ['a sharp bound', 'holds']),                      # other lines
            (['a significant step'], ['a signifi-', 'cant step']),                          # a hyphen at the end of a line only
            (['a signifi-', 'cant step'], ['a significant step']),
            (['one two three four', 'a note', 'five six'], ['a note', 'one two three four', 'five six']),  # it moved
        ):
            with self.subTest(marked):
                self.assertEqual(differ(new, marked), [])

    def test_a_word_over_the_edge_of_the_page_is_whole(self) -> None:
        line = 'x' * 106 + ' a_157 beyond'  # the page ends within the number
        self.assertEqual(black(page(line))[1:], ['a', '_', '157'])

    def test_the_numbers_of_lines_are_no_text(self) -> None:
        # They stand between the two parts of a word that a line breaks (2603.04724).
        self.assertEqual(black(page('      an invari-', ' 20   ant step', '      [3] and 7 more')), ['an', 'invari', 'ant', 'step', '[', '3', ']', 'and', '7', 'more'])
        self.assertEqual(black(page('the short line', 'the longest line of 157')), ['the', 'short', 'line', 'the', 'longest', 'line', 'of', '157'])

    def test_what_differs_is_told_with_its_page(self) -> None:
        for new, marked, said in (
            (['a sharp bound'], ['a bound'], 'p. 1: "sharp" is missing'),
            (['a sharp bound'], ['a sharp sharp bound'], 'p. 1: "sharp" is too much'),
            (['a sharp bound'], ['a simple bound'], 'p. 1: "simple" instead of "sharp"'),
            (['the well-known bound'], ['the wellknown bound'], 'p. 1: "wellknown" instead of "well - known"'),  # in one line
            (['one, two; three'], ['one, two three'], 'p. 1: ";" is missing'),
            (['a bound'], [r'\TCadd4{a} bound'], 'p. 1: "\\ TCadd 4 {" is too much'),
        ):
            with self.subTest(marked):
                self.assertIn(said, differ(new, marked))

    def test_a_name_turned_round_in_a_reference_is_a_difference(self) -> None:
        # MLA prints the first name of an entry as "Crane, E." and the next ones as "E. Crane". With the first one deleted the
        # second keeps its form, and the check took it for text that had moved.
        new, marked = words([page('Paths by Crane, Eve and more')]), words([page('Paths by Eve Crane, and more')])
        self.assertEqual(against('new', new, marked), [])
        self.assertNotEqual(against('new', new, marked, lambda at: 0), [])

    def test_brackets_that_a_deleted_number_leaves_in_a_reference_are_a_difference(self) -> None:
        new, marked = words([page('Journal of Walks, 12, 4')]), words([page('Journal of Walks, 12(~3~), 4')], lambda g: in_colour(g, DELETED))
        self.assertEqual([str(s) for s in against('new', new, marked, lambda at: 0)], ['p. 1: "( )" is too much'])

    def test_the_place_of_a_difference_is_that_of_its_mark(self) -> None:
        marked = words([page('one two three')])
        spot, = against('new', words([page('one three')]), marked)
        self.assertEqual((spot.at, spot.first, spot.last), (marked[1].spot, marked[0].spot, marked[2].spot))
        starts = [((1, 0), 7), ((1, 3), 9)]
        self.assertEqual([mark_at(starts, at) for at in ((0, 5), (1, 0), (1, 2), (1, 3), (2, 0))], [-1, 7, 7, 9, 9])

    def test_red_text_is_text_of_the_old_version(self) -> None:
        old = words([page('We prove a simple bound for the walks of', 'length n in the plane.')])
        for text, wrong in (('a simple bound', []), ('simple walks', []), ('height pt width', ['p. 1: "height pt width" is not what the old version prints']), ('', [])):
            with self.subTest(text):
                gone = together(words([page(f'We prove ~{text}~ here')], lambda g: not in_colour(g, DELETED)))
                self.assertEqual([str(s) for s in against_old(old, gone)], wrong)

    def test_the_head_of_a_long_table_on_one_more_page_is_no_difference(self) -> None:
        clean = plain(words([page('Table 7 (continued) Size and cost', 'one two three')]))
        head, row = words([page(''), page('Table 7 (continued) Size and cost')]), words([page(''), page('one two four')])
        for found, before, again in ((head, (1, 9), True), (head, (2, 0), False), (row, (1, 9), False)):  # at the top of a page, and known
            self.assertEqual(head_again(Spot('new', found, [], before, (3, 0), 0), clean), again)
        self.assertFalse(head_again(Spot('new', head, row, (1, 9), (3, 0), 0), clean))

    def test_a_word_in_another_font_is_a_word_of_its_own(self) -> None:
        # A letter of a formula stands right in front of a word in it, which was deleted alone (seed 13 of the made documents).
        whole = page('axyz')
        other = whole._replace(glyphs=[whole.glyphs[0], *(g._replace(font='G') for g in whole.glyphs[1:])])
        self.assertEqual([[x.text for x in words([p])] for p in (whole, other)], [['axyz'], ['a', 'xyz']])

    def test_what_is_printed_twice_at_one_place_is_there_once(self) -> None:
        # The package ocgx prints a link once for the screen and once for the printer.
        once = page('See this.')
        self.assertEqual(words([once._replace(glyphs=[*once.glyphs, *once.glyphs])]), words([once]))

    def test_heads_and_feet_stand_outside_the_text_and_come_back(self) -> None:
        # The first line of a page was taken for a head when others had the same height (a long table, or equal captions), and
        # the last line of a figure that is too high for its page for a foot.
        def text(*lines: str) -> pdf.Page:
            return page(*lines)._replace(text=(676 - 3, 688 + 3))  # the second line and the third

        new, marked = [text('Head', 'One', 'Two', '4')], [text('Head', 'One', 'Two', '4'), text('Head', 'One', 'Two', '5', 'High')]
        self.assertEqual(running(new, marked), {700, 664})
        self.assertEqual([x.text for x in words(marked, ends=running(new, marked))], ['One', 'Two', 'One', 'Two', 'High'])
        self.assertEqual([x.text for x in words([page('Head', 'One')], ends={700})], ['Head', 'One'])  # as on a page with a larger text
        self.assertEqual(running([page('One')] * 3), set())

    def test_a_list_of_pages_in_the_references_can_be_longer(self) -> None:
        # The package backref prints on which pages an entry is cited, and the marked version has more pages (2603.03481).
        new, marked = words([page('A long walk, 2004. 17')]), words([page('A long walk, 2004. 17, 18')])
        spot, = against('new', new, marked)
        self.assertEqual([only_numbers(spot, {x.spot: x for x in marked}, backref) for backref in (True, False)], [True, False])

    def test_the_words_in_place_of_a_picture_are_ours(self) -> None:
        gone = together(words([page('~a simple [picture deleted: p. 3] bound~')], lambda g: not in_colour(g, DELETED)))
        self.assertEqual(against_old(words([page('a simple bound')]), gone), [])

    def test_a_shift_of_the_numbers_of_equations_is_a_difference(self) -> None:
        # Each number is there in both, one equation further, so it looked as if it had moved (2603.01391).
        lines = 'The rivers run down here', 'Few old birds sing there', 'Snow falls on a green hill'
        new, marked = (words([page(*(x for line, n in zip(lines, numbers) for x in (line, f'y = x ({n})')))]) for numbers in ((4, 5, 6), (5, 6, 7)))
        self.assertEqual([str(s) for s in against('new', new, marked)], [f'p. 1: "{n + 1}" instead of "{n}"' for n in (4, 5, 6)])

    def test_floats_that_stand_elsewhere_are_no_difference(self) -> None:
        # The number of a step is held against that of another algorithm, and half a word against another half.
        steps = 'Take a drift by the rule ;', 'Compute the first gradient ;', 'Estimate the whole matrix ;', 'Sum it up by points .'
        one, two = ([f'Algorithm {x}', *(f'({n}) {s}' for n, s in enumerate(part, 1))] for x, part in (('A', steps), ('B', steps[1:])))
        text = ['Some text that stands between the two of them', 'and is long enough to hold a page together .', 'Birds sing in the old trees while snow falls', 'over green hills far beyond our small river']
        more = ['Here another part begins with words of its own ,', 'so nothing in it is like what was said before .', 'No wind has come from the north for days now ,', 'and every boat lies still beside that wharf']
        new, marked = [*one, *text, *two, *more], [*text, *one, *more, *two]
        self.assertEqual(differ(new, marked), [])
        self.assertNotEqual(differ(new, [x.replace('(2)', '(3)') for x in marked]), [])
        parted = ['they have been com-', 'pleted here', 'by the com-', 'parison of each'], ['by the comparison of each', 'they have been com-', 'pleted here']
        for a, b in (parted, parted[::-1]):
            self.assertEqual(differ(a, b), [])
            self.assertNotEqual(differ(a, [*b, 'pleted']), [])

    def test_the_number_of_an_entry_can_change_and_one_in_its_text_cannot(self) -> None:
        for new, marked, label in (('(7) Beck, Anna', '(6) Beck, Anna', True), ('[7] Beck, Anna', '[6] Beck, Anna', True), ('7. Beck, Anna', '6. Beck, Anna', True), ('7 Beck, Anna', '6 Beck, Anna', True),
                                    ('Beck, Anna', '. Beck, Anna', False), ('Beck (73) 23', 'Beck (72) 23', False), ('Beck 73, 23', 'Beck 72, 23', False)):
            with self.subTest(new):
                kept = words([page(marked)])
                spot, = against('new', words([page(new)]), kept)
                self.assertEqual(is_label(spot, {x.spot: x for x in kept}, []), label)

    def test_a_common_name_in_the_list_does_not_tell_the_names_beside_it(self) -> None:
        # The names of a reference went, and one of them was in the list, but with another reference.
        gone = words([page('J. Grove, Birch and Zed')])
        self.assertTrue(unlisted(gone, {'zed'}))
        self.assertFalse(unlisted(gone, {'j', 'grove', 'birch', 'zed'}))
        self.assertTrue(unlisted(words([page('Vol. 10')]), set()))

    def test_a_message_says_of_which_version_the_words_are(self) -> None:
        here, there = words([page('loud')]), words([page('quiet')])
        self.assertEqual(str(Spot('told', here, there, (1, 0), (1, 4), 0)), 'p. 1: "quiet" went and "loud" came, which is neither marked nor listed')


OWN = r'''\ProvidesPackage{own}
\RequirePackage{keyval}
\define@key{own}{place}{\texttt{\detokenize{#1}}}
\newcommand{\own}[1]{\setkeys{own}{#1}}
\newcommand{\word}{east}
\newcommand{\setword}[1]{\renewcommand{\word}{#1}}
\newcommand{\rest}{}
\usepackage{amsmath,fancyvrb}\newenvironment{mycode}{\csname Verbatim\endcsname}{\endVerbatim}
\newcommand{\be}{\begin{equation}}
\newcommand{\ee}{\end{equation}}
\newcommand{\more}[1]{\expandafter\gdef\expandafter\rest\expandafter{\rest#1}}
'''
TEXT = r'''\documentclass{article}
\usepackage{own}
\begin{document}
%s
\end{document}
'''


@unittest.skipUnless(shutil.which('pdflatex'), 'needs pdflatex')
class Repaired(unittest.TestCase):
    def marked(self, t: str, old: str, new: str, deletions: bool = True, head: str = '') -> tuple[report.Result, str]:
        """The result, and what the marked pages print without the text in the colour of deletions."""
        d = Path(t)
        (d / 'own.sty').write_text(OWN, encoding='utf-8')
        (d / 'own.bib').write_text(''.join(f'@misc{{{k}, author = {{{name}}}, title = {{On {k}}}, year = 2001}}\n' for k, name in (('a', 'Adler'), ('b', 'Beck'))), encoding='utf-8')
        for name, text in (('old', old), ('new', new)):
            (d / f'{name}.tex').write_text((TEXT % text).replace('\\begin{document}', head + '\\begin{document}'), encoding='utf-8')
        r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False, deletions=deletions)
        return r, ' '.join(black(*pdf.read(d / 'work' / 'marked.pdf')))

    def test_a_mark_that_is_printed_by_its_name_goes_out(self) -> None:
        # A command that writes its argument instead of carrying it out printed "\TCadd {4}{...}" without an error.
        with tempfile.TemporaryDirectory() as t:
            r, printed = self.marked(t, r'Write to \own{place={the office at west}}. The walk is long.', r'Write to \own{place={the desk at west}}. The walk is short.')
            listed = (Path(t) / 'work' / 'changes.md').read_text(encoding='utf-8')
        self.assertEqual((r.errors, r.pages), ([], []))
        self.assertNotIn('TC', printed)
        self.assertIn('the desk at west', printed)
        self.assertIn('desk', listed)
        self.assertEqual([e.come for e in r.marks if e.shown and e.come], ['short'])  # the mark beside it stays

    def test_pages_that_cannot_be_read_are_told(self) -> None:
        # Of the three files only the marked one is read during the repair, where this ended the program.
        for file in (BEFORE, CLEAN, MARKED):
            def read(path: Path, file: str = file, real: Callable[[Path], list[pdf.Page]] = pdf.read) -> list[pdf.Page]:
                if path.stem == file:
                    raise pdf.Unreadable(path.name)
                return real(path)

            with self.subTest(file), tempfile.TemporaryDirectory() as t, mock.patch.object(pdf, 'read', read):
                r, _ = self.marked(t, 'The walk is long.', 'The walk is short.')
                self.assertEqual((r.errors, len(r.pages)), ([], 1))
                self.assertIn(f'{file}.pdf', r.pages[0])

    def test_a_setting_among_the_text_has_its_effect(self) -> None:
        # Its mark was a box, and the effect ended with it: \\crefalias{section}{appendix} did nothing, and each reference to
        # the appendix printed "Section" (2603.01367). A deleted one has no effect, and neither begins a paragraph.
        # \\more has a global effect, which is not to come twice.
        old, new = 'The walk is long.\n\n\\setword{old}\n\nIt goes to the \\word.', 'The walk is short.\n\n\\setword{west}\\more{ern}\n\nIt goes to the \\word\\rest.'
        with tempfile.TemporaryDirectory() as t:
            r, printed = self.marked(t, old, new)
            lines = {round(g.y) for g in pdf.read(Path(t) / 'work' / 'marked.pdf')[0].glyphs if g.text == 'T' or g.text == 'I'}
        self.assertEqual((r.errors, r.pages), ([], []))
        self.assertIn('It goes to the west ern .', printed.replace('western', 'west ern'))
        self.assertEqual(max(lines) - min(lines), 12)
        self.assertEqual([e.come for e in r.marks if not e.shown and e.come], ['\\setword{west}\\more{ern}'])

    def test_a_deleted_equation_does_not_count(self) -> None:
        # One that a paragraph writes with macros of the document, so that nothing says it is one. It counted, and its number was
        # black. The other equations have no label, so no number of a label was wrong.
        new = 'We begin.\n\n\\be x = 1 \\ee\n\nThe rivers run.\n\n\\be y = 2 \\ee\n\nAt the end.'
        old = new.replace('The rivers run.', 'The rivers run.\n\nBirds sing in a valley where \\be z = 3 \\ee and it \\% is so.')
        with tempfile.TemporaryDirectory() as t:
            r, printed = self.marked(t, old, new)
        self.assertEqual((r.errors, r.pages), ([], []))
        self.assertEqual(re.findall(r'\( (\d) \)', printed), ['1', '2'])
        self.assertTrue(all(e.shown for e in r.marks))

    def test_the_cause_is_found_among_the_marks_around_it(self) -> None:
        # One of the marks prints a word too many in front of two others, which come back. When the trials are used up before it is
        # found, all come back and the words are told: 51 right marks of 99 went out (review of 2027-01-01).
        real = engine.render

        def render(new: str, marks: list[engine.Edit], extra: str = '', places: bool = False) -> str:
            text = real(new, marks, extra, places=places)
            return text.replace('Birds sing', 'Birds stray sing').replace('Snow falls', 'Snow stray falls') if any(e.shown and e.come == 'third' for e in marks) else text

        old = 'Rivers run in the first valley. Birds sing in the second valley. Snow falls in the last valley. Winds blow over the fourth valley.'
        new = 'Rivers run in the green valley. Birds sing in the wide valley. Snow falls in the third valley. Winds blow over the cold valley.'
        for trials, out, told in ((pages.SOUGHT, ['third'], []), (2, [], ['p. 1: "stray" is too much'])):
            with self.subTest(trials=trials), tempfile.TemporaryDirectory() as t, mock.patch('amendiff.repair.render', render), mock.patch.object(pages, 'SOUGHT', trials):
                r, _ = self.marked(t, old, new)
                self.assertEqual((r.errors, [e.come for e in r.marks if not e.shown], r.pages), ([], out, told))

    def test_the_file_the_reading_and_the_report_are_of_the_same_marks(self) -> None:
        # Deleted commands that set a word which is printed further down, so that seek() has to find them. Its trials leave a file
        # with other marks: 27 marks were reported, and none was in the file. And a difference that it had mended was told, when
        # no mark came back with it. Judged by another reading of the file that is left.
        real, seen = repair.Repair.run, []

        def run(self: repair.Repair) -> None:
            real(self)
            assert self.pages
            there = {int(n) for n in re.findall(r'\\TC(?:add|del)(?:box)?(\d+)', (self.d / f'{MARKED}.tex').read_text(encoding='utf-8'))}
            seen.append((len(there), sum(e.shown for e in self.marks), self.pages.left, self.pages.read()[0]))

        own = ''.join(f'\\newcommand\\set{x}[1]{{\\gdef\\{x}{{#1}}}}\\set{x}{{{y}}}' for x, y in (('name', 'Adams'), ('room', 'North'), ('day', 'Monday')))
        apart = ('The first hall is bright. \\setname{Baker}It is cold.\n\n\\setroom{South}Some plain text goes on.\n\nThe early talk by \\name{} is long.\n\nThe large hall \\room{} is old.',
                 'The second hall is dark. It is warm.\n\nSome simple text goes on.\n\nThe late talk by \\name{} is short.\n\nThe small hall \\room{} is new.')
        text = ('We meet %sin a hall.\n\nWe go %sby the river.\n\nWe also %ssee a game.\n\nThe %s part is short. The rest is told by \\name{} on the line. '
                'At the end we come to the \\room{} with many players. All of the last words come from \\day{} of low order.')
        behind = text % ('\\setname{Baker}', '\\setroom{South}', '\\setday{Friday}', 'first'), text % ('', '', '', 'second')
        for (old, new), trials in ((apart, 24), (behind, 24), (behind, 9)):
            with self.subTest(new[:20], trials=trials), tempfile.TemporaryDirectory() as t, mock.patch.object(pages, 'SOUGHT', trials), mock.patch.object(repair.Repair, 'run', run):
                seen.clear()
                r, _ = self.marked(t, own + old, own + new)
                there, shown, left, now = seen[-1]
                self.assertEqual((r.errors, there, left), ([], shown, now))
                self.assertEqual(bool(r.pages), trials == 9)
                if new == apart[1]:  # a mark comes back once, which is not enough where one stands behind three causes
                    self.assertEqual([e.gone for e in r.marks if not e.shown and not e.gone.startswith('\\set')], [])

    def test_what_no_mark_can_mend_is_told_and_costs_no_mark(self) -> None:
        real = engine.render
        with tempfile.TemporaryDirectory() as t, mock.patch('amendiff.repair.render', lambda *x, **how: real(*x, **how).replace('Rivers run', 'Rivers stray run')):
            r, _ = self.marked(t, 'Rivers run in the first valley.', 'Rivers run in the green valley.')
        self.assertEqual(r.errors, [])
        self.assertEqual([x for x in r.pages if 'stray' in x], ['p. 1: "stray" is too much'])
        self.assertTrue(all(e.shown for e in r.marks))

    def test_there_is_a_list_when_the_marked_file_does_not_compile(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch('amendiff.repair.definitions', lambda extra='': '\\TCcannotcompile'), mock.patch('amendiff.engine.definitions', lambda extra='': '\\TCcannotcompile'):
            d = Path(t)
            for name, text in (('old', 'A long walk.'), ('new', 'A short walk.')):
                (d / f'{name}.tex').write_text((TEXT % text).replace('\\usepackage{own}', ''), encoding='utf-8')
            r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work')
            self.assertTrue(r.errors)
            self.assertIn('short', (d / 'work' / 'changes.md').read_text(encoding='utf-8'))

    def test_the_old_version_is_read_when_its_numbers_are_there(self) -> None:
        # Its last run goes beside the repair. Before it a citation prints [?], and the red numbers looked wrong (2603.04232).
        list_of = '\n\n\\bibliographystyle{plain}\\bibliography{own}'
        read, run, count = check.read_pages, Tex.run, itertools.count()
        asked, order = threading.Event(), []

        def late(self: Tex, job: str, *more: Any, **how: Any) -> Any:
            """The last run of the old version waits until the repair has read the marked pages."""
            last = job == BEFORE and next(count) == 3
            if last:
                asked.wait(20)
            found = run(self, job, *more, **how)
            order.extend(['the last run'] * last)
            return found

        def reads(file: Path) -> list[pdf.Page]:
            order.extend(['the pages are read'] * (file.stem == BEFORE))
            if file.stem == MARKED:
                asked.set()
            return read(file)

        with tempfile.TemporaryDirectory() as t, mock.patch.object(Tex, 'run', late), mock.patch.object(proof, 'read_pages', reads):
            r, _ = self.marked(t, 'The walk is long, as \\cite{a} says.\n\nBirds sing, as \\cite{b} says.' + list_of, 'The walk is long, as \\cite{a} says.' + list_of)
            for job in (BEFORE, CLEAN, 'marked'):  # each knows where its text stands
                self.assertEqual({len(x.text) for x in read(Path(t) / 'work' / f'{job}.pdf') if x.text[0] > 0}, {2}, job)
        self.assertEqual(order, ['the last run', 'the pages are read'])
        self.assertEqual((r.errors, r.pages, [e.level for e in r.marks]), ([], [], [0] * len(r.marks)))

    def test_a_page_that_ends_in_a_deleted_passage_keeps_its_colours(self) -> None:
        # The footnotes of the page, and its number, had the colour of the deletion (seed 11 of the made documents).
        new = '\n\n'.join(f'Birds sing in valley {n}.\\footnote{{They sing {n}.}}' for n in range(30))
        old = re.sub(r'(?m)^(Birds.*)$', lambda m: m[0] + ''.join(f'\n\\[x_{k}=1+2+3+4\\]' for k in range(4)), new)
        with tempfile.TemporaryDirectory() as t:
            r, _ = self.marked(t, old, new)
            pages = pdf.read(Path(t) / 'work' / 'marked.pdf')
        self.assertGreater(len(pages), 3)
        self.assertEqual((r.errors, r.pages, {e.level for e in r.marks}), ([], [], {0}))
        self.assertEqual({in_colour(min(p.glyphs, key=lambda g: g.y), DELETED) for p in pages}, {False})

    def test_a_float_behind_a_deleted_passage_keeps_its_colours(self) -> None:
        # The package float sets the caption outside of the box that has its own colour.
        float_ = '\\begin{algorithm}[!t]\\caption{Steps}\nOne step.\n\\end{algorithm}\n'
        new = ''.join(f'This line {n} stays.\n\n' for n in range(30)) + 'Birds sing.\n\n' + float_ + 'Snow falls.'
        old = new.replace('Birds', ' '.join(f'Old words of sentence {n} that are gone now and fill the page.' for n in range(60)) + '\n\nBirds')
        with tempfile.TemporaryDirectory() as t:
            r, _ = self.marked(t, old, new, head='\\usepackage{algorithm}\n')
        self.assertEqual((r.errors, r.pages, {e.level for e in r.marks}), ([], [], {0}))

    def test_no_difference_is_told_that_is_repaired(self) -> None:
        # When the last mark went out, the message on what it had done stayed.
        code = '\\begin{mycode}\nprint %s\n\\end{mycode}'
        with tempfile.TemporaryDirectory() as t:
            r, _ = self.marked(t, code % 'alpha', code % 'beta')
        self.assertEqual((r.errors, r.pages, [e.shown for e in r.marks]), ([], [], [False, False]))

    def test_the_lines_are_numbered_also_without_the_deleted_text(self) -> None:
        old, new = 'The walk is long. ' * 40, 'The walk is short. ' * 40
        for deletions in (False, True):
            with self.subTest(deletions=deletions), tempfile.TemporaryDirectory() as t:
                self.marked(t, old, new, deletions)
                first = pdf.read(Path(t) / 'work' / 'marked.pdf')[0]
                left = min(g.x for g in first.glyphs if g.text.isalpha())
                lines = {round(g.y) for g in first.glyphs if g.text.isalpha() and g.size > 8}
                numbers = re.findall(r'\d+', ' '.join(''.join(g.text for g in first.glyphs if g.x < left - 3 and abs(g.y - y) < 2) for y in sorted(lines, reverse=True)))
                self.assertEqual([int(x) for x in numbers], list(range(1, len(lines) + 1)))
                self.assertEqual(any(in_colour(g, DELETED) for g in first.glyphs), deletions)
                self.assertTrue(any(in_colour(g, ADDED) for g in first.glyphs))


if __name__ == '__main__':
    unittest.main()

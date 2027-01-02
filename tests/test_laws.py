"""Laws that hold for every pair of sources, checked on made-up papers and on damaged copies of them. Needs no TeX.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import ast
import random
import re
import sys
import tempfile
import time
import unittest
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'bench'), str(Path(__file__).resolve().parent)]

from evaluate import unchanged
from made import FRESH, WORDS, Paper

from amendiff import engine, formula, marks, pdf, pictures, report
from amendiff.check import (
    as_written,
    biber_labels,
    source_kept,
    undone,
    unexplained,
    words,
)
from amendiff.reader import begin_document, read
from amendiff.tex import Tex, steady

SEEDS = (*range(1, 13), *range(FRESH, FRESH + 6))
DAMAGE = ('', '{', '}', '$', '$$', '\\', '%', '\\begin{align}', '\\end{itemize}', '&', '\\iffalse ', '[', ']')


def versions(seed: int) -> tuple[str, str]:
    return Paper(random.Random(seed)).write()


def damaged(source: str, rng: random.Random, times: int = 12) -> Iterator[str]:
    """Copies of a source, each cut at a random place of its body, with a brace, a dollar sign or half an environment
    left there."""
    body = begin_document(source).end()
    for _ in range(times):
        a = rng.randrange(body, len(source))
        b = min(len(source), a + rng.choice((1, 2, 7, 60, 900, 6000)))
        yield source[:a] + rng.choice(DAMAGE) + source[b:]


def survives(old: str, new: str) -> bool:
    """Compares two sources, of which one may be damaged, and says whether the new one comes back with every edit out."""
    marks, _, extra = engine.compare(old, new)
    engine.render(new, marks, extra)
    return source_kept(new, marks, extra)


class Laws(unittest.TestCase):
    def test_a_long_run_of_changed_paragraphs_is_paired_one_by_one(self) -> None:
        # Held against each other by their places, one paragraph more at the head has the whole text deleted and added, without a
        # message.
        rng = random.Random(1)
        old = [' '.join(rng.choices(WORDS, k=30)) for _ in range(40)]
        new = ['A new one stands at the head.', *(f'Changed{n} {x}' for n, x in enumerate(old) if n != 20)]
        page = '\\documentclass{article}\n\\begin{document}\n%s\n\\end{document}\n'
        with mock.patch.object(engine, 'PAIRS', 100):
            marks, missing, _ = engine.compare(page % '\n\n'.join(old), page % '\n\n'.join(new))
        self.assertEqual([e.gone for e in marks if e.gone], [old[20]])
        self.assertEqual([e.come for e in marks if e.come], [new[0], *(f'Changed{n}' for n in range(40) if n != 20)])
        self.assertEqual(missing, [])

    def test_a_change_in_a_formula_is_told_with_the_number_of_its_row(self) -> None:
        for text, rows in (  # each row that has the change has a @
            (r'\begin{align} a \label{1} \\ @b \label{2} \\[2pt] c \label{3} \end{align}', ['2']),
            (r'\begin{align} @a \label{1} \\ b \label{2} \\ @c \label{3} \end{align}', ['1', '3']),
            (r'\begin{align} \label{1} \sum_{\substack{i \\ j}} \begin{cases} 1 \\ 2 \end{cases} @a \\ b \label{2} \end{align}', ['1']),
            ('\\begin{align} a \\label{1} \\\\ b % was \\\\ here, 5\\%\n @c \\label{2} \\end{align}', ['2']),
            (r'\begin{multline} \label{1} a \\ @b \end{multline}', ['1']),
            (r'\begin{equation} \label{1} \sum_{\substack{i \\ j}} @a \end{equation}', ['1']),
            (r'\begin{align} a \notag \\ b \label{1} \\ @c \nonumber \end{align}', ['1']),
        ):
            with self.subTest(text):
                self.assertEqual(re.findall(r'\\label\{(\d)\}', ''.join(row for i, j in report.rows_of(text) if '@' in (row := text[i:j]))), rows)

    def test_with_every_mark_out_the_file_is_the_new_source(self) -> None:
        for seed in SEEDS:
            old, new = versions(seed)
            for style in ('line', 'shade'):
                marks, _, extra = engine.compare(old, new, style)
                self.assertTrue(marks, f'seed {seed}: no change was found')
                self.assertTrue(source_kept(new, marks, extra), f'seed {seed}, {style}')

    def test_a_command_that_refers_is_written_out_only_where_that_is_right(self) -> None:
        # ## belongs to a command that the body defines, and the #1 of \proofname to the environment around it; \eq is not \eqref; and
        # the text of an edit is the old source (reviews of 2026-12-29).
        page = '\\documentclass{article}\n%s\\begin{document}\nWe show it. %s\n\\end{document}\n'
        inner = '\\newcommand{\\eq}[1]{Eq.~\\eqref{#1}}\n'
        aux = '\\newlabel{a}{{7}{4}{}{equation.7}{}}\n'
        for macros, used, there in ((inner, '\\eq{a}', 'Eq.~(\\TCref{TCold:a})'),
                                    (inner + '\\newcommand{\\both}[1]{\\eq{#1} and \\ref{#1}}\n', '\\both{a}', 'Eq.~(\\TCref{TCold:a}) and \\ref{TCold:a}'),
                                    ('\\newcommand{\\each}[1]{\\renewcommand*{\\do}[1]{\\ref{##1}, }\\docsvlist{#1}}\n', '\\each{a}', '\\each{a}'),
                                    ('\\newenvironment{proofof}[1]{\\renewcommand{\\proofname}{Proof of~\\ref{#1}}}{}\n', '\\proofname', '\\proofname')):
            with self.subTest(used):
                old, new = page % (macros, f'See {used} for it.'), page % ('', 'It is easy.')
                marks, missing, extra = engine.compare(old, new, old_aux=aux)
                self.assertIn(there, engine.render(new, marks, extra))
                self.assertIn(used, ' '.join(e.gone for e in marks))
                self.assertEqual(unexplained(old, new, marks, missing), (Counter(), Counter()))

    def test_a_deleted_algorithm_keeps_its_citations_in_the_list(self) -> None:
        # They were changed and not listed, as the check said, since the labels had come apart (review of 2026-12-29).
        page = '\\documentclass{article}\n\\begin{document}\nWe have it here in the text.\n%s\nAnd the last line stays.\n\\end{document}\n'
        old, new = page % '\n\\begin{algorithmic}\n\\State Take \\cite{gone, other} now\n\\State Stop\n\\end{algorithmic}\n', page % ''
        marks, missing, _ = engine.compare(old, new, entries={'gone', 'other'})
        self.assertIn('Take \\cite{gone,other} now', as_written(' '.join(e.gone for e in marks)))
        self.assertEqual(unexplained(old, new, marks, missing), (Counter(), Counter()))

    def test_a_command_of_the_document_that_refers_is_printed_with_the_old_numbers(self) -> None:
        # Its second argument was printed as text, which is the name of a label (2026-12-29).
        page = ('\\documentclass{article}\n\\usepackage{hyperref}\n%s\\begin{document}\nWe show it. %s\n\\end{document}\n')
        old = page % ('\\newcommand{\\seepart}[2]{part~\\ref{#2} \\hyperref[#1]{on page~\\pageref*{#1}}}\n\\newcommand\\lem[1]{Lemma~\\ref{#1}}\n', 'See \\seepart{p:a}{s:b} and \\lem{l} for it.')
        new = page % ('', 'It is easy.')
        aux = '\\newlabel{p:a}{{}{22}{}{section*.3}{}}\n\\newlabel{s:b}{{A.1}{21}{}{subsection.1}{}}\n\\newlabel{l}{{2.3}{4}{}{lem.3}{}}\n'
        marks, missing, extra = engine.compare(old, new, old_aux=aux)
        text = engine.render(new, marks, extra)
        self.assertIn('part~\\ref{TCold:s:b} \\hyperref[TCold:p:a]{on page~\\pageref*{TCold:p:a}}', text)
        self.assertIn('Lemma~\\ref{TCold:l}', text)
        self.assertNotIn('\\seepart', text)
        self.assertIn('\\seepart{p:a}{s:b}', ' '.join(e.gone for e in marks))
        self.assertEqual(unexplained(old, new, marks, missing), (Counter(), Counter()))

    def test_a_formula_marked_in_parts_gives_the_old_one_back(self) -> None:
        seen = 0
        for seed in SEEDS:
            old, new = versions(seed)
            marks, _, _ = engine.compare(old, new)
            for e in marks:
                if e.kind == 'change':
                    seen += 1
                    self.assertTrue(undone(e, new), f'seed {seed}: {e.before!r}')
        self.assertGreater(seen, 20, 'the made-up papers no longer have formulas that are marked in parts')

    def test_a_change_that_is_neither_marked_nor_listed_is_found(self) -> None:
        for seed in SEEDS:
            old, new = versions(seed)
            marks, missing, _ = engine.compare(old, new)
            self.assertEqual(unexplained(old, new, marks, missing), ({}, {}), f'seed {seed}')
            for kind in ('del', 'add'):
                lost = next((e for e in marks if e.kind == kind and words(e.gone + e.come)), None)
                if lost is None:
                    self.fail(f'seed {seed}: no mark of the kind {kind}')
                gone, come = unexplained(old, new, [e for e in marks if e is not lost], missing)
                self.assertEqual((gone, come), (words(lost.gone), words(lost.come)), f'seed {seed}')

    def test_a_word_that_holds_the_old_one_is_not_taken_for_a_split_one(self) -> None:
        # An algorithm was not marked, and "stable" that became "unstable" passed without a word (review of 2026-12-28).
        old = '\\begin{document}It is stable.\\end{document}'
        self.assertEqual(unexplained(old, old.replace('stable', 'unstable'), [], []), ({'stable': 1}, {'unstable': 1}))

    def test_a_word_that_both_versions_have_is_no_change(self) -> None:
        text = '\\documentclass{article}\n\\begin{document}\nThe valley is wide and green in spring. %s\n\\end{document}\n'
        for kept in (',', 'stone', 'small stones'):
            with self.subTest(kept):
                edits, _, _ = engine.compare(text % f'Every river runs down {kept} until night falls.', text % f'Few old birds sing {kept} when morning comes.')
                self.assertEqual([(e.kind, e.gone or e.come) for e in edits], [('del', 'Every river runs down'), ('add', 'Few old birds sing'), ('del', 'until night falls'), ('add', 'when morning comes')])

    def test_words_do_not_change_with_their_paragraph(self) -> None:
        page = '\\documentclass{article}\n\\begin{document}\nThe valley is wide and green in spring, and in summer it is dry.\n\n%s\n\\end{document}\n'
        one, two = 'The first case is linear and has a solution in closed form.', 'For the second one only a weak solution is known so far.'
        three = 'Both of them are solved with the same scheme on a grid.'
        shown = '\\begin{equation}\na = b.\n\\end{equation}\n'
        for old, new, found in (
            (f'{one} {two}', f'{one}\n\n{two}', [('split', 'For')]),
            (f'{one}\n\n{two}', f'{one} {two}', [('join', 'For')]),
            (f'{one}\n\n({two})', f'{one} ({two})', [('join', '(For')]),
            (f'{one} \\emph{{For}} {two[4:]}', f'{one}\n\n\\noindent\\emph{{For}} {two[4:]}', [('split', '\\emph')]),
            (f'{one} {two} {three}', f'{one}\n\n{two}\n\n{three}', [('split', 'For'), ('split', 'Both')]),
            (f'{one} {two} {three}', f'{one} {two}\n\nIn short: {three}', [('split', 'In'), ('add', 'In')]),
            (f'{one}\n\nIn short: {two}', f'{one} {two}', [('join', 'For'), ('del', 'For')]),
            (f'{one}\n\n{three}\n\n{two}', f'{one} {two}', [('del', 'For'), ('join', 'For')]),
            (f'{one} {two}', f'{one}\n\n{three}\n\n{two}', [('add', 'Both'), ('split', 'For')]),
            (f'{one}\\par {two}', f'{one}\n\n{two}', []),
            (f'{one}\\\\\n{two}', f'{one}\n\n{two}', [('split', 'For')]),
            ('第一个问题是线性的，它有封闭形式的解。\n\n「第二个」问题目前只知道弱解的存在。', '第一个问题是线性的，它有封闭形式的解。「第二个」问题目前只知道弱解的存在。', [('join', '「第二个」问题目前只知道弱解的存在。')]),
            (f'{one} {two}', f'\\updated{{{one}}}\n\n\\updated{{{two}}}', [('split', '\\updated')]),
            (f'{one}\\footnote{{{two}}}', f'{one}\n\n{two}', [('del', 'For'), ('add', 'For')]),
            (f'{two} {one} {two}', f'{two}\n\n{one} {two}', [('split', 'The')]),
            (f'{two[:30]} {one} {three} {two[:30]}', f'{two[:30]} {one}\n\n{three} {two[:30]}', [('split', 'Both')]),
            (f'{one}\n\n{two}', f'{one}\n\n{three}\n\n{two}', [('add', 'Both')]),
            (f'{one}\n{shown}\n{two}', f'{one}\n{shown}{two}', [('join', 'For')]),
            (f'{one}\n\n{two}', f'{one}\n{shown}{two}', [('add', '\\begin')]),
            (f'{one}\n\n$x_1$ is {two}', f'{one} $-$ is {two}', [('join', '$-$'), ('del', '$-$'), ('add', '$-$')]),
            (f'{one} {two}', f'{one} $-$ {two}', [('add', '$-$')]),
            (f'\\section{{Cases}}\n\n{one}', f'\\section{{Cases}}\n{one}', []),
        ):
            with self.subTest(old=old, new=new):
                marks, missing, _ = engine.compare(page % old, page % new)
                self.assertEqual([(e.kind, (page % new)[e.at:].split()[0].split('{')[0]) for e in marks], found)
                self.assertLessEqual({x.text for x in missing}, {'\\par', '\\noindent', '\\updated{...}'})
                self.assertNotIn('join', [e.kind for e in engine.compare(page % old, page % new, deletions=False)[0]])

    def test_an_empty_line_in_a_footnote_or_beside_a_formula_or_a_list_is_listed(self) -> None:
        page = '\\documentclass{article}\n\\begin{document}\nThe valley\\footnote{It is far.%sNo road goes there.} is wide and green in spring.%s\\begin{equation}\na = b.\n\\end{equation}\n\\begin{quote}It is dry.\\end{quote}%sAnd no one goes there.\n\\end{document}\n'
        marks, missing, _ = engine.compare(page % ('\n', '\n', '\n\n'), page % ('\n\n', '\n\n', '\n'))
        self.assertEqual((marks, [(x.kind, x.text) for x in missing]), ([], [('add', '\\par'), ('add', '\\par'), ('del', '\\par')]))

    def test_text_that_moved_is_deleted_and_added(self) -> None:
        page = '\\documentclass{article}\n\\begin{document}\n%s\n\n%s\n\\end{document}\n'
        first, second = 'The first case is linear and has a solution in closed form.', 'For the second one only a weak solution is known so far, and no proof.'
        marks, _, _ = engine.compare(page % (first, second), page % (second, first))
        self.assertEqual([(e.kind, e.gone or e.come) for e in marks], [('del', first), ('add', first)])

    def test_a_sign_of_two_characters_is_marked_whole(self) -> None:
        # With a mark between the two, a font prints two hyphens in place of a dash.
        for old, new in (('-', '--'), ('--', '---'), ('``', '`'), ("''", "'"), ('!', '?`')):
            page = '\\begin{document}See one %s two here.\\end{document}'
            marks, _, _ = engine.compare(page % old, page % new)
            self.assertEqual([(e.kind, e.gone or e.come) for e in marks], [('del', old), ('add', new)])

    def test_a_label_says_which_formula_it_is(self) -> None:
        # The new one is more like the one that went, and was marked as a change of it.
        page = '\\documentclass{article}\n\\begin{document}\nWe take it from there.\n%s\n\\end{document}\n'
        went, was, now = '\\begin{equation}\\label{a}\nx = f(y) + g(y) + h(y)\n\\end{equation}', '\\begin{equation}\\label{b}\nE = m\n\\end{equation}', '\\begin{equation}\\label{%s}\nx = f(y) + \\int_0^1 k(z)\\,dz\n\\end{equation}'
        for label, found in (('b', [('del', went), ('del', was), ('add', now % 'b')]), ('c', [('change', went), ('del', was)]), ('a', [('change', went), ('del', was)])):
            marks, _, _ = engine.compare(page % f'{went}\n{was}', page % (now % label))
            self.assertEqual([(e.kind, e.before or e.gone or e.come) for e in marks], found)

    def test_only_new_shows_nothing_that_was_deleted(self) -> None:
        for seed in SEEDS:
            old, new = versions(seed)
            marks, _, extra = engine.compare(old, new, deletions=False)
            body = engine.render(new, marks, extra).split('\\makeatother\n')[-1]
            self.assertNotRegex(body, r'\\TC(?:del|cut|block|going)\b|tcdel', f'seed {seed}')

    def test_no_part_of_the_definitions_takes_a_name_of_another(self) -> None:
        # The code for links had a macro of the code for pictures, and the marks went out where a document had both (2026-12-29).
        parts = (marks.MARKS, marks.FORMULA, marks.STYLES['line'], marks.SLANTED, pictures.BARS, pictures.PICTURES, engine.ENTRIES, engine.LINKS)
        names = [set(re.findall(r'\\(?:def|newcommand|newsavebox)\s*\{?(\\TC[A-Za-z@]*)', re.sub(r'.*pdfstringdefDisable.*', '', x))) for x in parts]
        self.assertTrue(all(names))
        self.assertEqual([x for x, n in Counter(x for found in names for x in found).items() if n > 1], [])

    def test_every_warning_of_an_undefined_reference_is_read(self) -> None:
        # The words are those of LaTeX, natbib and cleveref, which prints ?? for a kind without a name too (2603.01367).
        with tempfile.TemporaryDirectory() as t:
            log = Path(t) / 'marked.log'
            for line, name in (("LaTeX Warning: Reference `eq:a' on page 1 undefined on input line 7.", 'eq:a'), ("LaTeX Warning: Reference `TCold:lem:Young's' on page 1 of 9 undefined on input line 7.", "lem:Young's"),
                               ("Package natbib Warning: Citation `abel' on page 3 undefined on input line 7.", 'abel'), ("LaTeX Warning: cref reference format for label type `assumption' undefined on input line 7.", 'assumption')):
                log.write_text(f'Some words.\n{line}\n\nLaTeX Warning: There were undefined references.\n', encoding='utf-8')
                self.assertEqual([x.rpartition(': ')[2] if name != 'eq:a' else x[-4:] for x in report.without_number(log)], [name], line)
            log.write_text('Output written.\n', encoding='utf-8')
            self.assertEqual(report.without_number(log), [])

    def test_words_are_counted_as_they_are_printed(self) -> None:
        # The label of an entry is no text of it, and braces that keep a capital split no word. Both were reported as changes.
        for source, found in (('\\bibitem[Abel et~al\\mbox{.}(2000)]%\n  {abel}\nThe {H}amiltonian of a {PDE}s.', {'The': 1, 'Hamiltonian': 1, 'PDEs': 1}),
                              ('\\emph{Long}er \\bibfield{author}{Abel} See \\url{a%20b} now.', {'Longer': 1, 'author': 1, 'Abel': 1, 'See': 1, 'now': 1})):
            with self.subTest(source):
                self.assertEqual(words(source), found)

    def test_the_definitions_at_the_head_of_a_bibliography_are_no_text(self) -> None:
        # A style of natbib writes them. "\\expandafter" was marked as an added word, and the first old entry went before them,
        # where no text can stand (2603.01331; the references of 6 of the 71 papers begin so).
        old = ('\\begin{document}We follow \\citet{b}.\n\\begin{thebibliography}{2}\n\\bibitem[Abel(2001)]{a}\nAnna Abel. A first paper.\n\n'
               '\\bibitem[Beck(2002)]{b}\nBert Beck. A second paper.\n\\end{thebibliography}\\end{document}')
        head = '\\expandafter\\ifx\\csname urlstyle\\endcsname\\relax\n  \\providecommand{\\doi}[1]{doi: #1}\\else\n  \\providecommand{\\doi}{doi: \\begingroup \\urlstyle{rm}\\Url}\\fi\n'
        new = old[:old.index('\\bibitem')] + head + old[old.index('\\bibitem[Beck'):]
        marks, missing, _ = engine.compare(old, new)
        self.assertEqual([(e.kind, e.at) for e in marks], [('del', new.index('\\bibitem'))])
        self.assertEqual(unexplained(old, new, marks, missing), ({}, {}))

    def test_what_has_no_place_in_an_argument_goes_behind_it(self) -> None:
        # Before the closing brace it ran off the page or did not compile, and the mark was given up (2603.03933, 2603.01462; one
        # was put so in 10 of 78 papers).
        page = '\\begin{document}\n%s\n\nThe text behind it.\n\\end{document}'
        for form in ('\\own{%s}', '\\section{%s}', '\\begin{theorem}[%s] New.\\end{theorem}', '\\begin{itemize}\\item[%s] New.\\end{itemize}'):
            new = page % form % '\\textbf{Tight} bounds on the search'
            with self.subTest(form):
                gone = [e.at for e in engine.compare(page % form % 'Exact bounds on the search', new)[0] if e.gone == 'Exact']
                self.assertGreater(gone, [new.index('search') + len('search')])

    def test_what_went_at_the_beginning_of_a_paragraph_stays_in_it(self) -> None:
        # The words stood in a paragraph of their own, and the rest began a new one.
        page = '\\begin{document}\nBefore it.\n\n%s\n\\end{document}'
        rest = 'the lamp in the hall burns until the morning of the next day.'
        for old, new, whole in (('In a dry summer, ', '', False), ('In a dry summer, ', 'By then ', False), ('At first, \\emph{so} ', '\\emph{so} ', False),
                                ('A line of its own.\n\n', '', True), ('A line of its own.\n\nAnd ', 'By then ', True)):
            first = next(e for e in engine.compare(page % (old + rest), page % (new + rest))[0] if e.kind == 'del')
            self.assertEqual('\\par' in first.pieces[0].levels[0], whole, (old, new, first))

    def test_the_title_of_a_deleted_theorem_is_apart_from_its_text(self) -> None:
        page = '\\newtheorem{lemma}{Lemma}\\begin{document}\nBefore it.\n\n%sBehind it.\n\\end{document}'
        gone = engine.compare(page % '\\begin{lemma}[Large \\emph{and} small sets]\\label{a}\nEvery set is one.\n\\end{lemma}\n\n', page % '')[0]
        self.assertEqual([e.gone for e in gone], ['(Large and small sets) Every set is one.'])
        other = page.replace('Behind it', '\\begin{proof}[Sketch]\nNo word of it is here.\n\\end{proof}\n\nBehind it')
        gone = engine.compare(page % '\\begin{lemma}[Large sets]\nEvery set is one.\n\\end{lemma}\n\n', other % '')[0]
        self.assertTrue(all(e.gone.count('(') == e.gone.count(')') for e in gone), gone)

    def test_a_formula_without_a_number_is_named_by_its_left_side(self) -> None:
        for s, name in (('Q_c := a+b', 'Q_c := \\dots'), ('\\label{x} f(x=1) &\\leqslant 2 \\\\ &= 3', 'f(x=1) \\leqslant \\dots'), ('P[X=1] < 2', 'P[X=1] < \\dots'), ('a+b', 'a+b'),
                        ('\\begin{split} a &= b \\\\ c &= d \\end{split}', 'a = \\dots'), ('= b + c', '= b + c'), ('a_1+' * 20 + 'b', 'a_1+' * 10 + ' \\dots'), ('\\frac{' + 'a+' * 20 + 'b}{c}', ''), ('\\left\\{ a = b', '')):
            self.assertEqual(formula.beginning(s, 0, len(s)), name)

    def test_a_place_has_the_number_of_its_section_or_none(self) -> None:
        # With "References" in the contents every section had its title in the list, since the two were counted (2026-12-29).
        def line(level: str, number: str, title: str, ams: bool = False) -> str:
            return f'\\@writefile{{toc}}{{\\contentsline {{{level}}}{{' + (f'\\toc{level} {{}}{{{number}}}{{{title}}}' if ams else f'\\numberline {{{number}}}{title}' if number else title) + '}{1}{}}\n'

        one, two = '\\section{One}\n\nIt.\n\n', '\\section[Two]{The second}\\label{b}\n\nIt.\n\n'
        first, second, last = line('section', '1', 'One'), line('section', '2', 'Two'), line('section', '', 'References')
        sub = '\\subsection{Of \\own}\n\nIt.\n\n'
        for name, body, aux, names in (
            ('more in the contents', one + two, first + second + last, ['Section 1', 'Section 2']),
            ('fewer in the contents', one + '\\section{Not there}\n\n' + two, first + second, ['Section 1', '', 'Section 2']),
            ('as the classes of the AMS write it', one + two, line('section', '1', 'One', True) + line('section', '2', 'Two', True) + line('section', '', 'References', True), ['Section 1', 'Section 2']),
            ('a macro in a title', one + sub + two, first + line('subsection', '1.1', 'Of ours') + second, ['Section 1', 'Section 1.1', 'Section 2']),
            ('a number that is not whole', one + sub, line('section', 'IV', 'One') + line('subsection', 'A', 'Of ours'), ['Section IV', 'Section IV.A']),
            ('a part without a number', one + sub + two, first + line('subsection', '', 'Of ours') + second, ['Section 1', 'Section 1', 'Section 2']),
            ('a section without a number', one + '\\section*{Thanks}\n\nIt.\n\n', first, ['Section 1', '']),
            ('no numbers', one + two, line('section', '', 'One') + line('section', '', 'Two'), ['', '']),
        ):
            with self.subTest(name):
                text = f'\\begin{{document}}\n{body}\\end{{document}}'
                self.assertEqual([x for _, x in report.headings(read(text)[0], text, aux)], names)

    def test_the_labels_of_biber_are_those_that_are_printed(self) -> None:
        entry = '\\entry{%s}{book}{}{}\n\\field{labelalpha}{%s}\n%s\\endentry\n'
        named = '\\datalist[entry]{x}\n' + entry % ('b', 'Abe01', '\\field{extraalpha}{2}\n') + entry % ('a', 'Bec02', '')
        plain = re.sub(r'\\field.*\n', '', named)
        for bbl, log, labels in ((named, '', {'b': 'Abe01b', 'a': 'Bec02'}), (plain, '\nTCNUMBERS\n', {'b': '1', 'a': '2'}), (plain, 'File: authoryear.bbx', {}), (plain * 2, '\nTCNUMBERS\n', {}),
                                 (plain.replace('{b}{book}{}', '{b}{book}{skiplab=true}'), '\nTCNUMBERS\n', {'a': '1'}), (plain.replace('{b}{book}{}{}', '{b}{book}{}{}\n\\field{shorthand}{Ab}'), '\nTCNUMBERS\n', {'b': 'Ab', 'a': '1'})):
            self.assertEqual(biber_labels(bbl, log), labels)

    def test_no_two_modules_define_the_same_macro(self) -> None:
        # All of them go into one marked file. Five names were taken twice at once, and one of them broke every mark of a formula
        # (2026-12-30).
        defined = re.compile(r'\\(?:[egx]?def|newcommand|new(?:count|dimen|skip|savebox|box))\s*\{?\\(TC[A-Za-z@]*)')
        where = {f.name: set(defined.findall(f.read_text(encoding='utf-8'))) for f in Path(engine.__file__).parent.glob('*.py')}
        self.assertGreater(len(where['marks.py']), 40)
        for one, other in combinations(where, 2):
            self.assertEqual(where[one] & where[other], set(), (one, other))

    def test_every_file_is_read_and_written_as_utf_8(self) -> None:
        # Windows takes another encoding for a file when none is named (2026-12-30).
        for f in Path(engine.__file__).parent.glob('*.py'):
            for n in ast.walk(ast.parse(f.read_text(encoding='utf-8'))):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ('read_text', 'write_text', 'open'):
                    self.assertIn('encoding', [k.arg for k in n.keywords], (f.name, n.lineno))

    def test_one_bibliography_is_made_at_a_time(self) -> None:
        # On Windows the first use of biber, for both versions at once, left the references without marks (2026-12-31).
        now, most = [0], [0]

        def slow(*a: object, **k: object) -> None:
            now[0] += 1
            most[0] = max(most[0], now[0])
            time.sleep(.05)
            now[0] -= 1

        with tempfile.TemporaryDirectory() as t, mock.patch('amendiff.tex.subprocess.run', side_effect=slow) as run, ThreadPoolExecutor(3) as pool:
            for job in 'abc':
                (Path(t) / f'{job}.bcf').touch()
            list(pool.map(Tex(Path(t), Path(t)).bibliography, 'abc'))
        self.assertEqual((run.call_count, most[0]), (3, 1))

    def test_an_error_of_tex_is_read_from_the_log(self) -> None:
        # On Windows a path has a colon behind its drive, and no error was seen there: a marked file with errors passed
        # (2026-12-30).
        for path in ('/tmp/w/a.tex', './a.tex', 'C:/Users/me/w/a.tex', 'C:\\Users\\me\\w\\a.tex', 'C:/my files/a.tex'):
            with tempfile.TemporaryDirectory() as t:
                log = f'(./a.tex\n{path}:12: Undefined control sequence.\nl.12 ...of \\nosuch\n                  \nOutput written on a.pdf (1 page).\n'
                (Path(t) / 'a.log').write_text(log, encoding='utf-8')
                with mock.patch('amendiff.tex.subprocess.run'):
                    self.assertEqual(Tex(Path(t), Path(t)).run('a'), [(path, 12, 'Undefined control sequence.', 'of \\nosuch')])

    def test_each_list_of_references_keeps_its_own_order(self) -> None:
        # The order was taken from the last list, and unchanged entries of the first came as deleted and added; a label that
        # changed was not told (review of 2026-12-29).
        def page(*lists: str) -> str:
            return '\\begin{document}' + ''.join('\\begin{thebibliography}{9}' + ''.join(f'\\bibitem{{{k}}} The paper of {k * 4}.\n' for k in x) + '\\end{thebibliography}\n' for x in lists) + '\\end{document}'
        for old, new in ((('abcd', 'dcba'), ('abcd', 'dcba')), (('abcd', 'dcba'), ('badc', 'cdab')), (('efgh', 'abcd'), ('abcd',)), (('abcd',), ('efgh', 'dcba')), (('abcd', 'bdcae'), ('bcd', 'bdcae')), (('efgh', 'abcd'), ('dcba', 'ijkl'))):
            marks, missing, _ = engine.compare(page(*old), page(*new))
            changed = {f'The paper of {k * 4}.' for k in Counter(''.join(old)) - Counter(''.join(new)) | Counter(''.join(new)) - Counter(''.join(old))}
            self.assertEqual({(e.gone or e.come).strip() for e in marks}, changed, (old, new))
        labelled = page('a').replace('\\bibitem', '\\bibitem[Al99]')
        marks, missing, _ = engine.compare(labelled, labelled.replace('Al99', 'Al00'))
        self.assertEqual((marks, [x.text for x in missing]), ([], ['\\bibitem[Al99]{a}', '\\bibitem[Al00]{a}']))

    def test_pictures_that_look_different_are_different(self) -> None:
        # Every line of an EPS file that begins with a percent sign was left out, and of one with the line ends of old Mac
        # programs all of it (review of 2026-12-29).
        source = '%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\n%%CreationDate: today\n%%Creator: one 1.0\n0 0 moveto 9 9 lineto stroke\n'
        with tempfile.TemporaryDirectory() as t:
            one, other = Path(t) / 'one.eps', Path(t) / 'other.eps'
            for end in ('\n', '\r', '\r\n'):
                for a, b, same in (('today', 'yesterday', True), ('one 1.0', 'one 2.0', True), ('9 9 lineto', '9 0 lineto', False), ('0 0 9 9', '0 0 5 5', False)):
                    for path, text in ((one, source), (other, source.replace(a, b))):
                        path.write_bytes(text.replace('\n', end).encode())
                    self.assertEqual(pdf.picture(one) == pdf.picture(other), same, (a, end))

    def test_another_run_is_needed_when_it_would_read_something_else(self) -> None:
        lines = [r'\relax ', r'\newlabel{a}{{1.2}{3}{Title {x} here}{section.1.2}{}}', r'\newlabel{b}{{2}{4}}', r'\newlabel{b@cref}{{[section][1][]1}{[1][4][]4}}', r'\bibcite{k}{1}']
        first = {'aux': '\n'.join(lines).encode(), 'toc': b'\\contentsline {section}{\\numberline {1}One}{1}{section.1}%\n'}
        for e, a, b, same in (('aux', '{1.2}{3}', '{1.2}{xiv}', True), ('aux', '[4][]4', '[15][]15', True), ('aux', 'section.1.2', 'section.7', True), ('toc', '{One}{1}', '{One}{12}', True),
                              ('aux', '{1.2}{3}', '{1.3}{3}', False), ('aux', '[section]', '[appendix]', False), ('aux', 'Title', 'Other', False), ('aux', '{k}{1}', '{k}{2}', False),
                              ('toc', 'One', 'Two', False), ('toc', '{1}One', '{2}One', False)):
            for marked in (False, True):
                self.assertEqual(steady(first, {**first, e: first[e].replace(a.encode(), b.encode())}, marked), same, (a, b, marked))
        self.assertTrue(steady(first, {**first, 'aux': '\n'.join(reversed(lines)).encode()}))
        self.assertFalse(steady({}, first))

    def test_damaged_sources_are_compared_without_an_error(self) -> None:
        for seed in range(1, 7):
            _, new = versions(seed)
            for k, broken in enumerate(damaged(new, random.Random(seed))):
                self.assertTrue(survives(new, broken), f'seed {seed}, copy {k}, as the new version')
                self.assertTrue(survives(broken, new), f'seed {seed}, copy {k}, as the old version')


class Measure(unittest.TestCase):
    def test_the_evaluation_sees_marks_on_text_that_did_not_change(self) -> None:
        # Every other check passes a comparison that deletes all and adds all.
        stays, moves = 'The first case is linear and has a solution in closed form.', 'For the second one only a weak solution is known so far.'
        page = '\\documentclass{article}\n\\begin{document}\n%s\n\\end{document}\n'
        at = len(page) - len('%s\n\\end{document}\n')
        letters = sum(map(str.isalpha, moves))

        def measured(new: str, added: str, gone: str, gone_at: int) -> int:
            begin = at + new.index(added)
            return unchanged(page % new, [engine.Edit('del', [engine.Piece(at + gone_at, ('x',))], 1, gone=gone),
                                          engine.Edit('add', [engine.Piece(begin, ('x',)), engine.Piece(begin + len(added), ('x',))], 1, come=added)])

        self.assertEqual(measured(f'{stays}\n\n{moves}', moves, moves, len(stays)), 2 * letters, 'split from its paragraph')
        self.assertEqual(measured(f'{moves} {stays}', moves, moves, len(f'{moves} {stays}')), 0, 'moved over another sentence')
        self.assertEqual(measured(f'{stays} {moves}', moves, moves.replace('weak', 'mild').replace('known', 'seen'), len(stays)), 0, 'rows that are too short')


if __name__ == '__main__':
    unittest.main()

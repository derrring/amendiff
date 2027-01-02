"""The whole way to a PDF, on made-up papers. Needs pdflatex and mutool; skipped without them.

Run with: python3 -m unittest discover -s tests
"""
from __future__ import annotations

import base64
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from typing import Unpack
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

import made

from amendiff import engine, pdf, pictures, pipeline, repair, report
from amendiff.check import in_colour, source_kept
from amendiff.marks import ADDED, DELETED
from amendiff.report import LIST_HEAD
from amendiff.tex import ENGINES, Tex, labels, overfull, pages

TOOLS = all(shutil.which(x) for x in ('pdflatex', 'mutool'))
FONT = 'HaranoAjiMincho-Regular.otf'

PIXEL = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='  # a picture
OTHER = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNoAAAAggCBd81ytgAAAABJRU5ErkJggg=='


def poisoned(d: Path, count: int, step: int) -> tuple[pipeline.Result, list[engine.Edit]]:
    """A short document with this many marks compared in d/work. Every step-th one cannot compile at any level. It is run some
    forty times, so it loads no package: with a made-up paper this took a fifth of the time of all build tests."""
    for name, word in (('old.tex', ''), ('new.tex', ' green')):
        (d / name).write_text('\\documentclass{article}\n\\begin{document}\n' + ''.join(f'The{word} valley {n} is $x_{n}$ miles long.\n\n' for n in range(count)) + '\\end{document}\n', encoding='utf-8')
    r = pipeline.prepare(d / 'old.tex', d / 'new.tex', d / 'work')
    victims = r.marks[::step]
    for e in victims:
        at, levels = e.pieces[0]
        e.pieces[0] = engine.Piece(at, tuple('\\TCcannotcompile ' + x for x in levels))
    return r, victims


def marked(d: Path, old: str, new: str, **how: Unpack[pipeline.How]) -> pipeline.Result:
    (d / 'old.tex').write_text(old, encoding='utf-8')
    (d / 'new.tex').write_text(new, encoding='utf-8')
    return pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', **how)


# The same page as without it. What is drawn over a page began at another corner, and was off the page in 2 of 8 papers (2026-12-29).
OFFSET = '\\hoffset=-1in\\voffset=-1in\\advance\\oddsidemargin1in\\advance\\topmargin1in\n'


def bars(file: Path, page: int = 1) -> list[tuple[float, float]]:
    """The bars in the margins of a page: where each begins, and how high it is."""
    trace = subprocess.run(['mutool', 'draw', '-F', 'trace', str(file), str(page)], capture_output=True, text=True, check=True, encoding='utf-8').stdout
    filled = re.finditer(r'<fill_path [^>]*transform="1 0 0 -1 (\S+) \S+">\s*<moveto x="0" y="0"/>\s*<lineto x="1\.19\d*" y="0"/>\s*<lineto x="1\.19\d*" y="([\d.]+)"/>', trace)
    drawn = re.finditer(r'<stroke_path linewidth="1\.19\d*"[^>]*transform="1 0 0 -1 (\S+) \S+">\s*<moveto x="(\S+)" y="(\S+)"/>\s*<lineto x="\2" y="(\S+)"/>', trace)  # XeTeX
    return [(float(m[1]), float(m[2])) for m in filled] + [(float(m[1]) + float(m[2]), abs(float(m[4]) - float(m[3]))) for m in drawn]


def numbers(page: pdf.Page) -> list[tuple[int, float, float]]:
    """The numbers of the lines of a page: number, the side where it is next to the text, and height."""
    out: list[tuple[str, float, float, float]] = []
    for g in page.glyphs:
        if g.text.isdigit() and g.colour == (.55,):
            if out and abs(out[-1][3] - g.y) < .1 and g.x - out[-1][2] < 1:
                out[-1] = (out[-1][0] + g.text, out[-1][1], g.x + g.width, g.y)
            else:
                out.append((g.text, g.x, g.x + g.width, g.y))
    return [(int(n), round(b if a < page.box[2] / 2 else a, 1), y) for n, a, b, y in out]


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Marks(unittest.TestCase):
    """What a mark prints, in the text, a formula, a link or an algorithm."""

    def test_the_wave_stands_at_one_height_under_text_and_common_subscripts(self) -> None:
        # It went down for an index j and stayed for an i, since the limit was 3 pt at any size of the text.
        common, deep = ('$x$', '$u_h$', '$x_j$', '$w_{ij}$'), ('$\\frac{h}{q_j}$', '$\\sum_{j=1}^n$')
        boxes = ('words', *common, *deep)
        for size in ('10pt', '11pt', '12pt'):
            with self.subTest(size), tempfile.TemporaryDirectory() as t:
                lines = ''.join(f'\\setbox0\\hbox{{{"" if x == "words" else chr(92) + "sbox" + chr(92) + "TC@held{" + x + "}" + chr(92) + "TC@level{" + chr(92) + "dp" + chr(92) + "TC@held}"}'
                                f'\\setbox2\\hbox{{\\TC@ripple\\TC@low}}\\typeout{{LOW \\the\\dp2}}}}\n' for x in boxes)
                (Path(t) / 'a.tex').write_text(f'\\documentclass[{size}]{{article}}\n{engine.definitions()}\n\\begin{{document}}\\makeatletter\n{lines}\\end{{document}}\n', encoding='utf-8')
                out = subprocess.run(['pdflatex', '-interaction=nonstopmode', 'a'], cwd=t, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL).stdout
                low = [float(x) for x in re.findall(r'LOW ([\d.]+)pt', out)]
                self.assertEqual(len(low), len(boxes), out[-1500:])
                self.assertEqual(len(set(low[:-len(deep)])), 1, low)
                self.assertGreater(min(low[-len(deep):]), low[0] + 1)

    def test_planted_changes_are_printed_in_the_colour_of_their_mark(self) -> None:
        for seed in (1, 2, 3, made.FRESH):
            planted, shown, wrong, _, _ = made.check(seed)
            self.assertEqual((shown, wrong), (planted, []), f'seed {seed}')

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

    def test_a_long_piece_is_broken_over_lines_and_set_once(self) -> None:
        # ulem sets a formula or a command as one box. A piece that was measured in one box and set again counted twice:
        # "Case 2" for "Case 1", and the short form of an acronym in place of the long one.
        old = ('\\documentclass[twocolumn]{article}\n\\usepackage[hidelinks]{hyperref}\n\\newcounter{k}\n'
               '\\newcommand{\\case}[1]{\\stepcounter{k}Case \\arabic{k} of the long list of all the cases that we know: #1}\n'
               '\\newcommand{\\remark}[1]{#1\\footnote{A remark on #1.}}\n\\begin{document}\nWe begin here. The last\\footnote{Old.} word.\n\\end{document}\n')
        new = old.replace('here.', 'here, at \\url{https://example.org/a/very/long/address/of/a/page/that/must/break/somewhere.html} with \\case{one}, '
                          'the \\remark{stability} and $a_1 + a_2 + a_3 + a_4 + a_5 + a_6 + a_7 + a_8 + a_9 + a_{10} = b_1 + b_2 + b_3$.')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, new)
            printed = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[0].glyphs)
            wide = [float(x) for x in re.findall(r'Overfull .hbox .([0-9.]+)pt', (r.tex.d / 'marked.log').read_text(errors='replace', encoding='utf-8'))]
        self.assertEqual((r.errors, r.faults, r.pages), ([], [], []))
        for said in ('Case1of', '1Aremarkonstability.', '2Old.'):
            self.assertIn(said, printed.replace(' ', ''))
        self.assertLess(max(wide, default=0), 20)

    def test_a_mark_keeps_a_last_blank_and_the_numbers_of_its_notes(self) -> None:
        # TeX drops the last blank of a paragraph, and two notes that were kept back both had the number of the last one.
        # Line numbers put a penalty behind every paragraph, and no formula had a line under it (review of 2026-12-28).
        old = ('\\documentclass{article}\n\\usepackage{lineno}\\linenumbers\n\\newcommand{\\Sec}{Section~}\n'
               '\\newcommand{\\both}[1]{#1\\footnote{Of old.}\\footnote{Of new.}}\n\\begin{document}\n\\section{One}\\label{s}\nWe begin.\n\nThen it ends.\n\\end{document}\n')
        new = old.replace('begin.', 'begin with $q$, \\Sec\\ref{s}, here.').replace('ends.', 'ends by \\both{all}.')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, new)
            glyphs = [g for g in pdf.read(r.tex.d / 'marked.pdf')[0].glyphs if g.text.strip()]
        printed = ''.join(g.text for g in glyphs)
        self.assertEqual((r.errors, [e.level for e in r.marks]), ([], [0, 1]))
        self.assertRegex(printed, '1Ofold.*2Ofnew')
        before, number = glyphs[printed.index('Section1,') + 6:][:2]
        self.assertGreater(number.x - before.x - before.width, 2)

    def test_a_mark_loses_nothing_that_is_not_one_line(self) -> None:
        old = '\\documentclass{article}\n\\usepackage{amsmath}\n\\newcommand{\\own}[1]{#1}\n\\begin{document}\nWe begin here.\n\\end{document}\n'
        new = old.replace('begin here', 'begin \\own{with \\begin{align*} a&=b \\end{align*} and then} here')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, new)
            printed = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[0].glyphs)
        self.assertEqual((r.errors, r.faults, r.pages), ([], [], []))
        self.assertIn('Webeginwitha=bandthenhere.', printed.replace(' ', ''))

    def test_a_mark_with_a_number_stands_in_an_optional_argument(self) -> None:
        # The number was in brackets, whose end was taken for that of the argument: 122 marks were lowered in 8 papers, and
        # 44 before (2026-12-29).
        text = ('\\documentclass{article}\n\\newtheorem{thm}{Theorem}\n\\begin{document}\n\\begin{thm}[The %s case of $x_%s$]\nWords.\n\\end{thm}\n'
                '\\begin{description}\\item[The %s one] Text.\\end{description}\nBy \\cite[Lemma %s]{a}.\n'
                '\\begin{thebibliography}{9}\\bibitem{a} One.\\end{thebibliography}\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), text % ('small', '1', 'first', '3'), text % ('large', '2', 'second', '4'))
            told = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[-1].glyphs)
        self.assertEqual((r.errors, r.pages, r.rounds, [e.level for e in r.marks]), ([], [], 1, [0] * 8))
        self.assertIn('l.1:smalllarge', told)
        self.assertIn('l.2:firstsecond', told)

    def test_marks_leave_the_line_its_breaks(self) -> None:
        # Each of these ran off the page in a paper: the class has a \\sout of its own, a box; formulas that cannot be broken leave
        # few places for a break; a deleted formula is wider than the line; the head of a page has the old title and the new one.
        text = 'The method keeps the mass and the order of the scheme at every step of time and in every cell of the mesh. '
        maths = ' and '.join('$\\left(' + '+'.join(['u^2'] * n) + '\\right)$' for n in (6, 9, 7, 5, 9, 6, 8, 9, 7)) + '. '
        long = ' + '.join(f'\\int_0^T u_{{{n}}}(t,x)\\,dt' for n in range(9))
        wide = f'\\[{long}\\]\nand\n\\[\\begin{{aligned}}{long}\\\\ &= 0.\\end{{aligned}}\\]\n'  # the first is broken, the second made smaller
        head = '\\documentclass{article}\n\\usepackage{amsmath,graphicx}\n\\usepackage[normalem]{ulem}\n\\def\\sout#1{\\hbox{#1}}\n\\pagestyle{myheadings}\n\\begin{document}\n'
        old = head + '\\markright{A long title that the first version of this document had}\nWords.\n\n' + text * 4 + '\n\nMore words.\n' + wide + '\nLast words.\n\\end{document}\n'
        new = head + '\\markright{Another title of the same length for the second version}\nWords.\n\nMore words.\n\nWith ' + maths + 'Last words.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, new)
            self.assertEqual((r.errors, r.faults, [e.shown for e in r.marks if e.kind == 'del'].count(False)), ([], [], 0))
            log = (Path(t) / 'work/marked.log').read_text(errors='replace', encoding='utf-8')
            self.assertEqual([x for x in re.findall(r'Overfull .hbox \(([\d.]+)pt', log) if float(x) > 5], [])

    def test_a_heading_before_a_deletion_is_not_printed_as_deleted(self) -> None:
        # amsart prints the heading of a subsection when the text after it begins, and that was inside the mark.
        source = '\\documentclass{amsart}\n\\begin{document}\n\\subsection{Kept heading}\n%sThe text goes on.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), source % 'Gone words stood here. ', source % '')
            self.assertEqual((r.errors, len(r.marks), r.faults + r.pages), ([], 1, []))

    def test_a_link_in_a_mark_has_the_colour_of_the_mark(self) -> None:
        # A deleted citation in the colour of links looked like one that is still there.
        # With ocgcolorlinks a link is a box, whose end was left alone, and the repair took the marks out.
        source = ('\\documentclass{article}\n\\usepackage[%s]{hyperref}\n\\begin{document}\nWords%s.\n\\begin{thebibliography}{9}\n'
                  '\\bibitem[Gone]{x} One.\\bibitem[Come]{y} Two.\n\\end{thebibliography}\n\\end{document}\n')
        for name, option in [(x, 'colorlinks') for x in ENGINES if shutil.which(x)] + [('pdflatex', 'ocgcolorlinks')]:
            with self.subTest(name, option=option), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), source % (option, ' of \\cite{x}'), source % (option, ' in \\cite{y}'), engine=name)
                glyphs = pdf.read(r.tex.d / 'marked.pdf')[0].glyphs
                self.assertEqual(r.errors, [])
                for letter, colour in (('G', (176, 58, 72)), ('C', (38, 96, 164))):
                    first = next(g for g in glyphs if g.text == letter)
                    self.assertEqual(tuple(round(255 * x) for x in first.colour), colour)

    def test_the_marks_have_the_colours_that_are_asked_for(self) -> None:
        # The pages are read back by the colour: with the usual ones a deleted word is reported as one that is there by mistake.
        page = '\\documentclass{article}\n\\begin{document}\nThe bound is %s here, and $x = %s$ too.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % ('GGG', 'a + b'), page % ('CCC', 'a + d'), colours=((39, 71, 98), (165, 107, 122)))
            self.assertEqual((r.errors, r.faults + r.pages), ([], []))
            seen = {(g.text, tuple(round(255 * x) for x in g.colour)) for g in pdf.read(r.tex.d / 'marked.pdf')[0].glyphs if g.text in 'GCbd' and any(g.colour)}
            self.assertEqual(seen, {(x, (39, 71, 98)) for x in 'Cd'} | {(x, (165, 107, 122)) for x in 'Gb'})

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
            found = subprocess.run(['kpsewhich', *needs], capture_output=True, text=True, check=False, encoding='utf-8').stdout.splitlines()
            if not shutil.which(name) or len(found) < len(needs):
                continue
            old = f'{preamble}\n\\begin{{document}}\n{begin}{text}。\n{end}\\end{{document}}\n'
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), old, old.replace('を保つ', 'を保つ' + 'その方法はこれまでの研究では必要であった手直しを全く必要としない' * 2))
                self.assertEqual((r.errors, [x for x in r.pages if 'list' in x]), ([], []))  # it stands before \end{CJK}
                self.assertEqual(overfull(r.tex.d / 'marked.log'), [])
                self.assertEqual((r.tex.engine, len(r.marks), r.unmarked), (name, 1, 0))

    def test_an_algorithm_is_marked_in_its_lines(self) -> None:
        # Its lines came and went as one block in colour (14 of the 71 papers). A deleted line has no number, so the others
        # keep theirs, and the words that TeX prints for a new command, such as "if", have the colour as well.
        old = (r'\caption{Search}\label{alg}\begin{algorithmic}[1]\Require some numbers\For{each of them}\State this one goes away' '\n' r'\State look at it \Comment{slow}' '\n'
               r'\EndFor\State \textbf{return} the last \label{end}' '\n' r'\end{algorithmic}')
        new = (old.replace(r'\State this one goes away' '\n', '').replace('slow', 'fast').replace(r'\EndFor', r'\If{it is large}\State stop here' '\n' r'\Else\State go on' '\n' r'\EndIf\EndFor'))
        lined = (r'\caption{Search}\label{alg}\KwIn{some numbers}\For{each of them}{this one goes away\;look at it\tcp*{slow}}' '\n' r'\Return the last\label{end}\;')
        lines = (lined.replace(r'this one goes away\;', '').replace(r'{slow}}', '{fast}\n' r'\eIf{it is large}{stop here\;}{go on\;}}'))
        plain = r'deleted "this one goes away"; "slow" changed to "fast"; added "if it is large"; added "stop here"; added "%sgo on"'
        capitals = re.compile(r'\\(Require|For|State|Comment|EndFor|If|Else|EndIf)(?![A-Za-z])')
        for package, a, b in (('algpseudocode', old, new), ('algpseudocodex', old, new), ('algorithmic', *(capitals.sub(lambda m: m[0].upper(), x) for x in (old, new))),
                              ('algorithm2e', lined, lines)):
            extra = '' if package == 'algorithm2e' else ',algorithm'
            page = f'\\documentclass{{article}}\n\\usepackage{{{package}{extra}}}\n\\begin{{document}}\nThe text before it.\n\\begin{{algorithm}}\n%s\n\\end{{algorithm}}\nIn line~\\ref{{end}} it ends.\n\\end{{document}}\n'
            with self.subTest(package), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), page % a, page % b)
                listed = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
                self.assertEqual((r.errors, r.unmarked, r.faults + r.pages, [e.level for e in r.marks if e.level]), ([], 0, [], []))
                self.assertIn(plain % ('' if extra == '' else 'else"; added "'), listed)
                self.assertEqual(*(labels(r.tex.d / f'{job}.aux')['end'] for job in ('TCclean', 'marked')))
                # A block that goes gives the lines around it another meaning: the old algorithm stands below the new one.
                shutil.rmtree(r.tex.d)
                r = marked(Path(t), page % b, page % a)
                self.assertEqual((r.errors, r.unmarked, r.faults + r.pages, [e.level for e in r.marks if e.level]), ([], 0, [], []))
                self.assertIn('- p. 1: Algorithm 1 changed in many places; its old form follows it', (r.tex.d / 'changes.md').read_text(encoding='utf-8'))
                self.assertEqual(*(labels(r.tex.d / f'{job}.aux')['end'] for job in ('TCclean', 'marked')))

    def test_old_macros_print_in_deleted_text_wherever_they_were_defined(self) -> None:
        # A macro that moved into a style file, or that the old version had defined anew, is not to be defined a second time in
        # the marked file: that error takes out all marks.
        letters = {'moved': 'qa', 'twice': 'qb', 'outside': 'qc', 'styled': 'qd', 'second': 'qe', 'silent': 'qf', 'vec': 'qg', 'chosen': 'qi', 'bare': 'qj', 'signed': 'qk'}
        of = {name: f'\\mathrm{{{x}}}' for name, x in letters.items()}
        moved = f'\\newif\\ifmine\\minetrue\n\\newcommand{{\\moved}}{{\\ifmine {of["moved"]}\\else no\\fi}}\n'
        old = (moved + f'\\newcommand{{\\twice}}{{no}}\n\\renewcommand{{\\twice}}{{{of["twice"]}}}\n\\newcommand{{\\inner}}{{{of["outside"]}}}\n\\newcommand{{\\outside}}{{\\inner_h}}\n'
               f'\\def\\first{{no}}\\def\\second{{{of["second"]}}}\n\\newcommand{{\\silent}}{{\\relax{of["silent"]}}}\n\\renewcommand{{\\vec}}[1]{{\\mathbf{{#1}}}}\n\\usepackage{{mathtools}}\n\\newcommand{{\\far}}{{\\mathrm{{qh}}\\coloneqq 1}}\n'
               f'\\newcommand{{\\option}}[2][{of["chosen"]}]{{#1#2}}\n\\newcommand{{\\chosen}}{{\\option{{x}}}}\n\\newcommand{{\\within }}{{{of["bare"]}}}\n\\newcommand\\bare\\within\n\\def\\mk#1#2{{#2}}\\newcommand{{\\signed}}{{\\mk@{{{of["signed"]}}}}}\n')
        page = '\\documentclass{article}\n%s\\begin{document}\nIt begins here.\n\n%sIt ends %s.\n\\end{document}\n'
        gone = ''.join(f'A sentence on ${f"{chr(92)}vec{{{x}}}" if name == "vec" else chr(92) + name}$ goes.\n\n' for name, x in [*letters.items(), ('far', 'qh')])
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for name, style in (('old', f'\\newcommand{{\\styled}}{{{of["styled"]}}}\n'), ('new', moved)):
                (d / name).mkdir()
                (d / name / f'{name}style.sty').write_text(style, encoding='utf-8')
            (d / 'old/p.tex').write_text(page % ('\\usepackage{oldstyle}\n' + old, gone, 'there'), encoding='utf-8')
            (d / 'new/p.tex').write_text(page % ('\\usepackage{newstyle}\n% \\newcommand{\\silent}{no}\n', '', 'now'), encoding='utf-8')
            r = pipeline.mark(d / 'old/p.tex', d / 'new/p.tex', d / 'work', with_list=False)
            red = ''.join(g.text for p in pdf.read(d / 'work/marked.pdf') for g in p.glyphs if in_colour(g, DELETED))
        self.assertEqual((r.errors, r.pages), ([], []))
        for name, x in letters.items():
            self.assertIn(x, red, name)
        self.assertNotIn('no', red)
        # \\coloneqq is of a package that the new version does not load: nothing can print it, and the list has the sentence.
        self.assertNotIn('qh', red)

    def test_a_definition_comes_back_as_it_is_written(self) -> None:
        # A comment takes the end of its line with it. Without the comments that end is a blank, and an empty line a new paragraph.
        source = '\\newcommand{\\eg}[1][%\n ]{%\n  % for {example\n  e.g.%\n}'
        self.assertEqual(dict(engine.defined(f'% \\newcommand{{\\eg}}{{no}}\n{source}\nAnd more.')), {'\\eg': source})

    def test_a_percent_sign_in_deleted_text_hides_no_macro(self) -> None:
        # The text of all marks is searched at once, and a comment that one of them seems to begin would go on through the others.
        known = {'\\eg': '\\newcommand{\\eg}{e.g.% \\ie\n}', '\\ie': '\\newcommand{\\ie}{i.e.}'}
        self.assertEqual(engine.needed('\\verb|%| and \\eg', known).keys(), {'\\eg'})

    def test_what_the_new_version_uses_keeps_its_meaning(self) -> None:
        # \\@ifundefined says of a command that means \\relax that it is not defined.
        page = '\\documentclass{article}\n%s\n\\begin{document}\nIt begins.\n\n%sAnd so $\\rev{y}$ is %s.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'old.tex').write_text(page % ('\\newcommand{\\rev}[1]{\\mathrm{zz}#1}', 'We have $\\rev{x}$ here.\n\n', 'old'), encoding='utf-8')
            (d / 'new.tex').write_text(page % ('\\let\\rev\\relax', '', 'new'), encoding='utf-8')
            r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False)
            printed = ''.join(g.text for p in pdf.read(d / 'work/marked.pdf') for g in p.glyphs)
        self.assertEqual(r.errors, [])
        self.assertIn('Andsoyis', printed)

    def test_a_name_that_ends_in_xspace_keeps_the_blank_before_a_mark(self) -> None:
        # \\xspace looks at what follows, and expanded the mark up to its brace, before which it sets no blank: "Foocarefully"
        # (seen in an algorithm, 2026-12-29; 5 of the 71 papers load the package). Before a comma it sets none.
        old = '\\documentclass{article}\n\\usepackage{xspace}\n\\newcommand{\\ours}{Foo\\xspace}\n\\begin{document}\nWe use \\ours here, and \\ours works well for us.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('\\ours here', '\\ours with care here').replace('\\ours works', '\\ours, too, works'))
            words = subprocess.run(['mutool', 'draw', '-q', '-F', 'txt', '-o', '-', str(r.tex.d / 'marked.pdf'), '1'], capture_output=True, text=True, check=True, encoding='utf-8').stdout
        self.assertIn('Foo with care here', ' '.join(words.split()))
        self.assertIn('Foo, too,', ' '.join(words.split()))

    def test_what_a_mark_holds_does_not_end_its_argument(self) -> None:
        # Each gave an error at the end of the file: the percent sign of an address began a comment, and a control blank at
        # the end of a formula lost its blank, so that its backslash took the brace of the mark (2603.01430, 2603.01709).
        link = 'See \\href{https://example.org/a%%2Fb}{the %s page} and \\url{https://example.org/%s%%20c}.\n'
        text = ('\\documentclass{article}\n\\usepackage{hyperref,amsmath}\n\\begin{document}\nWords that stay.\n%s\n'
                '\\begin{tabular}{ll}\nOne & \\url{https://example.org/%s%%20d} \\\\\nTwo & 2 \\\\\n\\end{tabular}\n\nThe end %s here.\n\\end{document}\n')
        for old, new in ((link % ('first', 'one'), ''), ('', link % ('first', 'one')), (link % ('first', 'one'), link % ('second', 'two')), ('\\[ a = b\\ \\]\n', ''), ('So \\(x + y\\ \\).\n', 'So \\(x\\).\n')):
            with self.subTest(old=old, new=new), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), text % (old, 'one', 'is'), text % (new, 'two', 'is not'))
                self.assertEqual((r.errors, r.rounds, [e for e in r.marks if e.level]), ([], 1, []))

    def test_without_the_list_the_pdf_ends_with_the_document(self) -> None:
        drawn = '\\begin{tikzpicture}\\node {%s};\\end{tikzpicture}'
        text = '\\documentclass{article}\n\\usepackage{tikz}\n\\begin{document}\nIt has %s words.\n\n%s\n\n%s\n\nThe end.\n\\end{document}\n'
        for deletions, told in ((True, 'Ithasfewmanywords.beta[picturedeleted]Theend.'), (False, 'Ithasmanywords.betaTheend.')):
            with self.subTest(deletions=deletions), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), text % ('few', drawn % 'alpha', drawn % 'gamma'), text % ('many', drawn % 'beta', ''), with_list=False, deletions=deletions)
                pages, changes = pdf.read(r.tex.d / 'marked.pdf'), (r.tex.d / 'changes.md').read_text(encoding='utf-8')
                self.assertEqual((r.errors, r.faults, r.pages, r.unmarked, len(pages), len(bars(r.tex.d / 'marked.pdf'))), ([], [], [], 0, 1, 1))
                self.assertEqual(''.join(g.text for g in pages[0].glyphs if g.colour != (.55,)).replace(' ', ''), told + '1')
                self.assertEqual(list(r.tex.d.glob('pictures-*.pdf')), [])
                self.assertIn('a picture changed\n', changes)
                self.assertNotIn('at the end', changes)

    def test_nothing_is_called_unmarked_that_is_marked(self) -> None:
        # What a macro or a reference prints is not in the source of its mark, a list of references can stand in the document
        # beside a .bbl file, and without deletions nothing says what is gone (review of 2026-12-28).
        old = ('\\documentclass{article}\n\\usepackage{hyperref,cleveref}\n\\newcommand{\\sys}{FastSolver}\n\\begin{document}\n\\section{One}\\label{a}\nSome older words.\n'
               '\\begin{thebibliography}{9}\\bibitem[Abel]{x} One.\\end{thebibliography}\n\\end{document}\n')
        new = old.replace('older words.', 'words on \\sys{}, by \\cref{a} and \\cite{x}.').replace('One.\\end', 'Two.\\end')
        for deletions in (True, False):
            with self.subTest(deletions=deletions), tempfile.TemporaryDirectory() as t:
                (Path(t) / 'new.bbl').write_text('\\begin{thebibliography}{9}\\bibitem{y} Of another day.\\end{thebibliography}\n', encoding='utf-8')
                r = marked(Path(t), old, new, deletions=deletions)
                self.assertEqual((r.errors, r.faults, r.pages), ([], [], []))

    def test_faults_that_give_no_error_are_reported(self) -> None:
        page = '\\documentclass{article}\n%s\\begin{document}\n%s\n\\end{document}\n'
        row = ' & '.join(f'%s{x}aaaa' for x in 'abcdefgh')
        table = page % ('', '\\noindent\\begin{tabular}{llllllll}\n' + row + '\n\\end{tabular}')
        ended = page % ('\\newcommand{\\finish}{\\end{document}}\n', 'Some %s words.\n\\finish')
        for name, old, new, said in (
            ('a table that the marks make wider than the page', table % (('old',) * 8), table % (('new',) * 8), 'off the page in marked.pdf on p. 1'),
            ('a list behind the end of the document', ended % 'old', ended % 'new', 'the list of changes is not in marked.pdf'),
        ):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), old, new)
                self.assertEqual(r.errors, [])
                self.assertIn(said, ' '.join(r.pages))
                self.assertIn(said, (r.tex.d / 'changes.md').read_text(encoding='utf-8'))

    def test_the_example_of_the_readme(self) -> None:
        examples = Path(__file__).resolve().parents[1] / 'examples'
        with tempfile.TemporaryDirectory() as t:
            r = pipeline.mark(examples / 'old.tex', examples / 'new.tex', Path(t) / 'work')
            letters = [Counter(g.text for p in pdf.read(x) for g in p.glyphs if g.colour != (.55,)) for x in (examples / 'marked.pdf', r.tex.d / 'marked.pdf')]  # without the numbers of the lines
            self.assertEqual(letters[0], letters[1], 'examples/ has the results of another state of the program')
            listed = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
            self.assertEqual((r.errors, r.unmarked, r.faults + r.pages), ([], 4, []))  # the beginnings of a theorem and of its proof, and the line with the columns of the table, old and new
            self.assertEqual(labels(r.tex.d / 'marked.aux'), {'law': '1', 'data': '2', 'jump': '1', 'speed': '3', 'lax': '4', 'solution': '2', 'fan': '5', 'plane': '1', 'scheme': '6', 'flux': '7', 'run': '1', 'errors': '1'})
            self.assertIn('deleted "[formula (4)]"', listed)  # the number that the deleted formula had
            self.assertIn('[formula (7)]: added "$\\max', listed)  # the second row of an align, which begins with (6)
            for x in ('[formula (3)]: "$-$" changed to "$+$"', '"0.0014" changed to "0.0041"', 'Figure 1 changed, both are shown at the end', 'deleted "R. Courant', '"1999" changed to "2009"'):
                self.assertIn(x, listed)

    def test_the_letters_of_a_pdf_are_those_that_mutool_reads(self) -> None:
        examples = Path(__file__).resolve().parents[1] / 'examples'
        for name in filter(shutil.which, ENGINES):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = pipeline.mark(examples / 'old.tex', examples / 'new.tex', Path(t) / 'work', engine=name, with_list=False)  # at its end stand pictures, which pdf.read() leaves out
                read = ''.join(g.text for page in pdf.read(r.tex.d / 'marked.pdf') for g in page.glyphs)
                other = subprocess.run(['mutool', 'draw', '-q', '-F', 'txt', str(r.tex.d / 'marked.pdf')], capture_output=True, text=True, check=True, encoding='utf-8').stdout
                for x, y in pdf.LIGATURES.items():
                    other = other.replace(x, y)
                letters = [sorted(c for c in s if c.isascii() and c.isalpha()) for s in (read, other)]
                self.assertGreater(len(letters[1]), 500)
                self.assertEqual(*letters)


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Listed(unittest.TestCase):
    """The list of changes, in the PDF and in changes.md."""

    def test_the_list_in_the_pdf_leaves_nothing_out(self) -> None:
        # It said "(and 4 more)" of a paragraph, and of the changes without a mark only how many there are, although who
        # gets the PDF does not have changes.md. A reference by a command of the document was not in it at all.
        source = ('\\documentclass{article}\n\\newcommand{\\ours}[1]{Theorem~\\ref{#1} of ours}\n\\begin{document}\n\\section{One}\\label{a}\n'
                  '%s\n\n\\begin{%s}\\item See %s.\\end{%s}\n\\end{document}\n')
        words = 'alpha beta gamma delta epsilon zeta eta theta iota kappa lambda omega'.split()
        old = source % (' stays '.join(words), 'itemize', 'nothing', 'itemize')
        new = source % (' stays '.join(x.upper() for x in words), 'enumerate', '\\ours{a}', 'enumerate')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, new, source_changes=True)
            listed = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[-1].glyphs).partition('Changes')[2]
        self.assertEqual((r.errors, r.unmarked), ([], 2))
        for said in (*words, *(x.upper() for x in words), 'nothingTheorem1ofours', 'p.1,Section1:-\\begin{itemize}+\\begin{enumerate}'):
            self.assertIn(said, listed.replace(' ', ''))

    def test_the_list_names_what_a_reference_leads_to(self) -> None:
        # It had the number alone, [?] for a citation of biblatex, and the source of a line of an algorithm.
        page = ('\\documentclass{article}\n\\usepackage{amsmath}\n\\usepackage[backend=biber]{biblatex}\n\\begin{filecontents}[overwrite]{own.bib}\n@book{a_b, author={Abel, A.}, title={One}, year=2001}\n'
                '@book{c, author={Beck, B.}, title={Two}, year=2002}\n\\end{filecontents}\n\\addbibresource{own.bib}\n\\usepackage[ruled]{algorithm2e}\n\\usepackage{hyperref}\n'
                '\\newtheorem{thm}{Theorem}\n\\begin{document}\n\\section{One}\\label{s}\n\\begin{thm}\\label{t} Words. \\end{thm}\n\\begin{equation}\\label{e_1} a=b \\end{equation}\n'
                'We cite \\cite{a_b} and \\cite{c}.\n\nWe see %s in this line.\n\n\\begin{algorithm}[H]\n$x=1$\\;\n\\lIf{%s}\n\\end{algorithm}\n'
                '\\printbibliography\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % ('\\autoref{s} and \\cite{c}', '$x>0$ and \\eqref{e_1} is true for the first of the numbers}{stop'), page % ('\\autoref{t}, \\autoref{e_1} and \\cite[Ch. 2]{a_b}', '$x<9$ or \\eqref{e_1} holds for any other choice of the numbers}{go on'))
            self.assertEqual(r.errors, [])
            told = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
            for words in ('Section 1', '[2]', 'Theorem 1, (1)', '[1, Ch. 2]', '"$x>0$ and (1) is true for the first of ..."'):
                self.assertIn(words, told)
            self.assertNotIn('lIf', told)
            self.assertNotIn('lIf', ''.join(g.text for p in pdf.read(r.tex.d / 'marked.pdf') for g in p.glyphs))

    def test_the_list_has_only_what_changed(self) -> None:
        # Of the first of these it had one word twice, and nothing between; then what did not change was in it too (2026-12-29).
        page = ('\\documentclass{article}\n\\begin{document}\nIt is known. For %s the last player wins in each of the games here.\n\n'
                'A %s chair of the first kind in each row has a %s leg.\n\nWe count %s of %s{three} %s cases in this line of the text.\n\n'
                'Take %s [0, 1] and \\emph{%s words} here in this line of the text as well%s.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % ('$n$ even', 'wooden', 'wooden', 'some', '\\textbf', 'few', 'old', 'old', ''), page % ('even $n$', 'iron', 'iron', 'all', '\\emph', 'many', 'new', 'new', '. It ends'))
            self.assertEqual(r.errors, [])
            told = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
            pages = ''.join(g.text for p in pdf.read(r.tex.d / 'marked.pdf') for g in p.glyphs).partition('Changes')[2]
        self.assertIn('added "even"; deleted "even"', told)
        self.assertIn('"wooden" changed to "iron"; "wooden" changed to "iron"', told)
        self.assertIn('"old" changed to "new"; "old" changed to "new"', told)
        self.assertNotIn('....', pages)
        for words in ('even...even', 'woodeniron...woodeniron', 'someall...fewmany', 'oldnew...oldnew'):
            self.assertIn(words, pages)
        self.assertNotIn('of three', told)

    def test_the_list_says_which_formula(self) -> None:
        # A formula in \\(...\\), a long one, and every displayed one without a number was the word "formula" (2026-12-29).
        page = ('\\documentclass{article}\n\\usepackage{amsmath}\n\\begin{document}\nTake a point \\(%s\\) with care in this line of the text.\n\n%s'
                'Then\n\\begin{align*} g(x) &= a+b+c+d \\\\ &\\le e+%s \\end{align*}\nand\n\\begin{equation}\\label{e} u=%s+a+b+c+%s \\end{equation}\nend it.\n\\end{document}\n')
        long = '+'.join(f'a_{{{n}}}' for n in range(10, 50))
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % ('x', '', 'f', 'd', 'c'), page % ('y', f'A new line with ${long}$ in it.\n\\[ Q_c := \\sum_{{k=1}}^m y_k + 1 \\]\n', 'k', 'z', 'q'))
            self.assertEqual((r.errors, r.pages), ([], []))
            told = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
            end = pdf.read(r.tex.d / 'marked.pdf')[-1]
        for said in ('"$x$" changed to "$y$"', f'added "A new line with ${long}$ in it."', 'added "$Q_c := \\dots$"', '[formula]: "$f$" changed to "$k$"', '[formula (1)]: "$d$" changed to "$z$"; "$c$" changed to "$q$"'):
            self.assertIn(said, told)
        self.assertTrue(all(end.holds(g) for g in end.glyphs))

    def test_the_list_stands_before_the_end_that_tex_reads(self) -> None:
        # It was put behind an old draft, before the second \\end{document}, and was not in the PDF.
        text = '\\documentclass{article}\n\\begin{document}\nSome %s words.\n\\end{document}\nA draft of %s.\n\\input{draft}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), text % ('old', 'May'), text % ('new', 'June'))
            printed = ''.join(g.text for p in pdf.read(r.tex.d / 'marked.pdf') for g in p.glyphs)
            self.assertEqual((r.errors, r.pages, r.faults, r.unmarked, len(r.marks)), ([], [], [], 0, 2))
            self.assertIn('Changes', printed)
            self.assertNotIn('draft', printed)
            self.assertTrue((r.tex.d / 'marked.tex').read_text(encoding='utf-8').endswith('\n\\end{document}\nA draft of June.\n\\input{draft}\n\\end{document}\n'))

    def test_the_list_tells_two_references_apart(self) -> None:
        # Both forms of each pair were the same in the list, an address with a percent sign was cut there (review of
        # 2026-12-28). A section without a number is not named.
        old = ('\\documentclass{article}\n\\usepackage{hyperref}\n\\begin{document}\n\\section*{Notes here}\nBy \\cite[Theorem 2]{x} it holds.\n\n'
               'See \\href{https://example.org/a/long/address/of/an/article/on/balls/0022}{Lions and Jones, a long time ago}.\n\nAlso.\n'
               '\\begin{thebibliography}{9}\\bibitem{x} One.\\end{thebibliography}\n\\end{document}\n')
        link = '\\href{https://example.org/article%20on/balls}{Lions\nand others}'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('Theorem 2', 'Theorem 3').replace('0022', '0033').replace('Also', f'Also {link}'))
            listed = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[-1].glyphs).partition('Changes')[2]
            markdown = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
        for said in ('p.1,l.2:[1,Theorem2][1,Theorem3]', 'balls/0022}', 'balls/0033}'):
            self.assertIn(said, listed)
        self.assertIn(' '.join(link.split()), markdown)

    def test_the_list_is_tried_before_the_last_run(self) -> None:
        # In 7 of 8 papers a change did not compile in the list, away from its place, and each time the whole document ran again.
        text = '\\documentclass{article}\n\\newcommand{\\leave}{\\egroup\\begin{center}}\n\\newcommand{\\name}[1]{\\textsf{#1}}\n\\begin{document}\nIt is in %s here.\n\nSee \\name{%s} too.\\typeout{STRETCH \\the\\emergencystretch}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t, mock.patch.object(Tex, 'run', autospec=True, side_effect=Tex.run) as run:
            r = marked(Path(t), text % ('Physics', 'Abel'), text % ('Physics, {\\emph Journal of Physics}', 'Beck'))
            last = [x for x in run.call_args_list if x.args[1] == 'TCmarked' and not x.kwargs]
            listed = (r.tex.d / 'marked.tex').read_text(encoding='utf-8').partition(LIST_HEAD)[2]
            self.assertEqual((r.errors, r.faults, r.pages, len(last)), ([], [], [], 1))
            self.assertIn('\\char92{}emph}', listed)
            self.assertIn('\\TCadd{\\mbox{\\name{Beck}}}', listed)
            # One that leaves its box open, or ends more than it began, does not spoil the next ones.
            items = [('add', x) for x in ('\ue000\\leave\ue001', '\ue000\\name{Beck}\ue001', 'so \ue002${$\ue003', '\ue002$x_1$\ue003', '\ue000\\emph\ue001', 'words')]
            plain = report.number(r.tex, text % ('two', 'Beck'), [], r.extra, [report.Entry(report.NOWHERE, items)])
            self.assertEqual([plain.get(x, 0) for x in items], [1, 0, 2, 0, 1, 0])
            self.assertEqual(pages(r.tex.d, 'TCnumbered')[5], 1)
            self.assertIn('\nSTRETCH 0.0pt\n', (r.tex.d / 'TCnumbered.log').read_text(encoding='utf-8'))  # as in the new version, and not as the marks need it

    def test_a_page_in_the_list_leads_to_the_change(self) -> None:
        # The list had two page numbers in each entry, of which one was of a PDF that its reader does not have (2026-12-29).
        page = '\\documentclass{article}\n%s\n\\begin{document}\n\\section{One}\nIt begins.\n\n%s\\newpage\n\\section{Two}\nHere the %s lamp burns.\n\\end{document}\n'
        gone = 'A line of the old version that is no more in the new one.\n\n' * 60
        for name, extra in (('pdflatex', ''), ('xelatex', ''), ('lualatex', ''), ('pdflatex', '\\usepackage{hyperref}')):
            with self.subTest(name + extra), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), page % (extra, gone, 'green'), page % (extra, '', 'yellow'), engine=name)
                self.assertEqual((r.errors, r.pages), ([], []))
                self.assertIn('- p. 2, Section 2: "green" changed to "yellow"', (r.tex.d / 'changes.md').read_text(encoding='utf-8'))
                file = str(r.tex.d / 'marked.pdf')
                text = [''.join(g.text for g in p.glyphs) for p in pdf.read(r.tex.d / 'marked.pdf')]
                there = next(k for k, x in enumerate(text, 1) if 'lampburns' in x)
                self.assertGreater(there, 2)
                self.assertIn(f'p.{there},l.2:greenyellow', text[-1])
                shown = [subprocess.run(['mutool', 'show', file, x], capture_output=True, text=True, check=True, encoding='utf-8').stdout for x in ('pages', 'grep')]
                objects = {m[2]: int(m[1]) for m in re.finditer(r'page (\d+) = (\d+) 0 R', shown[0])}
                links = [objects[m[1]] for m in re.finditer(r'\[\s*(\d+) 0 R\s*/XYZ null 99999 null', shown[1])]
                self.assertEqual(sorted({*links} & {there}), [there], links)

    def test_what_the_list_cannot_print_costs_no_formula(self) -> None:
        # \\verb does not stand in an argument. For one such entry every formula of the list became the word "formula", in 26
        # of the 71 evaluated papers (2026-12-28). The others are a label in a heading, which the list set again, and a
        # comment in a command, which took the rest of the line with it.
        old = ('\\documentclass{article}\n\\newcommand{\\own}[1]{#1}\n\\begin{document}\n\\section{\\label{a}One}\nSee \\ref{a}. On the set $a \\in B$ here.\n\n'
               'Then \\own{%\nall}.\n\nCall \\verb|run_all| last.\n\\end{document}\n')
        new = old.replace('all|', 'some|').replace('B$', 'C$').replace('all}', 'some}')
        with tempfile.TemporaryDirectory() as t, mock.patch.object(report, 'write_list', wraps=report.write_list) as written:
            r = marked(Path(t), old, new)
            listed = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[-1].glyphs).partition('Changes')[2]
        self.assertEqual((r.errors, r.faults + r.pages), ([], []))
        self.assertNotIn('formula', listed)
        for said in ('\\verb|run_some|', 'p.1,l.2:a∈Ba∈C', 'p.1,l.3:allsome'):
            self.assertIn(said, listed)
        self.assertEqual(written.call_count, 2)

    def test_a_change_of_a_definition_or_a_reference_is_reported(self) -> None:
        # The text stayed, so it has no mark, and the command said that there are none and no more (2026-12-28).
        source = ('\\documentclass{article}\n\\newcommand{\\method}{%s}\n\\begin{document}\n\\%s{One}\nWe use \\method{} here \\cite{abel}.\n'
                  '\\bibliographystyle{plain}\n\\bibliography{%s}\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            for name, title in (('first', 'On balls'), ('second', 'On cubes')):
                (Path(t) / f'{name}.bib').write_text(f'@misc{{abel, author = {{N. Abel}}, title = {{{title}}}, year = 2001}}\n', encoding='utf-8')
            r = marked(Path(t), source % ('Alpha', 'section', 'first'), source % ('Beta', 'subsection', 'second'))
            listed = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
        self.assertEqual([(x.kind, x.text) for x in r.missing], [('del', '\\section{...}'), ('add', '\\subsection{...}')])
        self.assertEqual((r.unmarked, listed.count('- preamble:'), listed.count('- \\newcommand{\\method}{Alpha}\n  + \\newcommand{\\method}{Beta}\n')), (4, 1, 1))
        self.assertEqual([(e.gone, e.come) for e in r.marks], [('balls', ''), ('', 'cubes')])
        self.assertEqual(r.faults, ['words that only the PDF of the old version prints, and that are neither marked nor listed: Alpha',
                                    'words that only the PDF of the new version prints, and that are neither marked nor listed: Beta'])

    def test_changed_code_is_in_the_list_line_by_line(self) -> None:
        source = '\\documentclass{article}\n\\usepackage{listings}\n\\begin{document}\nText.\n\\begin{lstlisting}\nfor x in all:\n    keep(x)\n%s    last(x)\n\\end{lstlisting}\n%s\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), source % ('    use(x_1)  # "50%"\n', ''), source % ('    use(x_2)\n    more(x)\n', '\\begin{lstlisting}\nnew\n\\end{lstlisting}\n'), source_changes=True)
            listed = [x for x in (r.tex.d / 'changes.md').read_text(encoding='utf-8').partition('LaTeX source\n')[2].splitlines() if x.strip(' `dif')]
            shown = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[-1].glyphs).replace(' ', '')
        self.assertEqual(r.errors, [])
        self.assertEqual(listed, ['- p. 1, lstlisting:', '  -     use(x_1)  # "50%"', '  +     use(x_2)', '  +     more(x)', '- p. 1, lstlisting:', '  + \\begin{lstlisting} new \\end{lstlisting}'])
        self.assertIn('p.1,lstlisting:-use(x_1)#"50%"+use(x_2)+more(x)p.1,lstlisting:+\\begin{lstlisting}new\\end{lstlisting}', shown)

    def test_the_pdf_has_changes_shown_as_source_only_when_asked(self) -> None:
        source = '\\documentclass{article}\n\\begin{document}\n%s text.\n\n\\begin{%s}\\item One.\\end{%s}\n\\end{document}\n'
        for word, asked, shown, listed in (('new', False, True, False), ('new', True, True, True), ('old', False, False, False), ('old', True, True, True)):
            with self.subTest(word=word, asked=asked), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), source % ('old', 'itemize', 'itemize'), source % (word, 'enumerate', 'enumerate'), source_changes=asked)
                end = (r.tex.d / 'marked.tex').read_text(encoding='utf-8').partition('One.')[2]
                self.assertEqual((r.errors, r.faults + r.pages), ([], []))
                self.assertEqual((LIST_HEAD in end, 'Other changes' in end), (shown, listed))
                self.assertIn('+ \\begin{enumerate}', (r.tex.d / 'changes.md').read_text(encoding='utf-8'))

    def test_a_changed_overlay_of_an_item_is_listed(self) -> None:
        # No mark shows it, and the list left it out, while the command counted it (made-up slides, 2026-12-27).
        old = '\\documentclass{beamer}\n\\begin{document}\n\\begin{frame}{T}\n\\begin{description}\n\\item<2-> A point.\n\\item<2->[Name] A point.\n\\end{description}\n\\end{frame}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('<2->', '<4->'))
            listed = (r.tex.d / 'changes.md').read_text(encoding='utf-8').splitlines()
            self.assertIn('  + \\item<4->', listed)
            self.assertIn('  + \\item<4->[', listed)

    def test_a_table_that_changed_as_a_whole_is_one_entry_of_the_list(self) -> None:
        def table(label: str, rows: str) -> str:
            return f'\\begin{{table}}[h]\\caption{{One}}\\label{{{label}}}\n\\begin{{tabular}}{{lrr}}\n{rows}\\end{{tabular}}\n\\end{{table}}\n'
        begin, end = '\\documentclass{article}\n\\begin{document}\nWords that stay as they are.\n\n', '\nMore words that stay.\n\\end{document}\n'
        first = table('t:a', 'Name & Two & One \\\\\nalpha & 7.5 & 1.5 \\\\\nbeta & 8.5 & 2.5 \\\\\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), begin + first + end, begin + first.replace(' & One', '').replace(' & 1.5', '').replace(' & 2.5', '') + '\nBetween the two.\n\n' + table('t:b', 'Case & Size \\\\\nx & 9 \\\\\n') + end)
            listed = (r.tex.d / 'changes.md').read_text(encoding='utf-8')
        self.assertEqual((r.errors, r.pages, r.faults), ([], [], []))
        self.assertIn('- p. 1: Table 1 changed in many places; its old form follows it\n', listed)
        self.assertRegex(listed, r'- p. 1: .*Table 2 is new')
        self.assertNotRegex(listed.split('## ')[0], r'alpha|1\.7|Case')
        first = table('t:a', ''.join(f'r{n} & {n}.5 \\\\\n' for n in range(9)))
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), begin + first + end, begin + first.replace('.5', '.7') + end)
            self.assertEqual((r.errors, r.pages, r.faults, (r.tex.d / 'changes.md').read_text(encoding='utf-8')), ([], [], [], '# Changes\n\n- p. 1: Table 1 changed in 9 cells\n'))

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
            listed = (r.tex.d / 'changes.md').read_text(encoding='utf-8').splitlines()
        self.assertEqual(r.errors, [])
        self.assertEqual(listed[2:4], ['- title: "An" changed to "Another"', '- p. 2: "the old value of this cell" changed to "the new value of this cell"'])
        old = ('\\documentclass{article}\n\\usepackage{algorithm}\n\\begin{document}\n\\listofalgorithms\n\\clearpage\n'
               + '\\addcontentsline{loa}{algorithm}{A step}\n' * 60 + 'The old end.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('old', 'new'))
            self.assertIn('- p. 3: "old" changed to "new"', (r.tex.d / 'changes.md').read_text(encoding='utf-8'))

    def test_words_of_a_head_are_not_told_as_missing(self) -> None:
        # A head prints the new words only. What is one is known from the limits of the text, which TeX tells in the log.
        page = '\\documentclass{article}\n\\usepackage{fancyhdr}\n\\pagestyle{fancy}\n\\lhead{The paper of %s}\n\\begin{document}\nOne.\\newpage Two.\\newpage Three %s.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for name, words in (('old', ('today', 'rivers')), ('new', ('tomorrow', 'bridges'))):
                (d / f'{name}.tex').write_text(page % words, encoding='utf-8')
            r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work')
        self.assertEqual((r.errors, r.pages, r.faults), ([], [], []))


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Lines(unittest.TestCase):
    """The page and the line of a change, and the numbers in the margin."""

    def test_the_lines_are_measured_again_when_a_page_number_moves_them(self) -> None:
        # The first run of the marked file reads that the section is on page 1, and the last one that it is on page 2.
        text = ('\\documentclass{article}\n\\usepackage{refcount}\n\\begin{document}\nFirst.\n\n\\ifnum\\getpagerefnumber{e}>1 \\vspace*{4cm}\\fi\n'
                'Some %s words.\n\n%s\\section{One}\\label{e}\nThe end.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            gone = ' '.join('abcdefghijk'[n % 11] * (n % 7 + 3) for n in range(1200))
            r = marked(Path(t), text % ('old', gone + '\n\n'), text % ('new', ''))
            page = pdf.read(r.tex.d / 'marked.pdf')[0]
        self.assertEqual((r.errors, r.pages), ([], []))
        at = next(g for g, *more in zip(page.glyphs, page.glyphs[1:], page.glyphs[2:]) if in_colour(g, ADDED) and g.text + ''.join(x.text for x in more) == 'new')
        self.assertIn(2, [n for n, _, y in numbers(page) if abs(y - at.y) < 1])

    def test_every_line_has_its_number_after_the_second_measuring(self) -> None:
        # Longer page numbers took another line, and the places of the lines were those before it: 3 of 24 had a number (review of 2027-01-01).
        text = ('\\documentclass{article}\n\\begin{document}\nAs %s as ' + '(p.~\\pageref{x}) ' * 86 + 'and then the %s end of it.\n\n' + '\\section{Part}\nIt stays.\n\n' * 5 + '\\newpage Birds sing.\n' * 7
                + '\\newpage ' + 'The river runs down here.\n\n' * 44 + '%sThe end.\\label{x}\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), text % ('old', 'old', 'Snow falls.\n\n' * 9), text % ('new', 'new', ''))
            page = pdf.read(r.tex.d / 'marked.pdf')[0]
        self.assertEqual((r.errors, r.pages), ([], []))
        self.assertIn('(p.10)', ''.join(g.text for g in page.glyphs))
        self.assertEqual([n for n, _, _ in numbers(page)], list(range(1, len({round(g.y) for g in page.glyphs if g.size > 9 and g.y > 200}) + 1)))

    def test_the_lines_are_numbered_and_the_list_names_them(self) -> None:
        # All numbers of a column stand on one vertical line, however far the text is indented, and the right column goes on
        # where the left one ends. What moved a line for its number was the blank between the number and the formula (2026-12-29).
        body = ('\\section{A title}\nPlain words of the text, then %s one.\n\\begin{itemize}\\item An item with %s in it.\\end{itemize}\n'
                '\\begin{align} a &= b + %s \\\\ c &= d \\end{align}\nMore words.\n\n%sA note\\footnote{With %s words.} here.\n\n%s\\newpage\n\nBehind it %s stands.\n')
        old = ('the first', 'one thing', 'k', 'All of this paragraph goes away.\n\n', 'few', '', 'little')
        new = ('the second', 'two things', 'm', '', 'many', '\\[ h = \\int_0^1 z\\,dz \\]\n', 'much')
        for tex, columns, offset in (('pdflatex', '', ''), ('lualatex', '', OFFSET), ('pdflatex', '[twocolumn]', OFFSET)):
            page = f'\\documentclass{columns}{{article}}\n\\usepackage{{amsmath}}\n{offset}\\begin{{document}}\n%s\\end{{document}}\n'
            with self.subTest(tex=tex, columns=columns), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), page % body % old, page % body % new, engine=tex)
                pages = pdf.read(r.tex.d / 'marked.pdf')
                told = ''.join(g.text for g in pages[-1].glyphs)
                self.assertEqual((r.errors, r.faults, r.pages), ([], [], []))
                found = [numbers(p) for p in pages[:-1]]
                self.assertEqual([[n for n, _, _ in p] for p in found], [list(range(1, 12))] if columns else [list(range(1, 11)), [1]])
                self.assertEqual(len(left := {x for p in found for _, x, _ in p if x < 300}), 1)
                self.assertAlmostEqual(min(g.x for g in pages[0].glyphs if g.colour != (.55,)) - left.pop(), 12, delta=1)
                self.assertEqual([n for p in found for n, x, _ in p if x > 300], [11] if columns else [])
                for said in ('1,l.2:firstsecond', '1,l.3:onethingtwothings', '1,l.4:[formula]km', '1,l.7:Allofthisparagraph', '1,l.9:h=', '1,l.10:fewmany', '1,l.11:littlemuch' if columns else '2,l.1:littlemuch'):
                    self.assertIn(f'p.{said}', told)
                self.assertNotIn('l.', (r.tex.d / 'changes.md').read_text(encoding='utf-8'))

    def test_what_is_one_line_and_what_is_more(self) -> None:
        # A turned table had numbers where its rows would stand if it were not turned, the rows of a scaled one were at the
        # wrong places too, a page that was nearly a table had none below it, and a large bracket had one for each piece (2026-12-29).
        rows = ' \\\\\n'.join(f'Row {n} & {n}.5 & a longer cell {n}' for n in range(40))
        few = ' \\\\\n'.join(f'Row {n} & {n}.5' for n in range(12))
        matrix = ' \\\\ '.join(f'{n} & 0' for n in range(9))
        parts = ('Plain words.\n\n', f'\\rotatebox{{90}}{{\\begin{{tabular}}{{lll}}\n{few.replace(".5", ".5 & words of a longer cell in it")}\\end{{tabular}}}}\n\nWords below it.\n',
                 f'\\scalebox{{.5}}{{\\begin{{tabular}}{{ll}}\n{few}\\end{{tabular}}}}\n\nWords below it.\n', f'\\begin{{center}}\\begin{{tabular}}{{lll}}\n{rows}\\end{{tabular}}\\end{{center}}\nWords below it.\n',
                 f'\\[ \\begin{{pmatrix}} {matrix} \\end{{pmatrix}} \\]\n')
        page = '\\documentclass{article}\n\\usepackage{amsmath,graphicx}\n\\begin{document}\n' + '\\newpage\n'.join(parts) + 'The %s end.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % 'old', page % 'new')
            pages = pdf.read(r.tex.d / 'marked.pdf')[:-1]
        self.assertEqual((r.errors, r.pages, [len(numbers(p)) for p in pages]), ([], [], [1, 2, 2, 41, 10]))
        self.assertEqual(len({x for p in pages for _, x, _ in numbers(p)}), 1)

    def test_a_document_with_line_numbers_of_its_own_gets_no_others(self) -> None:
        # With a number at each fifth line only, both stood on each other (review of 2026-12-29).
        page = '\\documentclass{article}\n\\usepackage{lineno}\\linenumbers%s\n\\begin{document}\n\\section{One}\n%s\n\nThe %s end.\n\\end{document}\n'
        words = 'Plain words of a long line that stays as it is. ' * 30
        for how in ('', '\\modulolinenumbers[5]', '\\setlength\\linenumbersep{40pt}\\modulolinenumbers[2]'):
            with self.subTest(how), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), page % (how, words, 'old'), page % (how, words, 'new'))
                pages = pdf.read(r.tex.d / 'marked.pdf')
                self.assertEqual((r.errors, r.pages, numbers(pages[0])), ([], [], []))
                self.assertIn('p.1,Section1:oldnew', ''.join(g.text for g in pages[-1].glyphs))

    def test_a_page_without_room_has_no_numbers(self) -> None:
        # They were printed over a note in the margin, and off the paper (review of 2026-12-29).
        note = '\\documentclass{article}\n%s\n\\begin{document}\nWords.\\newpage\n\\reversemarginpar\\marginpar{A note with some words in it.}Some %s words.\n\\end{document}\n'
        narrow = '\\setlength\\oddsidemargin{-70pt}'
        for set_up, counts in (('', [1, 0]), (narrow, [0, 0])):
            with self.subTest(set_up), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), note % (set_up, 'old'), note % (set_up, 'new'))
                pages = pdf.read(r.tex.d / 'marked.pdf')
                self.assertEqual((r.errors, [len(numbers(p)) for p in pages]), ([], [*counts, 0]))
                self.assertIn('p.2:oldnew', ''.join(g.text for g in pages[-1].glyphs))

    def test_the_line_of_a_change_in_two_columns(self) -> None:
        # What goes over both columns had a line of the right one, and the last page, which some classes balance when no list
        # follows, had the numbers of another layout. What a class prints at the very end comes behind the list (review of 2026-12-29).
        fill = 'Plain words of a long line that stays as it is. ' * 60
        page = ('\\documentclass[twocolumn]{article}\n\\usepackage{flushend}\n\\AtEndDocument{\\par A note that the class prints.}\n\\begin{document}\n'
                f'\\begin{{table*}}\\centering\\begin{{tabular}}{{l@{{\\hspace{{8cm}}}}l}}Row one & 1\\\\ Row two & 2\\\\ Row three & %s\\end{{tabular}}\\end{{table*}}\n{fill}\n\n{fill}\n\n{fill}\n\nThe %s end.\n\\end{{document}}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % ('3', 'old'), page % ('4', 'new'))
            pages = pdf.read(r.tex.d / 'marked.pdf')
        self.assertEqual((r.errors, r.pages), ([], []))
        listed = ''.join(g.text for p in pages for g in p.glyphs if g.colour != (.55,)).partition('Changes')[2]
        for word, colour in (('4', (.15, .38, .64)), ('new', (.15, .38, .64))):
            here = [(n, g) for n, p in enumerate(pages, 1) for g in p.glyphs if g.text == word[0] and len(g.colour) == 3 and all(abs(a - b) < .02 for a, b in zip(g.colour, colour))]
            n, at = here[0]
            line = min((x for x in numbers(pages[n - 1]) if (x[1] > pages[n - 1].box[2] / 2) == (word == 'new' and at.x > pages[n - 1].box[2] / 2)), key=lambda x: abs(x[2] - at.y))[0]
            self.assertRegex(listed, rf'p\.{n},l\.{line}:[^p]*{word}')
        self.assertIn('Anotethattheclassprints.', listed)

    def test_a_paragraph_that_was_split_or_joined_has_a_bar_and_a_line(self) -> None:
        one, two = 'The first plate cools within a minute, as the model says.', 'Nothing of the kind was seen on glass before.'
        page = f'\\documentclass[twocolumn]{{article}}\n\\begin{{document}}\n{one}%s{two}\n\n\\newpage\nWords.\n\n{one.replace("plate", "sheet")}%s{two.replace("seen", "found")}\n\\end{{document}}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % (' ', '\n\n'), page % ('\n\n', ' '))
            pages = pdf.read(file := r.tex.d / 'marked.pdf')
            self.assertEqual((r.errors, r.faults, r.pages, [(e.kind, e.shown) for e in r.marks]), ([], [], [], [('split', True), ('join', True)]))
            left, right = sorted(bars(file))
        listed = ''.join(g.text for g in pages[-1].glyphs).replace(' ', '').partition('Changes')[2]
        middle = pages[0].box[2] / 2
        self.assertTrue(left[0] < 100 and right[0] > 500, (left, right))
        for said, side in (('newparagraph:Nothingofthekind', False), ('joinedtotheparagraphbefore:Nothingofthekind', True)):
            at = next(g for k, g in enumerate(pages[0].glyphs) if (g.x > middle) == side and ''.join(h.text for h in pages[0].glyphs[k:k + 7]) == 'Nothing')
            line = min((n for n in numbers(pages[0]) if (n[1] > middle) == side), key=lambda n: abs(n[2] - at.y))[0]
            self.assertIn(f'p.1,l.{line}:{said}', listed)

    def test_a_table_that_runs_out_of_the_left_column(self) -> None:
        # The lines beside it in the right column had the numbers of its rows (review of 2026-12-29).
        rows = '\\\\ '.join(f'Row {n} & words of a row & more of these words & x' for n in range(9))
        page = f'\\documentclass[twocolumn]{{article}}\n\\begin{{document}}\n\\noindent\\begin{{tabular}}{{llll}}{rows}\\end{{tabular}}\\newpage\n%s\n\\end{{document}}\n'
        texts = ['\n\n'.join(f'Few plain words here {word}{n}.' for n in 'abcd') for word in ('old', 'new')]
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % texts[0], page % texts[1])
            listed = ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[-1].glyphs)
        self.assertEqual(re.findall(r'l\.(\d+):old', listed), ['10', '11', '12', '13'])

    def test_a_class_that_prints_at_the_end(self) -> None:
        # The run that is measured has a page more then. Its head was taken for words that only the marked file prints, and the
        # page stayed when there was no list (review of 2026-12-29).
        page = '\\documentclass{amsart}\n\\begin{document}\n\\title{A title}\\author{Anna Bel}\\address{Some Street, Town}\\maketitle\nThe %s end.\n\\end{document}\n'
        for old, count in (('old', 2), ('new', 1)):
            with self.subTest(old), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), page % old, page % 'new')
                self.assertEqual((r.errors, r.faults, r.pages, len(pdf.read(r.tex.d / 'marked.pdf'))), ([], [], [], count))

    def test_a_page_that_is_thrown_away(self) -> None:
        # TeX counts it, and the PDF does not have it: the list named the page after the right one (review of 2026-12-29).
        page = '\\documentclass{article}\n\\AddToHook{shipout/before}{\\ifnum\\value{page}=1 \\DiscardShipoutBox\\fi}\n\\begin{document}\nOne.\\newpage Two.\\newpage\nThe %s end.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % 'old', page % 'new')
            pages = pdf.read(r.tex.d / 'marked.pdf')
        self.assertEqual((r.errors, [len(numbers(p)) for p in pages]), ([], [0, 0, 0]))
        self.assertIn('p.2:oldnew', ''.join(g.text for g in pages[-1].glyphs))

    def test_a_paragraph_that_begins_a_page_has_that_page(self) -> None:
        # TeX makes the head of a page while it reads the paragraph after it, whose lines had the page of this head (2026-12-29).
        page = '\\documentclass%s{article}\n\\usepackage{fancyhdr}\\pagestyle{fancy}\n\\begin{document}\n%s\n\\end{document}\n'
        body = '\n\n'.join(f'Start{n}q ' + 'plain words of a long line ' * (3 + 5 * n % 13) for n in range(60))
        for tex, columns in (('pdflatex', ''), ('lualatex', ''), ('pdflatex', '[twocolumn]')):
            with self.subTest(tex=tex, columns=columns), tempfile.TemporaryDirectory() as t:
                d = Path(t)
                (d / 'a.tex').write_text(page % (columns, body), encoding='utf-8')
                subprocess.run([tex, '-interaction=batchmode', '-synctex=1', 'a.tex'], cwd=d, check=False, capture_output=True, stdin=subprocess.DEVNULL)
                there = {int(m[1]): n for n, p in enumerate(pdf.read(d / 'a.pdf'), 1) for m in re.finditer(r'Start(\d+)q', ''.join(g.text for g in p.glyphs))}
                self.assertEqual({n: pages(d, 'a').get(4 + 2 * n) for n in range(60)}, there)

    def test_the_lines_behind_a_deleted_one_print_their_numbers(self) -> None:
        # With algpseudocodex they printed none, though a reference to them was right (review of 2026-12-29).
        for package in ('algpseudocode', 'algpseudocodex'):
            # The first list has numbers of its own, which must not reach the second.
            page = f'\\documentclass{{article}}\n\\usepackage{{{package}}}\n\\begin{{document}}\n{{\\renewcommand\\alglinenumber[1]{{(#1):}}\\begin{{algorithmic}}[1]\n%s\\State One\n\\end{{algorithmic}}}}\n\\begin{{algorithmic}}[1]\n%s\\State one\n\\If{{so}}\n\\State two\n\\EndIf\n%s\\State three\n\\end{{algorithmic}}\n\\end{{document}}\n'
            for old in (('\\State gone\n', '\\State gone\n', ''), ('', '', '\\State gone\n')):
                with self.subTest(package, old=old), tempfile.TemporaryDirectory() as t:
                    r = marked(Path(t), page % old, page % ('', '', ''))
                    printed = [re.findall(r'\(?\d+\)?(?=:)', ''.join(g.text for g in pdf.read(r.tex.d / f'{job}.pdf')[0].glyphs)) for job in ('TCclean', 'marked')]
                    self.assertGreaterEqual(len(printed[0]), 4)
                    self.assertEqual((r.errors, printed[0]), ([], printed[1]))


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Tables(unittest.TestCase):
    def test_a_cell_that_is_a_paragraph_stays_in_its_row(self) -> None:
        # The place of the mark came before the paragraph, which then began a line lower (review of 2026-12-29).
        page = '\\documentclass{article}\n\\begin{document}\n\\begin{tabular}{lp{5cm}}\nRow one & Words\\\\\nRow two & %s\\\\\n\\end{tabular}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), page % 'alpha', page % 'beta')
            glyphs = pdf.read(r.tex.d / 'marked.pdf')[0].glyphs
        self.assertEqual(len({round(g.y) for g in glyphs if g.text in ('R', 'b', 'p') and g.colour != (.55,)}), 2)

    def test_changed_tables_print_both_versions_and_are_no_wider_than_these(self) -> None:
        head, rows = 'Name & One & Two', ['alpha & 1.5 & 2.5', 'beta & 3.5 & 4.5', 'gamma & 5.5 & 6.5', 'delta & 7.5 & 8.5']
        now = [head, rows[0], 'beta & 3.5 & 4.7', rows[3], 'omega & 9.5 & 9.7']
        for name, extra in (('tabular}{lrr', ''), ('tabularx}{\\textwidth}{lrX', 'tabularx'), ('longtable}{lrr', 'longtable'), ('tabular}{l|r|p{2cm}', '')):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                old, new = ((f'\\documentclass{{article}}\n\\usepackage{{{extra}}}\n' if extra else '\\documentclass{article}\n') + '\\begin{document}\nWords.\n\n'
                            + f'\\begin{{{name}}}\n' + ''.join(f'{r} \\\\\n' for r in x) + f'\\end{{{name.split("}")[0]}}}\n\nMore words.\n\\end{{document}}\n' for x in ([head, *rows], now))
                r = marked(Path(t), old, new)
                self.assertEqual((r.errors, [e.kind for e in r.marks if e.level]), ([], []))
                before, clean, shown = (pdf.read(Path(t) / 'work' / x)[0].glyphs for x in ('TCbefore.pdf', 'TCclean.pdf', 'marked.pdf'))
                text = ''.join(g.text for g in shown)
                self.assertEqual([x for x in ('4.5', '4.7', 'gamma', '5.5', 'omega', '9.7') if x not in text], [])
                right, most = (max(g.x + g.width for g in x if g.text and g.text in '57') for x in (shown, [*before, *clean]))
                self.assertLess(right, most + (1 if name.endswith('lrr') else 20))  # in a paragraph the two values stand side by side

    def test_old_cells_leave_the_numbers_and_the_mathematics_of_the_new_table(self) -> None:
        # A column in mathematics printed "<0.001" as an exclamation mark upside down, and a deleted \\footnotemark or
        # \\caption gave every later note or table a number that was one too high.
        begin = '\\documentclass{article}\n\\usepackage{array,longtable}\n\\begin{document}\nWords that stay as they are.\n\n'
        end = '\n\nA note\\footnote{The note.} in the text.\n\\begin{table}[h]\\caption{Last}\\begin{tabular}{l}z\\end{tabular}\\end{table}\n\\end{document}\n'
        rows = 'alpha & 0.1 \\\\\nbeta & 0.2 \\\\\ngamma\\footnotemark & 0.3 \\\\\ndelta & 0.4 \\\\\n'
        long = '\\begin{longtable}{lr}\\caption{Long}\\\\\n' + rows.replace('\\footnotemark', '') + '\\end{longtable}'
        cases = {'mathematics': (f'\\begin{{tabular}}{{l>{{$}}r<{{$}}}}\n{rows}\\end{{tabular}}', ('0.2', '<0.05'), '<0.05'),
                 'a deleted mark of a note': (f'\\begin{{tabular}}{{lr}}\n{rows}\\end{{tabular}}', ('gamma\\footnotemark', 'gamma'), 'Table1'),
                 'a deleted table with a caption': (long, (long, ''), 'Table1')}
        for name, (table, (gone, come), printed) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), begin + table + end, begin + table.replace(gone, come) + end)
                self.assertEqual((r.errors, r.faults), ([], []))
                clean, shown = (''.join(g.text for q in pdf.read(Path(t) / 'work' / x) for g in q.glyphs).replace(' ', '') for x in ('TCclean.pdf', 'marked.pdf'))
                self.assertIn(printed, shown)
                for x in ('Table1:Last', 'Anote1', 'Anote2'):
                    self.assertEqual(x in clean, x in shown, x)

    def test_the_pages_are_counted_on_after_a_deleted_table_that_goes_over_pages(self) -> None:
        begin, end = '\\documentclass{article}\n\\usepackage{longtable}\n\\begin{document}\nWords that stay as they are.\n\n', '\nMore words that stay.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), begin + '\\begin{longtable}{lr}\n' + ''.join(f'r{n} & {n}.5 \\\\\n' for n in range(120)) + '\\end{longtable}\n' + end, begin + end)
            feet = [min(q.glyphs, key=lambda g: g.y).text for q in pdf.read(Path(t) / 'work/marked.pdf')]
        self.assertEqual((r.errors, feet), ([], [str(n + 1) for n in range(len(feet))]))
        self.assertGreater(len(feet), 2)

    def test_an_old_table_that_is_too_wide_is_made_smaller(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            old, new = ('\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\nWords.\n\n\\begin{tabular}{' + 'l' * n + '}\n'
                        + ''.join(' & '.join(f'{x}value{k}' for k in range(n)) + ' \\\\\n' for x in 'abc') + '\\end{tabular}\n\nMore words.\n\\end{document}\n' for n in (12, 3))
            r = marked(Path(t), old, new)
            self.assertEqual((r.errors, r.pages), ([], []))
            self.assertIn('cvalue11', ''.join(g.text for q in pdf.read(Path(t) / 'work/marked.pdf') for g in q.glyphs))

    def test_a_tall_old_table_does_not_stay_in_the_float(self) -> None:
        # Under the new one it ran off the foot of the page, and a paragraph for it inside the float did so too (2603.02474).
        def paper(less: str) -> str:
            rows = ''.join(f'Row{n} & {n}.5 & {n}.7{less} \\\\\n' for n in range(19))
            return ('\\documentclass[12pt]{article}\n\\renewcommand{\\arraystretch}{1.3}\n\\begin{document}\nWords that stay as they are.\n\\begin{table}\n\\caption{Results}\n'
                    f'\\begin{{tabular}}{{lrrr}}\n{rows}\\end{{tabular}}\n\nA note.\n\\end{{table}}\nMore words that stay.\n\\end{{document}}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), paper(' & 1'), paper(''))
            self.assertEqual((r.errors, r.pages, r.faults, [e.shown for e in r.marks].count(False)), ([], [], [], 0))

    def test_an_old_table_keeps_a_picture_that_the_new_version_does_not_have(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            for version, cell in (('old', ' & \\includegraphics[width=1cm]{fig/gone}'), ('new', '')):
                (d / version / 'fig').mkdir(parents=True)
                (d / version / 'main.tex').write_text('\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\nWords that stay.\n\n\\begin{tabular}{lll}\n'
                                                      + ''.join(f'{x} & 1{cell} \\\\\n' for x in ('alpha', 'beta', 'gamma')) + '\\end{tabular}\n\\end{document}\n', encoding='utf-8')
            (d / 'old/fig/gone.png').write_bytes(base64.b64decode(PIXEL))
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
            read = {x.name for x in Path(d / 'work').rglob('*.png')} if 'TCgone/fig/gone.png' in (d / 'work/marked.fls').read_text(encoding='utf-8') else set()
        self.assertEqual((r.errors, [e.level for e in r.marks if e.level], read), ([], [], {'gone.png'}))


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Pictures(unittest.TestCase):
    def test_a_picture_that_changed_or_went_is_shown_at_the_end(self) -> None:
        # A mark in a picture would be one more colour among its own. The old one needs the styles of the old document, and a
        # diagram in a formula of its own was printed with its commands as words. XeTeX did not find the pictures for the end.
        drawn = '\\begin{tikzpicture}\n\\node[mine] {%s};\n\\end{tikzpicture}'
        text = ('\\documentclass{article}\n\\usepackage{graphicx,tikz,tikz-cd}\n\\tikzset{mine/.style={%s}}\n\\begin{document}\n\\section{One}\nFirst words.\n\n'
                '\\begin{figure}[h]\\centering\n\\scalebox{.5}{%s}\n\\caption{Boxes.}\\label{f}\n\\end{figure}\n%s\nLast words.\n\n%s\n\\end{document}\n')
        old = text % ('draw', drawn % 'alpha', '\\[\\begin{tikzcd} P \\arrow[r] & Q \\end{tikzcd}.\\]', '')
        new = text % ('fill=yellow', drawn % 'beta', '', drawn % 'gamma')
        for name in ('pdflatex', 'xelatex'):
            if not shutil.which(name) or subprocess.run(['kpsewhich', 'tikz-cd.sty'], stdout=subprocess.DEVNULL, check=False).returncode:
                continue
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), old, new, engine=name)
                pages, body = pdf.read(r.tex.d / 'marked.pdf'), (r.tex.d / 'marked.tex').read_text(encoding='utf-8').partition('\\begin{document}')[2]
                self.assertEqual((r.errors, r.faults, r.pages, r.unmarked), ([], [], [], 2))  # the two forms of the line with tikzset
                self.assertEqual((r.tex.d / 'changes.md').read_text(encoding='utf-8').split('\n')[2:5], [
                    '- p. 1, Section 1: Figure 1 changed, both are shown at the end', '- p. 1, Section 1: a picture was deleted, shown at the end',
                    '- p. 1, Section 1: a picture is new'])
                self.assertIn(f'\\scalebox{{.5}}{{\\TCpicture{{}}{drawn % "beta"}\\TCpictured{{}}}}', body)
                here = ''.join(g.text for g in pages[0].glyphs)
                self.assertEqual([x in here for x in ('alpha', 'beta', 'gamma', 'deleted', 'arrow')], [False, True, True, True, False])
                taken = [[''.join(g.text for g in p.glyphs).replace(' ', '') for p in pdf.read(r.tex.d / f'pictures-{x}.pdf')] for x in ('old', 'new')]
                self.assertEqual((taken, body.count('\\TCbeside{')), ([['alpha', 'PQ'], ['beta', 'gamma']], 2))
                self.assertEqual([body.count(x) for x in ('shown at the end', 'a picture is new', ': Figure 1}')], [0, 1, 1])  # the list named each twice (2026-12-29)
                side = bars(r.tex.d / 'marked.pdf')
                self.assertEqual((len(side), all(x < min(g.x for g in pages[0].glyphs if g.text == 'F') for x, _ in side)), (2, True))

    def test_a_picture_in_a_cell_and_one_that_is_turned(self) -> None:
        # A cell that holds only a picture ended in a traceback. TeX tells the place of a turned picture as if it were not
        # turned, and its bar stood beside nothing (review of 2026-12-29).
        drawn = '\\begin{tikzpicture}\\node {%s};\\end{tikzpicture}'
        text = ('\\documentclass{article}\n\\usepackage{tikz}\n\\begin{document}\nWords.\n\n\\begin{tabular}{ll}\none & ' + drawn + ' \\\\\n\\end{tabular}\n\n'
                '\\rotatebox{90}{' + drawn + '}\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), text % ('alpha', 'gamma'), text % ('beta', 'delta'))
            side = bars(r.tex.d / 'marked.pdf')
        self.assertEqual((r.errors, r.faults, r.pages, r.unmarked, [e.kind for e in r.marks]), ([], [], [], 0, ['picture'] * 2))
        self.assertEqual(len(side), 1)
        full, empty = text % ('beta', 'delta'), (text % ('beta', 'delta')).replace(drawn % 'beta', '')
        for old, new in ((full, empty), (empty, full)):
            with tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), old, new)
            self.assertEqual((r.errors, [e.kind for e in r.marks]), ([], ['cell']))

    def test_the_bar_of_a_picture_in_the_right_column_is_at_the_right(self) -> None:
        # The width of the column was read when the page was shipped, behind the columns (review of 2026-12-29).
        drawn = '\\begin{tikzpicture}\\node {%s};\\end{tikzpicture}\n\n'
        text = ('\\documentclass{article}\n\\usepackage{tikz,multicol}\n%s\\begin{document}\n\\begin{multicols}{2}\n' + drawn + 'Words.\n\n\\columnbreak\n' + drawn
                + 'Words.\n\\end{multicols}\nBehind them.\n\\end{document}\n')
        for offset in ('', OFFSET):
            with self.subTest(offset=offset), tempfile.TemporaryDirectory() as t:
                file = marked(Path(t), text % (offset, 'a', 'b'), text % (offset, 'c', 'd')).tex.d / 'marked.pdf'
                self.assertEqual([round(x, 1) for x, _ in sorted(bars(file))], [128.6, 481.5])

    def test_a_picture_that_cannot_be_read_at_the_end_is_reported(self) -> None:
        text = '\\documentclass{article}\n\\usepackage{tikz}\n\\begin{document}\nWords.\n\n\\begin{tikzpicture}\\node {%s};\\end{tikzpicture}\n\\end{document}\n'
        take = pictures.take
        with tempfile.TemporaryDirectory() as t, mock.patch.object(pictures, 'take', lambda *a: {n: x._replace(page=9) for n, x in take(*a).items()}):
            r = marked(Path(t), text % 'alpha', text % 'beta')
            self.assertIn('Changedpicturesp.1:apicture', ''.join(g.text for p in pdf.read(r.tex.d / 'marked.pdf') for g in p.glyphs))
        self.assertEqual((r.errors, r.pages), ([], ['1 of the 1 pictures that changed or were deleted do not compile at the end of marked.pdf']))

    def test_a_picture_that_changed_under_its_name_is_shown(self) -> None:
        text = '\\documentclass{article}\n\\usepackage{graphicx}\n\\graphicspath{{fig/}}\n\\begin{document}\n\\section{One}\nWords.\n\n\\includegraphics{a} \\includegraphics{b}\n\\end{document}\n'
        pixel = base64.b64decode(PIXEL)
        dated = pixel[:33] + b'\0\0\0\x04tIMEdateabcd' + pixel[33:]  # the same picture, drawn on another day
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            for version, a, b in (('old', pixel, pixel), ('new', base64.b64decode(OTHER), dated)):
                (d / version / 'fig').mkdir(parents=True)
                (d / version / 'main.tex').write_text(text, encoding='utf-8')
                (d / version / 'fig/a.png').write_bytes(a)
                (d / version / 'fig/b.png').write_bytes(b)
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
            changes = (d / 'work/changes.md').read_text(encoding='utf-8')
            shown = (d / 'work/marked.tex').read_text(encoding='utf-8').count('\\TCbeside{')
        self.assertEqual((r.errors, shown, changes), ([], 1, '# Changes\n\n- p. 1, Section 1: a picture changed, both are shown at the end\n'))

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
                    (Path(t) / folder / 'line.eps').write_text(eps.replace('{0}', size), encoding='utf-8')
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


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Files(unittest.TestCase):
    """The files of a document, and what an earlier run left."""

    def test_a_document_can_have_files_of_any_plain_name(self) -> None:
        # TeX looks first where it writes. With a picture named clean the new version "did not compile by itself" (2026-12-30).
        names = 'before', 'clean', 'numbered', 'marked'
        text = ('\\begin{filecontents}[overwrite]{own.tex}\nOf its own.\n\\end{filecontents}\n\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\nSome %s words.'
                + ''.join(f'\\includegraphics{{{x}}}' for x in names) + ' \\input{own}\n\\end{document}\n')
        for name in ENGINES:
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                for x in names:
                    (Path(t) / f'{x}.png').write_bytes(base64.b64decode(PIXEL))
                r = marked(Path(t), text % 'old', text % 'new', engine=name)
                self.assertEqual((r.errors, r.faults, r.pages, r.rounds), ([], [], [], 1))
                self.assertIn('Ofitsown.', ''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[0].glyphs).replace(' ', ''))

    def test_a_file_that_is_no_text_is_named_when_it_changed(self) -> None:
        # A number in a table of data changed without a word (2026-12-30). A chapter is compared, and has an .aux file beside it.
        text = ('\\documentclass{article}\n\\usepackage{csvsimple,own}\n\\begin{document}\n\\include{chapter}\n\\csvautotabular{data.csv}\\csvautotabular{same.csv}\n'
                'It is \\ref{a}.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            for version, number in (('old', '0.12'), ('new', '0.77')):
                (home := Path(t) / version).mkdir()
                for name, content in (('paper.tex', text), ('own.sty', f'% {number}\n'), ('data.csv', f'a,b\n1,{number}\n'), ('same.csv', 'a,b\n1,2\n'),
                                      ('chapter.tex', f'The {version} words.\n\\section{{One}}\\label{{a}}\n'), ('chapter.aux', f'% {number}\n')):
                    (home / name).write_text(content, encoding='utf-8')
            r = pipeline.mark(Path(t) / 'old/paper.tex', Path(t) / 'new/paper.tex', Path(t) / 'work')
        self.assertEqual((r.errors, r.faults), ([], ['data.csv, own.sty: changed, and not compared, since the document reads it in a way that amendiff does not follow']))

    def test_what_the_author_ran_before_is_taken_up(self) -> None:
        text = '\\documentclass{article}\n\\begin{document}\n\\tableofcontents\n\\section{One}\nSee \\ref{e}. Some %s words.\n\\begin{equation}\\label{e} a=b \\end{equation}\n\\end{document}\n'
        results = {}
        for left in ('nothing', 'whole', 'stale', 'cut off'):
            with self.subTest(left), tempfile.TemporaryDirectory() as t:
                d = Path(t)
                for name in ('old', 'new') if left != 'nothing' else ():
                    (d / f'{name}.tex').write_text(text % name, encoding='utf-8')
                    for _ in range(2):
                        subprocess.run(['pdflatex', '-interaction=batchmode', name], cwd=d, check=True, capture_output=True, stdin=subprocess.DEVNULL)
                    whole = (d / f'{name}.aux').read_text(encoding='utf-8')
                    (d / f'{name}.aux').write_text({'whole': whole, 'stale': whole.replace('{e}{{1}', '{e}{{7}'), 'cut off': whole[:whole.index('{e}{{1}') + 5]}[left], encoding='utf-8')
                before = {f.name: f.read_bytes() for f in d.iterdir() if f.suffix != '.tex'}
                r = marked(d, text % 'old', text % 'new')
                self.assertEqual({f.name: f.read_bytes() for f in d.iterdir() if f.is_file() and f.suffix != '.tex'}, before)
                self.assertEqual((r.errors, r.faults, r.pages, labels(r.tex.d / 'marked.aux')), ([], [], [], {'e': '1'}))
                results[left] = r.tex.runs, (r.tex.d / 'marked.tex').read_text(encoding='utf-8'), (r.tex.d / 'changes.md').read_text(encoding='utf-8')
        self.assertEqual({x[1:] for x in results.values()}, {results['nothing'][1:]})
        self.assertEqual({k: x[0] - results['nothing'][0] for k, x in results.items()}, {'nothing': 0, 'whole': -2, 'stale': 0, 'cut off': 2})

    def test_each_version_has_its_own_files(self) -> None:
        # Both ran in one folder and looked into that of the other version: a new chapter that both main files name was in both,
        # and the new version printed the text that filecontents had written for the old one. TeX stopped in the third old
        # version, and all that came after the place was new text.
        main = '\\documentclass{article}\n%s\\begin{document}\n%s\\input{one}\n\\include{two}\n\\end{document}\n'
        data = '\\begin{filecontents}{own.txt}\nThis %s here.\n\\end{filecontents}\n'
        one = {'one.tex': 'The first part stays as it is.\n'}
        for name, old, new, listed in (
            ('a new chapter', {'main.tex': main % ('', ''), **one}, {'main.tex': main % ('', ''), **one, 'two.tex': 'The second part.\n'}, '- p. 2, two.tex:1: added "The second part."\n'),
            ('a file that the document writes', {'main.tex': main % (data % 'works', '\\input{own.txt}\n'), **one}, {'main.tex': main % (data % 'fails', '\\input{own.txt}\n'), **one}, 'of the new version prints, and that are neither marked nor listed: fails'),
            ('an old version with an error', {'main.tex': main % ('\\usepackage{nosuchstyle}\n', 'It works.\n\n'), **one}, {'main.tex': main % ('', 'It fails.\n\n'), **one}, '- p. 1, main.tex:3: "works" changed to "fails"\n'),
        ):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                d = Path(t).resolve()
                for version, files in (('old', old), ('new', new)):
                    (d / version).mkdir()
                    for file, text in files.items():
                        (d / version / file).write_text(text, encoding='utf-8')
                r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
                changes = (d / 'work/changes.md').read_text(encoding='utf-8')
                self.assertEqual(r.errors, [])
                self.assertIn(listed, changes)
                self.assertNotIn('stays as it is', changes)

    def test_chapters_that_a_package_reads_are_compared_and_named(self) -> None:
        # subfiles reads them; the document gave "0 marks" while only the files of \\input were followed. Each chapter has
        # a picture and a command of the same name for itself, so that its text needs a group and its folder.
        def project(home: Path, one: str, two: str) -> Path:
            for name, word in (('one', one), ('two', two)):
                (home / name).mkdir(parents=True)
                (home / name / 'text.tex').write_text('\\documentclass[../main]{subfiles}\n\\begin{document}\n\\section{Part}\n\\newcommand{\\own}{Own}\\own\n\\includegraphics{fig}\n\\input{more}\n\\end{document}\n', encoding='utf-8')
                (home / name / 'more.tex').write_text(f'The method of this part {word}.\n', encoding='utf-8')
                (home / name / 'fig.png').write_bytes(base64.b64decode(PIXEL))
            (home / 'main.tex').write_text('\\documentclass{article}\n\\usepackage{subfiles,graphicx}\n\\begin{document}\n\\subfile{one/text}\n\\subfile{two/text}\n\\input{a}\n\\input{b}\n\\end{document}\n', encoding='utf-8')
            for name in 'ab':
                (home / f'{name}.tex').write_text(f'Part {name} of one paragraph {two}.\n', encoding='utf-8')
            return home / 'main.tex'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            r = pipeline.mark(project(d / 'old', 'stalls', 'works'), project(d / 'new', 'stalls', 'fails'), d / 'work')
            listed = (d / 'work/changes.md').read_text(encoding='utf-8')
        self.assertEqual((r.errors, r.pages, r.faults), ([], [], []))
        self.assertEqual(listed, '# Changes\n\n' + ''.join(f'- p. 1, Section 2, {x}.tex:1: "works" changed to "fails"\n' for x in ('two/more', 'a', 'b')))

    def test_chapters_in_a_folder_are_compared_when_the_author_ran_them(self) -> None:
        # The first run stops, since the work folder has no such folder yet, and had emptied the contents (review of 2026-12-31).
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            for version, word in (('old', 'works'), ('new', 'fails')):
                (d / version / 'chapters').mkdir(parents=True)
                for name, text in (('main', '\\documentclass{book}\n\\begin{document}\n\\tableofcontents\n\\include{chapters/one}\n\\end{document}\n'), ('chapters/one', f'\\chapter{{One}}\nIt {word} here.\n')):
                    (d / version / f'{name}.tex').write_text(text, encoding='utf-8')
                for _ in range(2):
                    subprocess.run(['pdflatex', '-interaction=batchmode', 'main'], cwd=d / version, stdout=subprocess.DEVNULL, check=True)
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
        self.assertEqual((r.errors, r.faults, [(e.gone, e.come) for e in r.marks]), ([], [], [('works', ''), ('', 'fails')]))

    def test_a_document_that_writes_a_file_of_its_own_runs_alone(self) -> None:
        # Two runs beside each other wrote comment.cut at the same time, and a sound mark was taken out for the error (review of
        # 2026-12-29).
        text = '\\documentclass{article}\n%s\\begin{document}\n%s\\end{document}\n'
        body = ''.join(f'Paragraph {n} says %s.\n\n\\begin{{solution}}\nOf {n} the answer is $x_{n}$.\n\\end{{solution}}\n\n' for n in range(40))
        went: list[str] = []
        run = Tex.run

        def slowly(tex: Tex, job: str, *a: bool, **how: bool) -> object:
            went.append(f'{tex.d.name} {job} begins')
            found = run(tex, job, *a, **how)
            went.append(f'{tex.d.name} {job} ends')
            return found

        for head, alone in (('\\usepackage{comment}\n\\includecomment{solution}\n', True), ('\\newenvironment{solution}{}{}\n', False)):
            went.clear()
            with self.subTest(head), tempfile.TemporaryDirectory() as t, mock.patch.object(Tex, 'run', slowly):
                r = marked(Path(t), text % (head, body.replace('%s', 'little')), text % (head, body.replace('%s', 'much')))
                self.assertEqual((r.errors, r.rounds, r.tex.shares('TCclean'), [e.level for e in r.marks if e.level]), ([], 1, alone, []))
                here = [x.split()[2] for x in went if x.split()[0] == r.tex.d.name]
                self.assertEqual(here == ['begins', 'ends'] * (len(here) // 2), alone)

    def test_a_document_that_reads_what_its_last_run_wrote(self) -> None:
        # As beamer does for the number of slides: the joined source read the file of the run before it, printed another page
        # than that run, and so was not taken.
        text = ('\\documentclass{article}\n\\begin{document}\n\\IfFileExists{\\jobname.own}{Of 9 slides.}{Of some slides.}\n'
                '\\newwrite\\own\\immediate\\openout\\own=\\jobname.own \\immediate\\write\\own{9}\\immediate\\closeout\\own\n\n\\input{one}\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            for version, word in (('old', 'works'), ('new', 'fails')):
                (d / version).mkdir()
                (d / version / 'main.tex').write_text(text, encoding='utf-8')
                (d / version / 'one.tex').write_text(f'The first part {word}.\n', encoding='utf-8')
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
        self.assertEqual((len(r.marks), r.faults), (2, []))

    def test_an_old_main_file_without_its_chapters_gets_the_new_ones(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            for version, word in (('old', 'works'), ('new', 'fails')):
                (d / version).mkdir()
                (d / version / 'main.tex').write_text(f'\\documentclass{{article}}\n\\begin{{document}}\nIt {word}.\n\n\\input{{one}}\n\\end{{document}}\n', encoding='utf-8')
            (d / 'new/one.tex').write_text('The first part stays.\n', encoding='utf-8')
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
            self.assertEqual((len(r.marks), r.faults), (2, ['one.tex: not found beside the old version, and taken from the new one']))
            # A revision in git does not have a style that git does not follow, and TeX stops without it.
            for version in ('old', 'new'):
                main = d / version / 'main.tex'
                main.write_text(main.read_text(encoding='utf-8').replace('\n', '\n\\usepackage{ours}\n', 1), encoding='utf-8')
            (d / 'old/one.tex').write_text('The first part stays.\n', encoding='utf-8')
            (d / 'new/ours.sty').write_text('\\newcommand\\ours{Ours}\n', encoding='utf-8')
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work2')
            self.assertEqual((len(r.marks), r.faults), (2, ['ours.sty: not found beside the old version, and taken from the new one']))

    def test_a_changed_file_that_is_not_followed_is_named(self) -> None:
        # The new version reads it in a loop, and the old one by \\input: put in its place there alone, it was deleted text.
        loop = '\\makeatletter\\@for\\x:=a,b\\do{\\input{\\x}}\\makeatother'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            for version, word, how in (('old', 'works', '\\input{a}\n\\input{b}'), ('new', 'fails', loop)):
                (d / version).mkdir()
                (d / version / 'main.tex').write_text(f'\\documentclass{{article}}\n\\begin{{document}}\n{how}\n\\end{{document}}\n', encoding='utf-8')
                (d / version / 'a.tex').write_text('The first part stays.\n', encoding='utf-8')
                (d / version / 'b.tex').write_text(f'The second part {word}.\n', encoding='utf-8')
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
            self.assertNotIn('part stays', (d / 'work/changes.md').read_text(encoding='utf-8'))
        self.assertEqual((r.errors, r.faults[0]), ([], 'b.tex: changed, and not compared, since the document reads it in a way that amendiff does not follow'))

    def test_the_search_paths_of_the_user_hold(self) -> None:
        # Without its package the document does not compile, and without the other two files its citation is a question
        # mark. The style is the smallest that writes a bibliography.
        old = ('\\documentclass{article}\n\\usepackage{elsewhere}\n\\begin{document}\nAn old text \\cite{abel}.\n\\bibliographystyle{elsewhere}\n'
               '\\bibliography{elsewhere}\n\\end{document}\n')
        style = ('ENTRY{title}{}{} FUNCTION{misc}{"\\bibitem{" cite$ * "} " * title * write$ newline$} READ\n'
                 'FUNCTION{all}{"\\begin{thebibliography}{9}" write$ newline$} EXECUTE{all} ITERATE{call.type$}\n'
                 'FUNCTION{end}{"\\end{thebibliography}" write$ newline$} EXECUTE{end}\n')
        with tempfile.TemporaryDirectory() as t, tempfile.TemporaryDirectory() as x, mock.patch.dict(os.environ, TEXINPUTS=x + os.pathsep, BIBINPUTS=x + os.pathsep, BSTINPUTS=x + os.pathsep):
            for kind, text in (('sty', ''), ('bst', style), ('bib', '@misc{abel, title = {On balls}}\n')):
                (Path(x) / f'elsewhere.{kind}').write_text(text, encoding='utf-8')
            r = marked(Path(t), old, old.replace('old', 'new'))
            self.assertNotIn('undefined', (r.tex.d / 'marked.log').read_text(errors='replace', encoding='utf-8'))


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Numbers(unittest.TestCase):
    """Citations, references and the numbers of the two versions."""

    def test_a_deleted_citation_of_biblatex_has_its_old_number(self) -> None:
        # The page had the new number and the list the old one; of an entry that went, the page had the key (2026-12-29).
        entry = '@book{%s, author={%s, A.}, title={One}, year=2001}\n'
        page = ('\\documentclass{article}\n\\usepackage[backend=biber,style=%s]{biblatex}\n\\begin{filecontents}[overwrite]{own.bib}\n%s\\end{filecontents}\n\\addbibresource{own.bib}\n'
                '\\begin{document}\nWe cite \\cite{mid} and \\cite{last}. %s It stays as in \\cite{mid}.\n\n\\nocite{*}\\printbibliography\n\\end{document}\n')
        table = '\n\n\\begin{tabular}{ll}\na & b\\\\\n\\cite{gone} & high\\\\\n\\cite{mid} & low\n\\end{tabular}\n\n'  # [1] is no option of \\
        old = entry % ('gone', 'Beck') + entry % ('mid', 'Moore') + entry % ('last', 'Young')
        new = entry % ('mid', 'Moore') + entry % ('last', 'Young')
        for style, went, moved, was, stays in (('numeric-comp', '[1]', '[2,Thm.4]', '[2]', '[1]'), ('alphabetic', '[Bec01]', '[Moo01,Thm.4]', '[Moo01]', '[Moo01]')):
            with self.subTest(style), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), page % (style, old, 'It is in \\cite{gone} and in \\cite[Thm. 4]{mid} too, with $\\sqrt[1]{x}$.' + table), page % (style, new, 'It is new.'))
                self.assertEqual(r.errors, [])
                glyphs = pdf.read(r.tex.d / 'marked.pdf')[0].glyphs
                deleted = ''.join(g.text for g in glyphs if in_colour(g, DELETED))
                self.assertIn(f'{went}andin{moved}', deleted.replace(' ', ''))
                self.assertRegex(deleted, rf'{re.escape(went)}\s*high\s*{re.escape(was)}\s*low')
                self.assertIn(f'asin{stays}.', ''.join(g.text for g in glyphs if not in_colour(g, DELETED)).replace(' ', ''))
                self.assertIn('$\\sqrt[1]{x}$', (r.tex.d / 'changes.md').read_text(encoding='utf-8'))

    def test_the_contents_of_an_old_version_without_its_bibliography_are_whole(self) -> None:
        # The entry of the references is in the .toc file since the run after biber only. One run less, and "References" was
        # reported as a word that only the new version prints.
        text = ('\\documentclass{article}\n\\usepackage[backend=biber]{biblatex}\n\\begin{filecontents}[overwrite]{own.bib}\n@book{a, author={Abel, A.}, title={One}, year=2001}\n'
                '\\end{filecontents}\n\\addbibresource{own.bib}\n\\begin{document}\n\\tableofcontents\n\\section{One}\nSome %s words \\cite{a}.\n\\printbibliography[heading=bibintoc]\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), text % 'old', text % 'new')
            printed = [''.join(g.text for p in pdf.read(r.tex.d / f'{x}.pdf') for g in p.glyphs).count('References') for x in ('TCbefore', 'TCclean')]
        self.assertEqual((r.errors, r.faults, r.pages, printed), ([], [], [], [2, 2]))

    def test_the_bibliography_of_a_program_is_marked_by_its_entries(self) -> None:
        # An entry is known by its key: by its words, the gone one would be taken for the next one, which only got a number less.
        entry = '@article{%s,author={%s},title={%s},journal={Journal of Things},year={%s}}\n'
        able, bone, core = entry % ('able', 'Ann Able', 'On the method', '2001'), entry % ('bone', 'Bo Bone', 'A gone paper', '2002'), entry % ('core', 'Cy Core', 'The theory', '2003')
        text = '\\documentclass{article}\n\\begin{document}\nAs in \\cite{%s} and \\cite{%s}.\n\\bibliographystyle{unsrt}\n\\bibliography{refs}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            for version, keys, entries in (('old', ('able,bone', 'core'), able + bone + core), ('new', ('core', 'able,dove'), able + core.replace('2003', '2004') + entry % ('dove', 'Di Dove', 'A new paper', '2005'))):
                (d / version).mkdir()
                (d / version / 'main.tex').write_text(text % keys, encoding='utf-8')
                (d / version / 'refs.bib').write_text(entries, encoding='utf-8')
            r = pipeline.mark(d / 'old/main.tex', d / 'new/main.tex', d / 'work')
            changes = [x.partition('References: ')[2] for x in (d / 'work/changes.md').read_text(encoding='utf-8').splitlines() if 'References' in x]
        self.assertEqual((r.errors, r.faults), ([], []))
        self.assertEqual(changes, ['"2003" changed to "2004"', 'deleted "Bo Bone. A gone paper. Journal of Things, 2002."', 'added "Di Dove. A new paper. Journal of Things, 2005."'])

    def test_a_list_of_references_read_as_a_file_is_compared(self) -> None:
        # Many papers paste it so. With "0 marks" nothing said that it was not compared (review of 2026-12-29).
        text = '\\documentclass{article}\n\\begin{document}\nAs in \\cite{a}.\n\\input{%s.bbl}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            for name, year in (('old', 2003), ('new', 2004)):
                (Path(t) / f'{name}s.bbl').write_text(f'\\begin{{thebibliography}}{{9}}\n\\bibitem{{a}} Anna Abel. A paper, {year}.\n\\end{{thebibliography}}\n', encoding='utf-8')
            r = marked(Path(t), text % 'olds', text % 'news')
        self.assertEqual((r.errors, r.faults, [(e.gone, e.come) for e in r.marks]), ([], [], [('2003', ''), ('', '2004')]))

    def test_a_missing_bibliography_is_built(self) -> None:
        # Without it every citation is a question mark in the PDF, and the marked file compiles all the same.
        old = '\\documentclass{article}\n\\begin{document}\nAn old text on balls \\cite{abel}.\n\\bibliographystyle{plain}\n\\bibliography{refs}\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / 'refs.bib').write_text('@misc{abel, author = {N. Abel}, title = {On balls}, year = 2001}\n', encoding='utf-8')
            r = marked(Path(t), old, old.replace('old', 'new'))
            self.assertNotIn('undefined', (r.tex.d / 'marked.log').read_text(errors='replace', encoding='utf-8'))

    def test_a_count_of_the_pages_is_not_a_wrong_number(self) -> None:
        # totpages writes the number of pages as the number of a label. Every edit that adds a page was taken out for it.
        old = '\\documentclass{article}\n\\usepackage{totpages}\n\\begin{document}\nThe text stays.\n\n' + 'Many words that go out. ' * 300 + '\n\nThe end.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('Many words that go out. ', ''))
            pages = [labels(r.tex.d / f'{x}.aux')['TotPages'] for x in ('TCclean', 'marked')]
            self.assertNotEqual(*pages)
            self.assertEqual((r.errors, r.rounds, [e for e in r.marks if not e.shown]), ([], 1, []))
            self.assertIn('Changes', (r.tex.d / 'marked.tex').read_text(encoding='utf-8').partition('The end.')[2])

    def test_only_a_plain_count_of_the_pages_is_not_held(self) -> None:
        # A blank page before the chapter would take up one page in front. Text follows \\begin{document} without a blank.
        # The number of the equation holds its page and is no count of pages.
        source = ('\\documentclass{book}\n\\usepackage{totpages}\n\\renewcommand{\\theequation}{\\thepage.\\arabic{equation}}\n\\begin{document}Some old words.\n\\chapter{One}\n'
                  '\\begin{equation}\\label{e} x=1 \\end{equation}\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            for name, word in (('old.tex', 'old'), ('new.tex', 'new')):
                (Path(t) / name).write_text(source.replace('old', word), encoding='utf-8')
            r = pipeline.prepare(Path(t) / 'old.tex', Path(t) / 'new.tex', Path(t) / 'work')
            self.assertEqual(labels(r.tex.d / 'TCclean.aux'), {'e': '3.1', 'TotPages': '3'})
            self.assertEqual(r.numbers.wrong({'e': '3.1', 'TotPages': '4'}), [])
            self.assertEqual(r.numbers.kept, {'e': '3.1'})
            self.assertEqual(r.numbers.wrong({'e': '4.1', 'TotPages': '4'}), ['e'])

    def test_a_number_that_equals_its_page_is_still_compared(self) -> None:
        # One problem on each page. The deleted one is longer than a page, so with its mark every later problem has a number
        # and a page too high by one. Taken for a count of pages, that passed without a word, however the label is written.
        # The number is one of TeX, since those of LaTeX are given back after a deleted text.
        head = ('\\documentclass{article}\n\\newcount\\num\n\\makeatletter\\newcommand{\\problem}{\\global\\advance\\num1 '
                '\\edef\\@currentlabel{\\the\\num}\\textbf{Problem \\the\\num.} }\\makeatother\n'
                '\\newcommand{\\lab}[1]{\\label{p:#1}}\n\\begin{document}\n')
        body = [f'\\problem{x} Find the value.\n\n' for x in ('\\label{p:a}', '\\label {p:b}', '\\lab{c}')]
        long = '\\problem ' + 'Many words of a problem that goes out. ' * 130 + '\n\n'
        new = head + '\\newpage\n'.join(body) + '\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), new.replace(body[1], long + body[1]), new)
            self.assertEqual(labels(r.tex.d / 'marked.aux'), {'p:a': '1', 'p:b': '2', 'p:c': '3'})
            self.assertEqual([e.shown for e in r.marks], [False])

    def test_old_numbers_where_a_package_reads_five_entries(self) -> None:
        # kotex has a reading of labels of its own, which wants the five entries that LaTeX writes (2603.01381).
        old = ('\\documentclass{article}\n\\makeatletter\n\\def\\@setref#1#2#3{\\ifx#1\\relax ??\\else\\expandafter#2#1\\null\\fi}\n\\makeatother\n'
               '\\begin{document}\nA bound by \\ref{a}\\mbox{\\ref{a}}.\n\\begin{equation}\\label{a} x=1 \\end{equation}\nThe end.\n\\end{document}\n')
        with tempfile.TemporaryDirectory() as t:
            r = marked(Path(t), old, old.replace('A bound by \\ref{a}\\mbox{\\ref{a}}.', 'Nothing.'))
            self.assertEqual((r.errors, r.rounds, r.unmarked), ([], 1, 0))

    def test_an_old_number_leads_to_its_formula_or_nowhere(self) -> None:
        # Its link went to what has that number in the new version, or to no place at all.
        page = ('\\documentclass{article}\n\\usepackage{hyperref}\n\\usepackage{cleveref}\n\\newtheorem{theorem}{Theorem}\n\\newtheorem{lemma}{Lemma}\n'
                '\\begin{document}\n%s\\begin{equation}\\label{e_stay} c=d \\end{equation}\n\\begin{%s}\\label{t} Words. \\end{%s}\n\nWe see %s \\cref{e_stay} and \\autoref{t}.\n\\end{document}\n')
        old = page % ('\\begin{equation}\\label{e_gone} a=b \\end{equation}\n', 'theorem', 'theorem', 'X\\ref{e_gone}, Y\\ref{e_stay}, \\cref{e_stay}, \\autoref{t}, \\ref{lost}.\n\nWe say')
        new = page % ('', 'lemma', 'lemma', 'nothing.\n\nWe say')
        for name in (x for x in ENGINES if shutil.which(x)):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                r = marked(Path(t), old, new, engine=name)
                self.assertEqual(r.errors, [])
                objects = subprocess.run(['mutool', 'show', '-g', str(r.tex.d / 'marked.pdf'), 'grep'], capture_output=True, text=True, check=True, encoding='utf-8').stdout
                links = [m[1] for x in objects.splitlines() if '/Subtype/Link' in x and (m := re.search(r'/D\(([^)]*)\)', x))]
                self.assertEqual(sorted(links), ['equation.1'] * 3 + ['lemma.1'] * 2)
                self.assertRegex(''.join(g.text for g in pdf.read(r.tex.d / 'marked.pdf')[0].glyphs).replace(' ', ''), r'X1,Y2,eq\.\(2\),Theorem1,')
                self.assertIn('references that are not defined, and printed as ? or by their key: lost', r.faults)


@unittest.skipUnless(TOOLS, 'needs pdflatex and mutool')
class Repair(unittest.TestCase):
    """Marks that do not compile."""

    def test_an_old_macro_that_does_not_compile_costs_its_own_marks_only(self) -> None:
        # Its definition stands before the text, where no mark can be taken out for it.
        page = '\\documentclass{article}\n%s\n\\begin{document}\nIt begins.\n\n%sIt ends %s.\n\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'old.tex').write_text(page % ('\\newenvironment{claim}[1]{\\def\\name{#1}}{}', '\\begin{claim}{a}\\end{claim}Here is \\name{} too.\n\n', 'there'), encoding='utf-8')
            (d / 'new.tex').write_text(page % ('', '', 'now'), encoding='utf-8')
            r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False)
        self.assertEqual(r.errors, [])
        self.assertEqual({e.gone.strip() for e in r.marks if not e.shown and '\\name' not in e.gone}, set())
        self.assertTrue(any(e.shown and e.gone == 'there' for e in r.marks))

    def test_without_rounds_or_places_only_the_edits_that_fail_go_out(self) -> None:
        # Eight separate faults: a stretch that grew with each of them took every mark of a set of slides out.
        for name, value in (('ROUNDS', 0), ('blame', lambda *a, **k: None)):
            with self.subTest(name), tempfile.TemporaryDirectory() as t, mock.patch.object(repair, name, value):
                r, victims = poisoned(Path(t), 32, 4)
                pipeline.build(r)
                self.assertEqual(r.errors, [])
                self.assertEqual((len(r.marks), len(victims)), (32, 8))
                self.assertEqual([e for e in r.marks if not e.shown], victims)

    def test_an_error_without_a_place_is_found_in_few_runs(self) -> None:
        # A mark that takes the rest of the file as its argument: TeX names no line, and trials with all of the edits took 140
        # runs of the whole file and more (2026-12-29).
        source = '\\documentclass{article}\n\\begin{document}\n' + ''.join(f'Paragraph {n} has old words.\n\n' for n in range(200)) + '\\end{document}\n'
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / 'old.tex').write_text(source, encoding='utf-8')
            (d / 'new.tex').write_text(source.replace('old', 'new'), encoding='utf-8')
            r = pipeline.prepare(d / 'old.tex', d / 'new.tex', d / 'work')
            victim = r.marks[120]
            victim.pieces[0] = engine.Piece(victim.at, tuple('\\long\\def\\TCx##1\\TCy{}\\TCx ' .replace('##', '#') + x for x in victim.pieces[0].levels))
            with mock.patch.object(r.tex, 'run', wraps=r.tex.run) as run:
                pipeline.build(r)
        self.assertEqual((r.errors, [e for e in r.marks if not e.shown]), ([], [victim]))
        self.assertLess(run.call_count, 30)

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

    def test_when_no_mark_compiles_every_edit_goes_out(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.object(repair, 'ROUNDS', 0):
            r, victims = poisoned(Path(t), 8, 1)
            pipeline.build(r)
            self.assertEqual((r.errors, len(victims), [e for e in r.marks if e.shown]), ([], 8, []))
            self.assertTrue((r.tex.d / 'marked.pdf').exists())

    def test_every_edit_that_went_out_is_listed(self) -> None:
        # The worst case, with edits of every kind: what is left is the new source, the definitions of the marks, and the list.
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for name, source in zip(('old.tex', 'new.tex'), made.Paper(random.Random(4)).write()):
                (d / name).write_text(source, encoding='utf-8')
            r = pipeline.prepare(d / 'old.tex', d / 'new.tex', d / 'work')
            for e in r.marks:
                e.drop()
            pipeline.build(r)
            self.assertEqual(r.errors, [])
            self.assertTrue((r.tex.d / 'marked.pdf').exists())
            self.assertTrue(source_kept(r.new, r.marks, r.extra))
            listed = (r.tex.d / 'changes.md').read_text(encoding='utf-8').partition('## Other changes, shown as LaTeX source')[2]
            self.assertGreaterEqual(sum(x.startswith(('  - ', '  + ')) for x in listed.splitlines()), len(r.marks))


if __name__ == '__main__':
    unittest.main()

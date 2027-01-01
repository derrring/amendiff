"""Papers made up for the test, with changes whose place and content are known: made.py [papers] [first seed] [engine].

Each paper is built from a seed: sections, theorems, displayed formulas of many kinds, tables, figures drawn in TeX,
lists, footnotes, citations and macros of its own. A second version is made by a list of planted changes. Every planted
word is a made-up one that occurs nowhere else, so the marked PDF can be asked, for each change, whether the deleted word
is printed in the colour of deletions and the added word in that of additions. The letters coloured in all are set against
the letters of the words in which the two sources differ, to see whether too much is marked.

A formula of a paper in two columns can run off the page without any mark; its words are then not found, marked or not.

Needs pdflatex, or the engine that is named, and mutool.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import partial
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The tests take these papers beside those that they always take, so each run sees new ones. To repeat a run: AMENDIFF_SEED=...
FRESH = int(os.environ.get('AMENDIFF_SEED') or random.SystemRandom().randrange(1000, 10 ** 6))
WORDS = '''the scheme converges when mesh step tends to zero and each solution stays bounded on compact sets we now show that
operator is monotone so comparison holds for every data in this class because estimate does not depend on time horizon
a similar argument gives upper bound of same order while lower one follows from duality as measure has finite second
moment its flow remains tight which proves claim under stated assumption constant may change from line to next'''.split()
CLASSES = ['\\documentclass{article}', '\\documentclass[11pt,twocolumn]{article}', '\\documentclass{amsart}', '\\documentclass[a4paper,12pt]{article}', '\\documentclass{report}']
PREAMBLE = r'''
\usepackage{amsmath,amssymb,amsthm,empheq,graphicx,booktabs,xcolor%s}
\newtheorem{theorem}{Theorem}[section]
\newtheorem{lemma}[theorem]{Lemma}
\theoremstyle{remark}\newtheorem{remark}[theorem]{Remark}
\newcommand{\R}{\mathbb{R}}
\newcommand{\norm}[1]{\lVert #1\rVert}
\newcommand{\pair}[2]{\langle #1,#2\rangle}
\DeclareMathOperator{\dvg}{div}
\newcommand{\term}[1]{\emph{#1}}
\def\eps{\varepsilon}
'''


@dataclass
class Paper:
    """Two versions written side by side. plant() is the only place where they differ."""
    rng: random.Random
    text: list[list[str]] = field(default_factory=lambda: [[], []])
    planted: list[tuple[str, str, str]] = field(default_factory=list)  # what kind of change, deleted word, added word
    labels: list[str] = field(default_factory=list)
    count: int = 0
    narrow: bool = False  # in two columns

    def put(self, old: str, new: str | None = None) -> None:
        self.text[0].append(old)
        self.text[1].append(old if new is None else new)

    def word(self) -> str:
        """A made-up word of letters only."""
        self.count += 1
        n, s = self.count, ''
        for _ in range(3):
            s += 'bdfgklmnprstvz'[n % 14] + 'aeiou'[n % 5]
            n = n // 14 + 3 * n % 11
        return f'q{s}x{chr(97 + self.count % 26)}{chr(97 + self.count // 26 % 26)}'

    def plant(self, kind: str, deleted: bool = True, added: bool = True) -> tuple[str, str]:
        gone, come = self.word() if deleted else '', self.word() if added else ''
        self.planted.append((kind, gone, come))
        return gone, come

    def sentence(self) -> str:
        words = [self.rng.choice(WORDS) for _ in range(self.rng.randint(8, 18))]
        return ' '.join(words).capitalize() + '.'

    def reference(self) -> str:
        return self.rng.choice([f'\\eqref{{{x}}}' if x.startswith('eq') else f'\\ref{{{x}}}' for x in self.labels] or ['the text']) if self.rng.random() < .5 else f'\\cite{{w{self.rng.randint(1, 6)}}}'

    def paragraph(self) -> None:
        sentences = [self.sentence() for _ in range(self.rng.randint(2, 5))]
        if self.rng.random() < .5:
            sentences.insert(1, f'By {self.reference()} and $\\norm{{u_h-u}}\\le C h^{{{self.rng.randint(1, 4)}}}$, \\term{{this bound}} is sharp{self.rng.choice(["", chr(92) + "footnote{" + self.sentence() + "}"])}.')
        old, new = list(sentences), list(sentences)
        action = self.rng.choice(['none', 'none', 'word', 'sentence gone', 'sentence new', 'word in the formula', 'reference gone'])
        k = self.rng.randrange(len(sentences))
        if action == 'word':
            a, b = self.plant('a word')
            old[k], new[k] = (s.replace(' ', f' {x} ', 1) for s, x in ((sentences[k], a), (sentences[k], b)))
        elif action == 'sentence gone':
            old.insert(k, f'This {self.plant("a sentence deleted", added=False)[0]} is no longer needed.')
        elif action == 'sentence new':
            new.insert(k, f'This {self.plant("a sentence added", deleted=False)[1]} is stated for $x\\in\\R^d$.')
        elif action == 'word in the formula':
            a, b = self.plant('a formula in the line')
            old[k], new[k] = (f'{sentences[k]} Here $\\sum_{{i=1}}^{{n}} a_i^2+\\norm{{u}}_{{\\mathrm{{{x}}}}} \\le \\frac{{C}}{{1+t}}$ holds.' for x in (a, b))
        elif action == 'reference gone' and self.labels:
            old.insert(k, f'See {self.plant("a sentence with references deleted", added=False)[0]} in \\cite{{w1,w2}} and \\ref{{{self.rng.choice(self.labels)}}}.')
        self.put(' '.join(old) + '\n\n', ' '.join(new) + '\n\n')

    def display(self) -> None:
        self.count += 1
        label = f'eq:{self.count}'
        rng = self.rng
        change = rng.choice(['none', 'part', 'part', 'row gone', 'row new'])
        shape = rng.choice(['equation', 'align', 'empheq', 'cases', 'split', 'gather', 'multline', 'bracket', 'dollars', 'matrix', 'eqnarray'])
        a = b = ''
        if change == 'part':
            a, b = (f'\\mathrm{{{x}}}' for x in self.plant(f'a part of {shape}'))
        where = rng.randrange(3 if shape in ('equation', 'bracket', 'dollars') else 4)

        def rows(x: str) -> list[tuple[str, str]]:
            s = ['', '', '', '']
            s[where] = x
            # A formula much wider than its column has its end off the page in the second one, where nothing can be shown.
            first, rest = ('', 'f(x)+') if self.narrow else ('-\\partial_t u-\\nu\\Delta u+', 'f(x,m)+\\int_{\\R^d} ')
            return [(f'{first}H(x,\\nabla u{s[0] and "," + s[0]})', f'{rest}\\phi_{{k{s[1]}}}\\,dm,'),
                    ('\\partial_t m-\\dvg(m\\,\\partial_p H)' if self.narrow else '\\partial_t m-\\nu\\Delta m-\\dvg(m\\,\\partial_p H)', f'\\left(\\frac{{\\alpha{s[2]}}}{{1+t}}\\right)^2,'),
                    ('\\norm{u-v_h}_{L^2}', f'\\sum_{{i=1}}^{{N}} a_i^2{s[3]}.')]

        both = [rows(a), rows(b)]
        lines = shape in ('align', 'empheq', 'split', 'gather', 'multline', 'cases', 'eqnarray')
        if change.startswith('row') and lines:
            gone, come = self.plant(f'a row of {shape} {"deleted" if change == "row gone" else "added"}', change == 'row gone', change == 'row new')
            both[0 if gone else 1].insert(rng.randint(0, 3), (f'\\mathrm{{{gone or come}}}(t)', '\\int_0^t g(s)\\,ds,'))

        def write(r: list[tuple[str, str]]) -> str:
            tag = f'\\label{{{label}}}'
            if shape == 'equation':
                return f'\\begin{{equation}}{tag}\n  {r[0][0]} = {r[0][1]} \\qquad {r[1][1]}\n\\end{{equation}}'
            if shape in ('bracket', 'dollars'):
                s = f'{r[0][0]} = {r[0][1]} \\qquad {r[1][1]}'
                return f'\\[ {s} \\]' if shape == 'bracket' else f'$$ {s} $$'
            if shape == 'matrix':
                s = f'A=\\begin{{pmatrix}} {r[0][1].rstrip(",")} & 1 \\\\ 0 & {r[1][1].rstrip(",")} \\end{{pmatrix}}, \\quad \\lambda=\\sqrt{{{r[2][1].rstrip(".")}}}'
                return f'\\begin{{equation}}{tag} ' + (f'\\begin{{gathered}} {s} \\\\ {r[0][0]} \\end{{gathered}}' if self.narrow else f'{s} \\qquad {r[0][0]}') + ' \\end{equation}'
            if shape == 'cases':
                return f'\\begin{{equation}}{tag} w=\\begin{{cases}} ' + ' \\\\ '.join(f'{x} & \\text{{if }} {y}' for x, y in r) + ' \\end{cases}\\end{equation}'
            if shape in ('gather', 'multline'):
                return f'\\begin{{{shape}}}{tag}\n' + ' \\\\\n'.join(f'  {x} = {y}' for x, y in r) + f'\n\\end{{{shape}}}'
            if shape == 'split':
                return f'\\begin{{equation}}{tag}\\begin{{split}}\n' + ' \\\\\n'.join(f'  {x} &= {y}' for x, y in r) + '\n\\end{split}\\end{equation}'
            if shape == 'eqnarray':
                return '\\begin{eqnarray}\n' + ' \\\\\n'.join(f'  {x} &=& {y}{tag if n == 0 else ""}' for n, (x, y) in enumerate(r)) + '\n\\end{eqnarray}'
            head = '\\begin{empheq}[left=\\empheqlbrace]{align}' if shape == 'empheq' else '\\begin{align}'
            return f'{head}\n' + ' \\\\\n'.join(f'  {x} &= {y}{tag if x.startswith("-") else ""}' for x, y in r) + f'\n\\end{{{"empheq" if shape == "empheq" else "align"}}}'

        self.put(write(both[0]) + '\n', write(both[1]) + '\n')
        if shape not in ('bracket', 'dollars'):
            self.labels.append(label)
        self.put(f'where {self.sentence().lower()}\n\n')

    def whole_display(self) -> None:
        deleted = self.rng.random() < .5
        a, b = self.plant('a formula ' + ('deleted' if deleted else 'added'), deleted, not deleted)
        s = f'\\begin{{equation*}} \\mathrm{{{a or b}}}(x)=\\int_0^1 e^{{-s}}\\,ds \\end{{equation*}}\nas {self.sentence().lower()}\n\n'
        plain = s[s.index('as '):]
        self.put(f'We write {s}' if deleted else f'We write {plain}', f'We write {plain}' if deleted else f'We write {s}')

    def statement(self) -> None:
        kind = self.rng.choice(['theorem', 'lemma', 'remark'])
        self.count += 1
        a = b = self.rng.choice(['', '', '[A bound]'])
        x = y = ''
        if self.rng.random() < .4:
            x, y = (f' for a {w} datum' for w in self.plant(f'a word in a {kind}'))
        s = self.sentence()[:-1]
        self.put(*(f'\\begin{{{kind}}}{t}\\label{{th:{self.count}}}\n{s}{w}.\n\\end{{{kind}}}\n\n' for t, w in ((a, x), (b, y))))
        self.labels.append(f'th:{self.count}')

    def table(self) -> None:
        self.count += 1
        label = f'tab:{self.count}'
        cells = [[f'{self.rng.random():.3f}' for _ in range(3)] for _ in range(3)]
        a = b = c = d = ''
        if self.rng.random() < .5:
            a, b = self.plant('a cell of a table')
        if self.rng.random() < .5:
            c, d = (f' and {w} times' for w in self.plant('a word in a caption'))
        for n, (x, y) in enumerate(((a, c), (b, d))):
            body = ' \\\\\n'.join(' & '.join([x if x and k == 1 else f'case {k}', *row]) for k, row in enumerate(cells))
            self.text[n].append(f'\\begin{{table}}[t]\\centering\\caption{{Errors{y}.}}\\label{{{label}}}\n\\begin{{tabular}}{{lrrr}}\\toprule\nrun & $h$ & $2h$ & $4h$ \\\\ \\midrule\n{body} \\\\ \\bottomrule\n\\end{{tabular}}\\end{{table}}\n\n')
        self.labels.append(label)

    def figure(self) -> None:
        self.count += 1
        a = b = ''
        if self.rng.random() < .5:
            a, b = (f' with {w} data' for w in self.plant('a word in a caption'))
        self.put(*(f'\\begin{{figure}}[t]\\centering\\rule{{2cm}}{{1cm}}\\caption{{The domain{x}, see $\\Omega_{{1}}$.}}\\label{{fig:{self.count}}}\\end{{figure}}\n\n' for x in (a, b)))
        self.labels.append(f'fig:{self.count}')

    def items(self) -> None:
        kind = self.rng.choice(['itemize', 'enumerate'])
        rows = [f'\\item {self.sentence()}' for _ in range(3)]
        old, new = list(rows), list(rows)
        if self.rng.random() < .6:
            deleted = self.rng.random() < .5
            a, b = self.plant('an item ' + ('deleted' if deleted else 'added'), deleted, not deleted)
            (old if deleted else new).insert(self.rng.randint(0, 3), f'\\item The {a or b} is an item.')
        self.put(*(f'\\begin{{{kind}}}\n' + '\n'.join(x) + f'\n\\end{{{kind}}}\n\n' for x in (old, new)))

    def section(self, name: str) -> None:
        self.count += 1
        a = b = ''
        if self.rng.random() < .4:
            a, b = (f' {w}' for w in self.plant('a word in a heading'))
        self.put(*(f'\\{name}{{On the bound{x}}}\\label{{s:{self.count}}}\n' for x in (a, b)))
        self.labels.append(f's:{self.count}')

    def lost_section(self) -> None:
        a = self.plant('a heading deleted', added=False)[0]
        b = self.plant('a paragraph deleted', added=False)[0]
        self.put(f'\\section{{The {a} case}}\nHere the {b} was treated.\n\n', '')

    def write(self) -> tuple[str, str]:
        rng = self.rng
        report = rng.choice(CLASSES)
        self.narrow = 'twocolumn' in report
        head = report + PREAMBLE % rng.choice(['', ',hyperref', ',cite'])
        a, b = self.plant('a word in the title') if rng.random() < .5 else ('', '')
        self.put(*(f'{head}\\begin{{document}}\n\\title{{A made-up paper {x}}}\\author{{A. Writer}}\\date{{}}\\maketitle\n' for x in (a, b)))
        for _ in range(rng.randint(3, 5)):
            self.section('section')
            for _ in range(rng.randint(4, 8)):
                rng.choice([self.paragraph, self.paragraph, self.display, self.display, self.whole_display, self.statement, self.table, self.figure, self.items])()
            if rng.random() < .3:
                self.lost_section()
        # The last formula ties the numbers to everything before it.
        self.put('\\section{End}\\label{s:end} As in \\ref{s:end}.\n\\begin{equation}\\label{eq:end} 1=1 \\end{equation}\n\\begin{thebibliography}{9}\n')
        lost = rng.random() < .5
        x = self.plant('a work deleted', added=False)[0] if lost else ''
        for k in range(1, 7):
            s = f'\\bibitem{{w{k}}} A. Writer, {self.sentence()}\n'
            gone = lost and k == 2 and not re.search(r'cite\{(?:w1,)?w2', ''.join(self.text[1]))
            self.put(f'\\bibitem{{w{k}}} A. Writer, {x} {s[s.index("Writer,") + 8:]}' if lost and k == 2 else s, '' if gone else s)
        self.put('\\end{thebibliography}\n\\end{document}\n')
        return ''.join(self.text[0]), ''.join(self.text[1])


ADD, DEL = '#2660a4', '#b03a48'
# Where the list begins in the text of a marked PDF without blanks. The list repeats the changes in their colours, so it is
# no evidence for the marks in the text.
LIST = re.compile(r'Changes(?=p\.\d|title:|$)')


def coloured(pdf: Path) -> list[tuple[str, str]]:
    """The printed text as (colour, text without blanks)."""
    page = subprocess.run(['mutool', 'draw', '-q', '-F', 'stext', str(pdf)], capture_output=True, text=True, errors='replace', check=False, encoding='utf-8').stdout
    out: list[list[str]] = []
    for c, color in re.findall(r'<char [^>]*?c="([^"]*)"[^>]*?color="(#[0-9a-f]{6})', page):
        if not out or out[-1][0] != color:
            out.append([color, ''])
        out[-1][1] += unescape(c)
    return [(c, re.sub(r'[\s\-\u00ad]', '', s)) for c, s in out]


def differing(old: str, new: str) -> int:
    """The letters of the words that a comparison word by word finds deleted or added."""
    a, b = (re.findall(r'[A-Za-z]+', re.sub(r'\\(?:label|begin|end|ref|eqref|cite)\{[^}]*\}|\\[A-Za-z]+', ' ', s[s.index('\\begin{document}'):])) for s in (old, new))
    return sum(len(''.join(a[i:j])) + len(''.join(b[k:m])) for tag, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != 'equal')


def check(seed: int, engine: str = 'pdflatex') -> tuple[int, int, list[str], int, int]:
    paper = Paper(random.Random(seed))
    old, new = paper.write()
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        for name, s in (('old', old), ('new', new)):
            (d / name).mkdir()
            (d / name / f'{name}.tex').write_text(s, encoding='utf-8')
        run = subprocess.run([sys.executable, '-m', 'amendiff', str(d / 'old/old.tex'), str(d / 'new/new.tex'), '-o', str(d / 'out'), '--engine', engine], cwd=ROOT, capture_output=True, text=True, check=False, encoding='utf-8')
        if run.returncode or 'error' in run.stdout:
            keep = Path(tempfile.gettempdir()) / f'made-{seed}'
            keep.mkdir(exist_ok=True)
            (keep / 'old.tex').write_text(old, encoding='utf-8')
            (keep / 'new.tex').write_text(new, encoding='utf-8')
            return len(paper.planted), 0, [f'{seed}: {(run.stderr or run.stdout).strip()[-300:]} (sources in {keep})'], 0, 0
        text = coloured(d / 'out/marked.pdf')
        end = next((n for n, (_, s) in enumerate(text) if LIST.search(s)), None)
        if end is None:
            return len(paper.planted), 0, [f'{seed}: the list of changes was not found in the PDF'], 0, 0
        text = text[:end]
        listed = (d / 'out/changes.md').read_text(encoding='utf-8')
        wrong = []
        by = {c: ''.join(s for color, s in text if color == c).lower() for c in (ADD, DEL)}  # a class may print a title in capitals
        plain = ''.join(s for color, s in text if color not in (ADD, DEL)).lower()
        shown = 0
        for kind, gone, come in paper.planted:
            bad = [w for w, c in ((gone, DEL), (come, ADD)) if w and w not in by[c]]
            shown += not bad
            wrong += [f'{seed}: {kind}: {w} {"is printed without a mark" if w in plain else "is not shown"}{", but listed" if w in listed else ""}' for w in bad]
        letters = sum(len(re.findall(r'[A-Za-z]', s)) for s in by.values())
        return len(paper.planted), shown, wrong, letters, differing(old, new)


def main() -> None:
    papers = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    engine = sys.argv[3] if len(sys.argv) > 3 else 'pdflatex'
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(partial(check, engine=engine), range(first, first + papers)))
    for result in results:
        for line in result[2]:
            print(line)
    print(f'{papers} papers, {sum(r[0] for r in results)} planted changes, {sum(r[1] for r in results)} marked in the right colour; '
          f'{sum(r[3] for r in results)} letters coloured, {sum(r[4] for r in results)} in the words that differ')
    raise SystemExit(any(r[0] != r[1] for r in results))


if __name__ == '__main__':
    main()

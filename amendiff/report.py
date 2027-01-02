"""The list of changes: what changed in each paragraph, where, and on which page.

It is collected from the edits themselves. Page numbers come from SyncTeX, so nothing is added to either file for them,
and section numbers from the .aux file of the clean new version.
"""
from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import groupby
from pathlib import Path
from textwrap import dedent
from types import MappingProxyType
from typing import NamedTuple

from . import biblatex, pdf
from .check import as_written, cited, off_page, read_pages, references, said, silent
from .engine import (
    CALL,
    Edit,
    Missing,
    Names,
    blocks,
    definitions,
    fields,
    inside,
    side_by_side,
)
from .files import Flat
from .formula import beginning
from .marks import ADDED, DELETED, MARKS, Colour
from .pages import Step
from .proof import Proof, Spot
from .reader import (
    CJK_LINE,
    COMMENT,
    HEADING,
    HEADINGS,
    INLINE,
    Atom,
    Reader,
    begin_document,
    end_document,
    group_end,
    past,
    read,
    title_commands,
    without_comments,
)
from .ruler import drawn, places, rulers, stayed
from .tex import (
    BEFORE,
    CLEAN,
    MARKED,
    NUMBERED,
    Error,
    Numbers,
    Tex,
    count,
    labels,
    pages,
    wrote,
)


@dataclass
class Result:
    """The marks of one document and what became of them."""
    tex: Tex  # its folder is the work folder
    old_tex: Tex
    old: str
    new: str
    marks: list[Edit]
    missing: list[Missing]
    extra: str
    numbers: Numbers  # of the labels, which the marked file has to keep
    old_again: bool  # the old version has to run once more to print its contents as they are
    compare_sec: float
    source_changes: bool = False  # as in pipeline.How
    with_list: bool = True  # as in pipeline.How
    rounds: int = 0
    log: list[Step] = field(default_factory=list)
    errors: list[Error] = field(default_factory=list)  # of the marked file as build() left it
    deletions: bool = True  # as in pipeline.How
    faults: list[str] = field(default_factory=list)  # changes that no mark and no entry of the list tells, in words
    flat: Flat | None = None  # the new source with the files that its places came from
    colours: tuple[Colour, Colour] = (ADDED, DELETED)
    references: Callable[[], str] | None = None  # what the marked file reads as its .bbl file, by the levels of the marks
    pages: list[str] = field(default_factory=list)  # what is wrong on the pages of the marked PDF, in words
    tell: Callable[[str], None] = lambda what: None  # as in pipeline.How

    @property
    def unmarked(self) -> int:
        """How many changes the PDF does not mark. In the preamble each line is one."""
        return len(in_preamble(self.old, self.new, self.deletions)) + sum(x.kind != 'note' for x in self.missing) + sum(not e.told for e in self.marks)


def own_lines(text: str, at: list[int]) -> str:
    """The source with a line end in place of the blank before each position, where that prints the same."""
    s = list(text)
    for p in at:
        if p and s[p - 1] == ' ' and not re.search(COMMENT, text[text.rfind('\n', 0, p) + 1:p]) and text[text.rfind('\n', 0, p) + 1:p].strip():
            s[p - 1] = '\n'
    return ''.join(s)


WORD = {'part': 'Part', 'chapter': 'Chapter'}  # what a heading is called in the list; the levels below are sections


def headings(new: list[Atom], text: str, aux: str) -> list[tuple[int, str]]:
    """Where each part, chapter or section begins in the source, and what the list calls it: its number, or for one that has
    none the number of what it is a part of, if that has one. The numbers are in the lines for the table of contents, which can
    have more headings or fewer than the source. A line belongs to the heading with the same title, and between two of these
    to the next one, when there are as many of both: a macro in a title can be written out there."""
    levels = HEADINGS[:HEADINGS.index('paragraph')]
    lines = []
    for x in re.finditer(r'\\contentsline \{(\w+)\}(?=\{)', aux):
        if x[1] in levels:
            line = aux[x.end() + 1:group_end(aux, x.end()) - 1]
            # LaTeX writes \numberline {1}Title, and the classes of the AMS \tocsection {}{1}{Title}.
            found = re.match(r'\\numberline\s*\{([^{}]*)\}|\\toc[a-z]+\s*\{[^{}]*\}\{([^{}]*)\}', line)
            lines.append(((x[1], bare(line[found.end():] if found else line)), (found[1] or found[2] or '').strip(' .') if found else ''))
    out = [(a.start, 'References') for a in new if a.key == '\\begin{thebibliography}'] + [(at - 1, 'References') for at in biblatex.lists_at(text)]
    found_here = [(a, m[1], m[2]) for a in new if a.kind == 'struct' and (m := HEADING.match(a.key)) and m[1] in levels]
    mine = [(a, level) for a, level, star in found_here if not star]
    titles = [(level, bare(short[1] if (short := re.search(r'\[(.+)\]\{$', a.key)) else text[a.end:max(a.end, group_end(text, a.end - 1) - 1)])) for a, level in mine]
    numbers: dict[int, str] = {}
    for _, i, j, p, q in SequenceMatcher(None, titles, [title for title, _ in lines], autojunk=False).get_opcodes():
        if j - i == q - p:
            numbers |= {a.start: n for (a, level), ((there, _), n) in zip(mine[i:j], lines[p:q]) if level == there}
    inside = [''] * len(levels)  # the numbers of the headings that a place is under
    for a, level, _ in found_here:
        k, n = levels.index(level), numbers.get(a.start, '')
        if n and level.startswith('sub') and (whole := inside[k - 1]) and not (n.startswith(whole.split()[-1]) and n != whole):
            n = f'{whole}.{n}'  # REVTeX has a Section A in each of its sections
        inside[k:] = [n, *[''] * (len(levels) - k - 1)]
        out.append((a.start, next((f'{WORD.get(x, "Section")} {n}' for x, n in zip(reversed(levels), reversed(inside)) if n), '')))
    return sorted(out)


def bare(title: str) -> str:
    """The letters and digits of a title, without its commands and labels."""
    return ''.join(re.findall(r'[^\W_]+', re.sub(r'\\label\s*\{[^{}]*\}|\\[A-Za-z@]+', ' ', without_comments(title)))).lower()


class Quotes:
    """Short extracts of deleted and added text, with the numbers that references had or have."""

    def __init__(self, d: Path, new_text: str) -> None:
        self.new_text = new_text
        self.known: dict[str, dict[str, str]] = {}
        self.names: dict[str, Names] = {}
        for kind, job in (('del', BEFORE), ('add', CLEAN)):
            aux = wrote(d / f'{job}.aux')
            self.names[kind] = Names(aux, '', (d / f'{BEFORE}.tex').read_text(errors='replace', encoding='utf-8') if kind == 'del' else new_text)
            bbl = wrote(d / f'{job}.bbl')
            self.known[kind] = self.names[kind].known | {f'b:{k}': f'{{{v}}}' for k, v in (cited(d, job, new_text) or biblatex.labels(bbl)).items()}
        self.titles = dict(re.findall(r'\\newtheorem\*?\s*\{(\w+)\}\s*(?:\[\w*\]\s*)?\{([^{}\\]*)\}', new_text))

    def number(self, kind: str, key: str, cite: bool = False, page: bool = False) -> str:
        value = self.known[kind].get(f'{"b" if cite else "n"}:{key.strip()}', '')
        if page and len(entries := fields(value)) > 1:
            value = entries[1]
        first = value[1:group_end(value, 0) - 1] if value.startswith('{') else value
        return first if re.fullmatch(r'[\w.\-+]{1,12}' if not cite else r'[\w.,\-+ ]{1,80}', first) else re.sub(r'([_&#%$])', r'\\\1', key.strip()) if cite else '?'

    def named(self, kind: str, key: str, clever: bool) -> str:
        """A number with the name that \\autoref or \\cref puts before it, from the kind of the label in the .aux file. The
        list is in English, and so is the name, unless \\newtheorem gives another."""
        n, value = self.number(kind, key), self.known[kind].get(f'n:{key.strip()}', '')
        found = re.match(r'\{\[(\w+)\]', self.known[kind].get(f'n:{key.strip()}@cref', '')) if clever else re.match(r'(\w+?)\*?\.', ([*fields(value), *[''] * 4])[3])
        what = re.sub(r'^(?:sub)+', '', found[1]) if found else ''
        if n == '?' or not what:
            return n
        return f'({n})' if what in ('equation', 'AMS') else f'{self.titles.get(what) or COUNTED.get(what) or what.capitalize()} {n}'

    def reference(self, kind: str, raw: str) -> str:
        m = CALL.fullmatch(raw)
        if not m:
            return ''
        cite = 'cite' in m[1]
        names = m[2] in ('auto', 'c', 'C')
        found = [self.named(kind, k, m[2] != 'auto') if names else self.number(kind, k, cite, m[1] == 'pageref') for k in m[4].split(',')]
        numbers = ', '.join([('; ' if cite and ' ' in ''.join(found) else ', ').join(found), *filter(None, re.findall(r'\[([^\]]*)\]', m[3]))])
        return f'[{numbers}]' if cite else f'({numbers})' if m[2] == 'eq' else numbers

    def held(self, kind: str, raw: str) -> str:
        """The words in the arguments of a long command, such as a line of an algorithm."""
        out, i = [], raw.find('{')
        while 0 <= i and (j := group_end(raw, i)) > 0:
            out.append(raw[i + 1:j - 1])
            i = past(r'\s*', raw, j) if raw[past(r'\s*', raw, j):][:1] == '{' else -1
        said = self.text(kind, side_by_side(out))
        return said if re.search(r'[^\W\d_]', FORMULA.sub('', said)) else ''

    def called(self, kind: str, raw: str, every: bool = False) -> str:
        """What stands for a formula, with its number when it has one, and with every number when that is asked for."""
        found = [f'({n})' for k in re.findall(r'\\label\{([^}]*)\}', raw) if (n := self.number(kind, k)) != '?']
        return f'[formula {", ".join(found if every else found[:1])}]' if found else '[formula]'

    def formula(self, kind: str, raw: str) -> str:
        """A whole formula in an extract: one in a line as it is, a displayed one by its number, or by how it begins."""
        if (name := self.called(kind, raw)) != '[formula]' or not (place := inside(raw)):
            return name
        i, end = place[:2]
        said = raw[i:end] if re.match(r'\$(?!\$)|\\\(', raw) else beginning(raw, i, end)
        return f'\ue002${" ".join(said.split())}$\ue003' if said.strip() else name

    def block(self, at: int, picture: bool = False) -> str:
        """The table, the algorithm or the picture at a place of the new source, with its number when the float around it has a
        caption and a label."""
        name = 'Figure' if picture else 'Algorithm' if re.match(r'\\begin\{(?:algorithm|procedure|function)', self.new_text[at:at + 40]) else 'Table'
        around = r'\w*fig\w*' if picture else r'\w*(?:tab|tbl)\w*|algorithm\w*|procedure|function'
        for m in reversed([*re.finditer(rf'\\begin\{{({around})\*?\}}', self.new_text[:at + 40])]):
            stop = self.new_text.find(f'\\end{{{m[1]}', m.start())
            inside = self.new_text[m.start():stop] if stop > at else ''
            if name == 'Algorithm' and (title := re.search(r'\\caption\s*(?:\[[^\]]*\])?(?=\{)', inside)):  # its lines have labels too
                k = group_end(inside, title.end())
                inside = inside[title.start():past(r'\s*(?:\\label\{[^}]*\})?', inside, k)] if k > 0 else ''
            if len(re.findall(r'\\caption(?![a-z]|\[\])', inside)) == 1 and (found := [n for k in re.findall(r'\\label\{([^}]*)\}', inside) if (n := self.number('add', k)) != '?']):
                return f'{name} {found[0]}'
        return {'Table': 'a table', 'Algorithm': 'an algorithm', 'Figure': 'a picture'}[name]

    def text(self, kind: str, source: str, most: int = 9) -> str:
        """The beginning of a passage: its words, its short formulas and its references."""
        source = as_written(source)
        for start, end, text in reversed([*self.names[kind].macros_in(source)]):
            source = source[:start] + text + source[end:]
        reader = Reader(source)
        reader.read(0, len(source), 0, 'arg')
        out = ''
        end, count = -1, 0.
        for a in (y for x in reader.atoms for y in x.inner or (x,)):
            if a.kind not in INLINE and a.kind != 'display':
                continue
            raw = source[a.start:a.end]
            if '\n' in raw and not raw.startswith(ADDRESS):  # the extract is one line; an address can have a %
                raw = without_comments(raw)
            if a.kind in ('display', 'math'):
                raw = self.formula(kind, raw)
            elif a.kind == 'call':
                raw = self.reference(kind, raw) or len(raw) > LONG and not raw.startswith(ADDRESS) and self.held(kind, raw) or f'\ue000{raw}\ue001'
            # A footnote can stand at a word without a blank.
            gap = ' ' if re.search(r'[\s~]|\\\\', source[max(end, 0):a.start]) or a.start != end and raw[0].isalnum() and out[-1:] not in '([{-/' else ''
            count += 1 if gap or end < 0 else .5 * bool(CJK_LINE.match(raw))  # Chinese and Japanese have no blanks
            if count > most:
                return side_by_side([' '.join(out.split()), '...'])
            out = side_by_side([out, raw]) if gap else out + raw
            end = a.end
        return ' '.join(out.split())


class Place(NamedTuple):
    page: str  # of the new version, as "p. 4", or "title"
    marked: str  # the number of the page in the marked PDF
    title: str  # "title" in the title block, of which TeX tells no page
    section: str
    line: str  # the file and the line, in a document that is in several files
    row: int = 0  # the number in the margin of the marked PDF

    def __str__(self) -> str:
        return ', '.join(x for x in (self.page, self.section, self.line) if x)

    @property
    def linked(self) -> str:
        """The page of the marked PDF, which a click opens."""
        return f'\\TCtopage{{{self.marked}}}' if self.marked else self.title

    @property
    def here(self) -> str:
        """The place for a reader of the marked PDF: page and line, or the section when the line has no number."""
        return ', '.join(x for x in (self.linked, f'l.~{self.row}' if self.row else self.section) if x)


NOWHERE = Place('', '', '', '', '')


Item = tuple[str, str]  # a kind of change, and its extract


class Entry(NamedTuple):
    place: Place
    items: list[Item]  # what changed
    name: str = ''  # of the environment that is shown as source

    @property
    def printed(self) -> list[Item]:
        """What its line in the PDF tells. A picture is told at the end."""
        return [x for x in self.items if x[0] != 'picture']


# In an extract a command of the document, and a formula, stand between two characters that no text has.
COMMAND = re.compile('\ue000([^\ue001]*)\ue001')
FORMULA = re.compile('\ue002([^\ue003]*)\ue003')
LONG = 60  # letters of a command of the document that the list prints; of a longer one it has the words
ADDRESS = '\\href', '\\url'  # what tells two of these apart is no word
COUNTED = {'algocf': 'Algorithm', 'AlgoLine': 'Line', 'enumi': 'Item', 'enumii': 'Item', 'enumiii': 'Item'}  # counters with a name of their own
PRINTS = re.compile(r'(?<![\\A-Za-z@])[^\W_]|[^\w\s\\{}~@]|\\[^A-Za-z@]')  # what prints something, if it is not the name of a command
PARTED = {'split': 'new paragraph', 'join': 'joined to the paragraph before'}  # the marks that say so, and the list
DOTS = 'dots', '...'  # what the list has for the text between two changes
LINE = re.compile(r'\\;|\\[a-z]?[A-Z]')  # between two lines of an algorithm
TRIALS = 12  # how often the list is compiled at most; the last time with words only
# A link to a page by its number, for which nothing has to stand on that page and no package is needed.
TO_PAGE = (r'\def\TCtopage#1{\mbox{\ifdefined\pdfextension\pdfextension startlink attr{/Border[0 0 0]} goto page #1 {/XYZ null 99999 null}\relax p. #1\pdfextension endlink\relax'
           r'\else\ifdefined\pdfstartlink\pdfstartlink attr{/Border[0 0 0]} goto page #1 {/XYZ null 99999 null}\relax p. #1\pdfendlink'
           r'\else\special{pdf:bann << /Type /Annot /Subtype /Link /Border [0 0 0] /Dest [@page#1 /XYZ null 99999 null] >>}p. #1\special{pdf:eann}\fi\fi}}')
LIST_HEAD = '\\noindent{\\large\\bfseries Changes}'  # in the marked file, the list begins here


def rows_of(formula: str) -> list[tuple[int, int]]:
    """Where the rows of a displayed formula begin and end that has several labels: with one label it is one row. The rows of
    a matrix, a \\cases or a \\substack in it are not its own."""
    out, depth, start = [], 0, 0
    for m in re.finditer(r'%.*|\\(?:begin|end)(?![A-Za-z])|\\.|[{}]', formula) if formula.count('\\label') > 1 else ():
        depth += {'\\begin': 1, '{': 1, '\\end': -1, '}': -1}.get(m[0], 0)
        if m[0] == '\\\\' and depth == 1:
            out.append((start, m.start()))
            start = m.end()
    return [*out, (start, len(formula))]


def code(s: str) -> str:
    """A piece of source as TeX prints it, with places to break the line. Only letters, digits and a few signs stand as they
    are: a package can make any other character a command, and a font can join two of them."""
    return ''.join(chr(92) + ' ' if c == ' ' else c if c.isalnum() or c in '.()' else f'{chr(92)}allowbreak /' if c == '/' else f'{"" if c in "{}" else chr(92) + "allowbreak "}\\char{ord(c)}{{}}' if c.isascii() else c for c in s)


def shown(kind: str, q: str, plain: bool) -> str:
    """An extract in its mark: only what changed has one, and only that is quoted. A command of the document stands there as it is, and as source where it does not compile
    (plain), is long, or has a percent sign, which would begin a comment. Source has the colour only, so that a line can be
    broken in it."""
    mark, colour = f'\\TC{kind}', f'\\color{{tc{kind}}}'
    out = []
    for k, x in enumerate(COMMAND.split(q)):
        if k % 2 == 0:  # TeX makes a formula in a box one that a line can be broken in, when it is long
            out += [(f'{mark}box{{{y}}}' if n % 2 else f'{mark}{{{y}}}') if y else '' for n, y in enumerate(FORMULA.split(x))]
        elif plain or len(x) > LONG or '%' in x:
            out.append(f'{{{colour}\\texttt{{{code(x)}}}}}')
        else:
            out.append(f'{mark}{{\\mbox{{{x}}}}}')
    return ''.join(out)


def in_lines(old: str, new: str) -> list[tuple[str, str]]:
    """The lines that differ between two forms of a block, or none when less than two thirds of its lines stayed."""
    a, b = ([x.rstrip() for x in (head + end + dedent(rest)).splitlines()] for head, end, rest in (s.expandtabs(4).partition('\n') for s in (old, new)))
    match = SequenceMatcher(None, a, b, autojunk=False)
    if match.ratio() < 2 / 3:
        return []
    return [(kind, x) for op, i, j, p, q in match.get_opcodes() if op != 'equal' for kind, xs in (('del', a[i:j]), ('add', b[p:q])) for x in xs if x]


def in_preamble(old: str, new: str, deletions: bool) -> list[tuple[str, str]]:
    """The lines of the preamble that changed, without those of the title, which is marked. A comment is no line."""
    heads = []
    for s in (old, new):
        end = begin_document(s).start(1)
        for i, j in reversed(title_commands(s, end)):
            s, end = s[:i] + s[j:], end - (j - i)
        heads.append([line for x in without_comments(s[:end]).splitlines() if (line := x.strip())])
    a, b = heads
    changed = [(i, j, p, q) for op, i, j, p, q in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op != 'equal']
    return [(kind, x) for i, j, p, q in changed for kind, xs in (('del', a[i:j] if deletions else []), ('add', b[p:q])) for x in xs]


def without_number(log: Path) -> list[str]:
    """What the last run printed as a question mark or by its key: no label or entry has that name, or, for cleveref, the
    kind of what it names has none."""
    found = re.findall(r"Warning: (?:(?:Reference|Citation) [`'](.*?)' on page .*? undefined|\S+ reference format for label type `(.*?)' undefined)", wrote(log))
    return [f'references that are not defined, and printed as ? or by their key: {said(Counter((a or b).replace("TCold:", "") for a, b in found))}'] if found else []


class Locator:
    """Where a position of the new source is: its page in both PDFs, its section, and its file and line."""

    def __init__(self, r: Result, new: list[Atom], begin: int) -> None:
        self.text, self.flat = r.new, r.flat
        self.tables = {job: pages(r.tex.d, job) for job in (NUMBERED, MARKED)}
        self.order = {job: sorted(table) for job, table in self.tables.items()}
        self.front = next((a.start for a in new if a.key == '\\maketitle'), begin)  # the title block ends here
        self.numbered = own_lines(r.new, [e.at for e in r.marks])
        self.parts = headings(new, r.new, wrote(r.tex.d / f'{CLEAN}.aux'))
        self.put = sorted((p.at, a, b) for e in r.marks if e.shown for p, (a, b) in zip(e.pieces, e.lines))  # the lines of each piece of a mark

    def page(self, job: str, line: int, in_title: bool) -> str:
        """The page of a line of a source. A line without a page of its own was taken as an argument before it was
        set, as a slide of beamer is, or a table inside \\resizebox{...}{!}{...}; it is set where the argument ends, at
        the next line that has a page. What the title block takes gets no page: the class prints it where it likes,
        an address often at the end."""
        table, lines = self.tables[job], self.order[job]
        if line in table:
            return str(table[line])
        if in_title or not lines:
            return ''
        return str(table[lines[min(bisect_left(lines, line), len(lines) - 1)]])

    def place(self, at: int, first: int = 0) -> Place:
        """first: the line of the position in the marked file, when a mark knows it."""
        text, in_title = self.text, at < self.front
        if not first and self.put:
            k = max(bisect_left(self.put, (at + 1,)) - 1, 0)
            p, a, b = self.put[k]
            first = b + text.count('\n', p, at) if p <= at else a - text.count('\n', at, p)
        k = bisect_left([p for p, _ in self.parts], at) - 1
        front_page = 'title' if in_title else ''
        in_new = self.page(NUMBERED, self.numbered.count('\n', 0, at) + 1, in_title)
        in_marked = self.page(MARKED, first, in_title) if first else in_new  # without any mark the pages are the same
        return Place(in_new and f'p. {in_new}' or front_page, in_marked, front_page, self.parts[k][1] if k >= 0 else '', self.line(at))

    def line(self, at: int) -> str:
        """The file and the line, in a document that is in several files."""
        return self.flat.place(at + len(self.text[at:]) - len(self.text[at:].lstrip())) if self.flat and self.flat.several else ''


class Teller:
    """What the list says of the changes of a paragraph."""

    def __init__(self, r: Result, new: list[Atom], starts: list[int], quotes: Quotes) -> None:
        self.text, self.starts, self.quotes = r.new, starts, quotes  # starts: of the paragraphs
        self.single = [y for x in new for y in x.inner or (x,)]
        self.places = [a.start for a in self.single]
        self.told: set[int] = set()  # the tables that have their entry
        self.tables = {e.table: 'changed in many places' + ('; its old form follows it' if e.shown else '') for e in r.marks if e.kind == 'del'}
        self.tables |= {at: f'changed in {n} cells' for at, n in Counter(e.table for e in r.marks if e.kind == 'cell').items()}
        self.wordless: list[tuple[int, str, str]] = []  # place, kind and source of the changes without a word to quote

    def between(self, last: int, at: int) -> Item | None:
        """What parts two changes in the list: three dots for the text between them, without which "$n$ even" that became
        "even $n$" is one word twice, nothing to see for a comma, and None where nothing is between them."""
        kept = [a for a in self.single[bisect_left(self.places, last):bisect_left(self.places, at)] if a.kind in INLINE or a.kind == 'display']
        words = any(a.kind in ('math', 'display') or re.search(r'\w', self.text[a.start:a.end]) for a in kept)
        return DOTS if words else ('', '') if kept else None

    def table(self, e: Edit) -> list[Item]:
        """A table has one entry, however many of its cells changed."""
        if e.table in self.told:
            return []
        self.told.add(e.table)
        return [('note', f'{self.quotes.block(e.table)} {self.tables.get(e.table, "is new")}')]

    def formula(self, e: Edit) -> list[Item]:
        """The numbers of the rows that changed, and each change."""
        a = self.single[bisect_right(self.places, e.at) - 1]
        formula = self.text[a.start:a.end]
        changed_rows = ''.join(formula[i:j] for i, j in rows_of(formula) if any(p.levels[0] and i <= p.at - a.start <= j for p in e.pieces))
        out = [('formula', self.quotes.called('add', without_comments(changed_rows), every=True))]
        for k, step in enumerate(dict.fromkeys(e.steps)):
            out += [DOTS] * (k > 0) + [(kind, f'\ue002${" ".join(without_comments(s).split())}$\ue003' if len(s) <= 40 else '[a part]') for kind, s in zip(('del', 'add'), step) if s]
        return out

    def items(self, group: list[Edit]) -> list[Item]:
        """The changes of a group of edits, in their order. Those without a word go to `wordless`."""
        text, quotes = self.text, self.quotes
        items: list[Item] = []
        begins = group[0].at  # of the added words that the last item quotes
        last = -1  # where the last change ends that the items tell in words
        for before, e in zip([group[0], *group], group):
            n = len(items)
            if e.table >= 0 or e.kind == 'picture':
                items += self.table(e) if e.table >= 0 else [('picture' if e.old_shot else 'note', pictured(quotes, e))]
                last = -1
                continue
            if e.kind == 'entry':
                items += referred(quotes, e)
                continue
            if e.kind in PARTED:
                items.append(('note', f'{PARTED[e.kind]}: ' + quotes.text('add', text[e.at:next(iter(self.starts[bisect_right(self.starts, e.at):]), None)], 5)))
                continue
            if items and ('cell' in (before.kind, e.kind) or None not in (before.said, e.said) and LINE.search(text[before.at:e.at]) or (before.kind, e.kind) == ('del', 'add') and '\\\\' in text[before.at:e.at]):
                items.append(('', ''))  # two cells or lines, or a row that went and another one that came
            if e.kind == 'change':
                items += self.formula(e)
            elif e.kind == 'cell' and (both := [(kind, q) for kind, s in (('del', e.gone), ('add', e.come)) if (q := quotes.text(kind, s))]):
                items += both
            elif before is not e and before.kind == e.kind == 'add' and before.said is e.said is None and items and items[-1][0] == 'add' and not PRINTS.search(without_comments(text[before.pieces[-1].at:e.at])):
                items[-1] = 'add', quotes.text('add', text[begins:e.pieces[-1].at])  # only commands stand between the two
            elif e.said == '':  # the end of a block, which its beginning tells
                continue
            elif e.kind != 'cell' and (q := quotes.text(e.kind, e.said or e.gone or e.come)):  # a cell without a word holds a picture or commands
                if e.kind == 'add' and re.search(r'\\begin\{[^{}]*\}\s*\[$', text[max(e.at - 60, 0):e.at]) and text[e.pieces[-1].at] == ']':
                    q = f'({q})'  # the title of a theorem, as deleted ones have it
                items.append((e.kind, q))
                begins = e.at
            else:
                self.wordless += [(e.at, kind, s) for kind, s in (('del', e.gone), ('add', e.come)) if s]
            if len(items) > n and 'cell' not in (before.kind, e.kind) and 0 <= last < e.at and (parted := self.between(last, e.at)):
                items.insert(n, ('', '') if n and items[n - 1][1].endswith('...') else parted)
            last = max(last, e.pieces[-1].at)
        return items


def grouped(marks: list[Edit], starts: list[int], where: Locator) -> list[list[Edit]]:
    """The edits that share an entry: those of a paragraph. What was deleted before a paragraph has one of its own, and so has each
    file of a paragraph that is in several."""
    groups: dict[tuple[int, bool, str], list[Edit]] = {}
    for e in sorted((e for e in marks if e.told or e.kind in PARTED), key=lambda e: e.at):
        at = e.at
        k = bisect_left(starts, at)
        alone = e.kind == 'del' and k < len(starts) and starts[k] == at
        groups.setdefault((k if alone else bisect_right(starts, at), not alone, where.line(at).rpartition(':')[0] + (e.entry or PARTED.get(e.kind, '') and str(at))), []).append(e)
    return [*groups.values()]


def as_source(source: list[tuple[int, str, str]], where: Locator) -> list[Entry]:
    """The entries of what is shown as source: place, kind and text of each change. A block stands by itself, under the name of its
    environment; the rest of a place goes together."""
    out: list[Entry] = []
    for at, found in groupby(sorted(source, key=lambda x: (x[0], x[1] == 'add')), key=lambda x: x[0]):
        parts: dict[str, list[Item]] = {'': []}
        for _, kind, s in found:
            m = re.match(r'\s*\\begin\{([^{}]*)\}', s) if '\n' in s.strip() else None
            parts.setdefault(m[1] if m else '', []).append((kind, s))
        for name, texts in parts.items():
            lines = in_lines(texts[0][1], texts[1][1]) if name and [kind for kind, _ in texts] == ['del', 'add'] else []
            items = lines or [(kind, s if len(s) <= 90 else s[:90] + ' ...') for kind, s in ((kind, ' '.join(s.split())) for kind, s in texts)]
            if out and not name and (out[-1].place, out[-1].name) == (where.place(at), ''):
                out[-1].items.extend(items)
            elif items:
                out.append(Entry(where.place(at), items, name))
    return out


def entries(r: Result, rows: Mapping[int, Mapping[int, int]]) -> tuple[list[Entry], list[Entry], list[tuple[str, str]]]:
    """One entry for each changed paragraph, and one for each place with a change that is shown as source: one that the text
    does not mark, or of which it marks only that the whole block changed. And the pictures that changed or went, each with
    its title and its LaTeX, one line for the end of the marked file. rows: the line in the margin of each page where a mark is."""
    new, begin = read(r.new)
    starts = [new[b[0]].start for b in blocks(new)]
    where, quotes = Locator(r, new, begin), Quotes(r.tex.d, r.new)
    teller = Teller(r, new, starts, quotes)
    number_of = {id(e): n for n, e in enumerate(r.marks)}
    out: list[tuple[int, Entry]] = []  # with the place in the source
    for group in grouped(r.marks, starts, where):
        if not (items := teller.items(group)):
            continue
        at, lines = group[0].at, group[0].lines
        place = where.place(at, lines[0][0] if lines else 0)
        if place.marked and (seen := next((rows[n] for e in group if (n := number_of[id(e)]) in rows), None)):
            here = min(seen, key=lambda n: abs(n - int(place.marked)))  # a title is in the contents and in the head of a page too
            place = place._replace(marked=str(here), row=seen[here])
        if group[0].entry:  # biblatex prints all entries from one line of the source, which has only one page
            place = place._replace(page='')
        out.append((at, Entry(place, items)))
    out += [(x.at, Entry(where.place(x.at), [('note', x.text)])) if x.at >= 0 else (len(r.new), Entry(NOWHERE, [('note', x.text)])) for x in r.missing if x.kind == 'note']
    source = [(x.at, x.kind, x.text) for x in r.missing if x.kind != 'note'] + [(e.at, k, s) for e in r.marks if not e.told for k, s in (('del', e.gone), ('add', e.come)) if s]
    pictures = []
    for e in sorted((e for e in r.marks if e.old_shot and e.told), key=lambda e: e.at):
        name = quotes.block(e.at, True) if e.come else 'a picture that was deleted'
        sizes = ''.join(f'{{{s.page}}}{{{s.width}}}{{{s.height}}}' if s else '{0}{0}{0}' for s in (e.old_shot, e.new_shot))
        title = f'{where.place(e.at, e.lines[0][0] if e.lines else 0).linked}: {name}'
        pictures.append((title, f'\\TCbeside{{{e.number}}}{{{title}}}{sizes}'))
    return [x for _, x in sorted(out, key=lambda y: y[0])], as_source(source + teller.wordless, where), pictures


def referred(quotes: Quotes, e: Edit) -> list[Item]:
    """What came, went or changed in the references of biblatex: the number of the entry, and each change."""
    key = e.entry.removeprefix('TCold:')
    label = quotes.known['add' if key == e.entry else 'del'].get(f'b:{key}', f'{{{key}}}')[1:-1]
    label = label if '\\' in label else re.sub('[{}]', '', label)
    out = [('formula', f'[reference {label}]')]
    for k, step in enumerate(e.steps):
        out += [DOTS] * (k > 0) + [(kind, q) for kind, s in zip(('del', 'add'), step) if s and (q := quotes.text(kind, s))]
    return out


def pictured(quotes: Quotes, e: Edit) -> str:
    """What became of a picture."""
    if not e.come:
        return 'a picture was deleted' + (', shown at the end' if e.old_shot else '')
    return f'{quotes.block(e.at, True)} ' + ('is new' if not e.gone else 'changed' + (', both are shown at the end' if e.old_shot else ''))


def typeset(items: Sequence[Item], level: int = 0, plainly: Mapping[Item, int] = MappingProxyType({})) -> str:
    """The changes of an entry as LaTeX. level: 0 as they are, though a long command of the document is shown as source, 1 with
    all of these commands as source, 2 with words only. plainly: the changes that need a higher level."""
    out = ''
    for (kind, q), (_, before) in zip(items, [('', ''), *items]):
        own = max(level, plainly.get((kind, q), 0))
        gap = '' if re.match(r'[,.;:)](?!\.)', q) and not before.endswith('...') else ' '
        if own > 1:
            q = re.sub(r'\\[A-Za-z@]+|[\\{}^_&#%~\ue000\ue001]', ' ', FORMULA.sub('[formula]', q))
        if kind:
            out += gap + (q if kind in ('formula', 'note', 'dots') else shown(kind, q, own > 0))
    return out.lstrip()


def write_list(found: list[Entry], source: list[Entry], to: Path, with_source: bool, level: Counter[int], pictures: Sequence[tuple[str, str]] = (), plainly: Mapping[Item, int] = MappingProxyType({})) -> str:
    """Writes the list as Markdown, and returns it as LaTeX for the end of the marked file, with the pictures, and with the
    changes shown as source only when they are asked for. An entry is one line there, and `level` says how plainly to print
    it, by the number of that line, as in typeset(), and `plainly` says it of a change. A picture that changed is told by its title at the end, and only by this at 2,
    where it did not compile."""
    word, sign = {'del': 'deleted', 'add': 'added'}, {'del': '-', 'add': '+'}
    text, tex = ['# Changes', ''], ['', f'\\clearpage\\par{LIST_HEAD}\\par\\medskip', '{\\small\\raggedright' + TO_PAGE]
    for entry in found:
        place, items, _ = entry
        said: list[str] = []
        for (kind, q), (before, p) in zip(items, [('', ''), *items]):
            if (before, kind) == ('del', 'add'):
                said[-1] = f'"{p}" changed to "{q}"'
            elif kind and kind != 'dots':
                said.append(f'{q}:' if kind == 'formula' else q if kind in ('note', 'picture') else f'{word[kind]} "{q}"')
        text.append('- ' + (f'{place}: ' if str(place) else '') + re.sub('[\ue000-\ue003]', '', '; '.join(said).replace(':;', ':')))
        if not entry.printed:
            continue
        tex.append(f'\\noindent {f"{place.here}: " if place.here else ""}{typeset(entry.printed, level[len(tex)], plainly)}\\par')
    if source:
        title = 'Other changes, shown as LaTeX source'
        text += ['', f'## {title}', '']
        rule = '\\medskip\\noindent\\rule{\\linewidth}{.4pt}\\par\\nobreak' if found else ''
        below = [f'{rule}\\medskip\\noindent{{\\bfseries {title}}}\\par\\nobreak']
        for place, items, name in source:
            text += [f'- {", ".join(x for x in (str(place), name) if x) or "in the source"}:', '', '  ````diff', *(f'  {sign[kind]} {s}' for kind, s in items), '  ````', '']
            if level[len(tex) + len(below)]:
                items = [(kind, s.encode('ascii', 'replace').decode()) for kind, s in items]
            named = ', '.join(x for x in (place.here, name and f'\\texttt{{{code(name)}}}') if x)
            below.append(f'\\smallskip\\noindent {named or "in the source"}:\\par\\nobreak' + ''.join(
                f'\\noindent\\hangindent3em{{\\color{{tc{kind}}}\\texttt{{{code(f"{sign[kind]} {s}")}}}}}\\par' for kind, s in items))
        tex += below if with_source else []
    if pictures:
        tex.append('\\bigskip\\noindent{\\normalsize\\bfseries Changed pictures}\\par\\nobreak')
        for title, both in pictures:
            tex.append(both if level[len(tex)] < 2 else f'\\noindent {title}\\par')
    to.write_text('\n'.join(text) + '\n', errors='replace', encoding='utf-8')
    return '\n'.join([*tex, '}\n']) if len(tex) > 3 else ''


def look(clean: list[pdf.Page], marked: list[pdf.Page], spots: list[Spot]) -> list[str]:
    """What is wrong on the pages of the marked PDF, before the list is added."""
    off = off_page(clean, marked)
    return ([f'text runs off the page in marked.pdf on p. {", ".join(map(str, off))}'] if off else []) + list(dict.fromkeys(map(str, spots)))


def unsaid(d: Path, clean: list[pdf.Page], marked: list[pdf.Page], old: str, new: str, listed: list[str], deletions: bool, colours: tuple[Colour, Colour], in_list: bool = False) -> list[str]:
    """What the two versions print differently although no mark and no entry of the list says so. in_list: the
    references of biblatex are marked."""
    bbl = [wrote(d / f'{x}.bbl') for x in (BEFORE, CLEAN)]
    written = ['\\begin{thebibliography}' in without_comments(s) for s in (old, new)]  # in the document, where it is marked
    first, second = (references(s if here else b) for s, b, here in zip((old, new), bbl, written))
    out = []
    if any(bbl) and not written[1] and first != second and not in_list:
        kinds = (('new', [k for k in second if k not in first]), ('gone', [k for k in first if k not in second]), ('changed', [k for k in second if first.get(k, second[k]) != second[k]]))
        out.append('the references are not marked: ' + '; '.join(f'{len(keys)} {kind} ({", ".join(keys[:8])}{" ..." if len(keys) > 8 else ""})' for kind, keys in kinds if keys))
    if not (d / f'{BEFORE}.pdf').exists():
        return [*out, 'the pages of the two versions are not compared, since the old one gave no PDF']
    # The list has \\begin{thm}, and the page has the title that both versions give to it.
    titles = set.intersection(*(set(re.findall(r'\\newtheorem\*?\s*\{[^{}]*\}\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}', s)) for s in (old, new)))
    told = [] if in_list else bbl  # what the marks and the list leave out is to be found on the pages
    gone, come = silent(read_pages(d / f'{BEFORE}.pdf'), clean, marked, [old, new, *bbl], [*listed, *told, *titles], colours)
    return out + [f'words that only the PDF of the {which} version prints, and that are neither marked nor listed: {said(words)}'
                  for which, words in (('old', gone if deletions else None), ('new', come)) if words]


def list_end(text: str, end: int) -> int:
    """Where the list goes: before \\end{document}, and before the end of an environment behind which there are no Chinese characters."""
    m = re.search(r'\\end\{(CJK\*?)\}\s*(?:\\clearpage\s*)?\Z', text[:end])
    return m.start() if m else end


# After each trial the groups are shut that it left open, so that one entry does not spoil the next ones.
TRY = (r'\edef\TClevel{\the\currentgrouplevel}\def\TCendtry{\gdef\TCtimes{0}\TCendone}\def\TCendone{\ifnum\numexpr(\currentgrouplevel-\TClevel)*(30-\TCtimes)>0 '
       r'\xdef\TCtimes{\the\numexpr\TCtimes+1}\ifcase\currentgrouptype\or\egroup\or\egroup\or\egroup\or\egroup\or\egroup\or\crcr\egroup\or\egroup\or'
       r'\or\egroup\or\egroup\or\egroup\or\egroup\or\egroup\or\endgroup\or$\or\right.\fi\expandafter\TCendone\fi}')


def number(tex: Tex, new: str, marks: list[Edit], extra: str = '', found: Sequence[Entry] = ()) -> dict[Item, int]:
    """The run that tells the pages of the new version. It needs the contents of the clean version as well as its references:
    without them the table of contents is empty, and every page after it has too low a number. Behind the text it tries the
    changes that the list will have, in boxes that are not printed, and gives the level for typeset() of each that does not
    compile as it is. Else the last run finds them, and each time it does the whole document runs again."""
    text = own_lines(new, [e.at for e in marks])
    tries = [(item, level, line) for item in dict.fromkeys(x for entry in found for x in entry.printed if '\\' in x[1] or '\ue002' in x[1]) for level in (0, 1) if '\\' in (line := typeset([item], level))]
    if tries:
        begin, end = begin_document(text).start(1), list_end(text, end_document(text))
        # A file, so that no line has another number. The marks let TeX stretch the lines more; the pages here have none.
        (tex.d / f'{NUMBERED}-marks.tex').write_text(f'\\AtBeginDocument{{\\edef\\TCstretch{{\\the\\emergencystretch}}}}{definitions(extra)}\\AtBeginDocument{{\\emergencystretch\\TCstretch}}\n', errors='surrogateescape', encoding='utf-8')
        first = text.count('\n', 0, end) + 3
        tail = ''.join(f'\\setbox0\\vbox{{\\small\\raggedright\\noindent {line}\\par}}\\TCendtry\n' for _, _, line in tries)
        tex.start(NUMBERED)
        (tex.d / f'{NUMBERED}.tex').write_text(f'{text[:begin]}\\input{{"{tex.d.as_posix()}/{NUMBERED}-marks"}}{text[begin:end]}\n{TRY}\n{tail}\\typeout{{TCTRIED}}\n{text[end:]}', errors='surrogateescape', encoding='utf-8')
        wrong = {e[1] - first for e in tex.run(NUMBERED, synctex=True) if e[0].endswith(f'{NUMBERED}.tex')}
        if '\nTCTRIED\n' in wrote(tex.d / f'{NUMBERED}.log') and (tex.d / f'{NUMBERED}.synctex.gz').exists():
            fails = {(item, level) for k, (item, level, _) in enumerate(tries) if k in wrong}
            return {item: 2 if (item, 1) in fails else 1 for item, level in fails if level == 0}
    tex.start(NUMBERED)
    (tex.d / f'{NUMBERED}.tex').write_text(text, errors='surrogateescape', encoding='utf-8')
    tex.run(NUMBERED, synctex=True)
    return {}


def finish(r: Result, runs: int, proof: Proof | None, spots: Sequence[Spot], plainly: Mapping[Item, int]) -> tuple[list[Error], list[str], list[str]]:
    """The last runs: the marked file, unless the repair left it ready, after so many runs of it, and with the list at its end if it is wanted.
    The errors that are left, what no mark and no entry says, and what is wrong on the pages."""
    tex, d, marks = r.tex, r.tex.d, r.marks
    marked = (d / f'{MARKED}.tex').read_text(errors='surrogateescape', encoding='utf-8')
    changed_before = in_preamble(r.old, r.new, r.deletions)

    def told(places_of: Mapping[int, Mapping[int, int]]) -> tuple[list[Entry], list[Entry], list[tuple[str, str]]]:
        listed, source, pictures = entries(r, places_of)
        return listed, [Entry(NOWHERE._replace(page='preamble', title='preamble'), changed_before), *source] if changed_before else source, pictures

    if found := [] if runs else tex.run(MARKED, synctex=True):
        listed, source, pictures = told({})  # there is a list also when there is no PDF
        write_list(listed, source, d / 'changes.md', r.source_changes, Counter(), pictures, plainly)
        return found, [], []
    measured, marked = marked, marked.replace('\\TClist\n', '')  # it is for the run that was measured only
    before = labels(d / f'{MARKED}.aux')
    log = wrote(d / f'{MARKED}.log')
    length = shipped = count(d / f'{MARKED}.log')
    if m := re.search(r'(?m)^TCLIST (\d+)', log):  # what a class prints behind the last page, as the notes of REVTeX, will come behind the list
        length = int(m[1]) - 1
    try:
        clean, now_marked = (proof.new, proof.pages) if proof and proof.pages else (read_pages(d / f'{CLEAN}.pdf'), read_pages(d / f'{MARKED}.pdf'))
        texts = [x.text for x in r.missing if x.kind != 'note'] + [s for e in marks for s in (e.gone, e.come)]
        texts += ['algorithm'] if any(e.said is not None for e in marks) else []  # its caption begins with this word
        faults, pages_wrong = unsaid(d, clean, now_marked, r.old, r.new, texts, r.deletions, r.colours, any(e.entry for e in marks)), look(clean, now_marked, list(spots))
    except pdf.Unreadable as e:
        now_marked, faults, pages_wrong = [], [], [f'the pages are not checked: {e}']
    # A document that prints four pages on one sheet, or throws one away, has other pages than it counts.
    counts = f'\nTCEND {shipped}\n' in log
    numbered = {n: x for n, x in rulers(d / f'{MARKED}.synctex.gz', now_marked).items() if n <= length} if counts else {}
    listed, source, pictures = told(places(log, numbered) if counts else {})
    plain = marked
    if listed:  # the numbers need no other run, and the marked file has them for whoever compiles it again
        marked = marked.replace(MARKS, MARKS + drawn(numbered), 1)
    faults += without_number(d / f'{MARKED}.log')
    end = list_end(marked, len(marked.rsplit('\\end{document}', r.new[end_document(r.new):].count('\\end{document}'))[0]))  # the marked file has as many behind it
    # What does not compile in the list costs the entry it stands in, and all of them only when that does not help.
    level, first = Counter[int](), marked[:end].count('\n') + 1
    for trial in range(TRIALS):
        tail = write_list(listed, source, d / 'changes.md', r.source_changes, level, pictures, plainly)
        tail = tail if r.with_list else ''
        (d / f'{MARKED}.tex').write_text(marked[:end] + tail + marked[end:], errors='surrogateescape', encoding='utf-8')
        found, now = tex.run(MARKED), labels(d / f'{MARKED}.aux')
        if not found and not r.numbers.wrong(now, before):
            if runs == 1 and listed and not stayed(log, wrote(d / f'{MARKED}.log'), length):
                # The first run read the pages of the clean version, and a longer number moved a line: it is measured again.
                (d / f'{MARKED}.tex').write_text(measured, errors='surrogateescape', encoding='utf-8')
                return finish(r, 0, None, spots, plainly)  # without proof, whose pages are those before it
            if pictures and '\\TCnopicture{' in marked:  # it says on which page the picture is, which the .aux file tells since this run
                found = tex.run(MARKED)
            if out := len(pictures) - tail.count('\\TCbeside'):
                pages_wrong.append(f'{out} of the {len(pictures)} pictures that changed or were deleted do not compile at the end of marked.pdf')
            return found, faults, pages_wrong + ['the list of changes is not in marked.pdf'] * (tail != '' and count(d / f'{MARKED}.log') <= length)
        lines = range(3, tail.count('\n') - 1)
        failed = {n for e in found if (n := e[1] - first) in lines and level[n] < 2}
        if all(level[n] > 1 for n in lines):
            break
        level.update(failed if failed and trial < TRIALS - 2 else dict.fromkeys(lines, 2))
    # The list stays a file of its own when it does not compile here.
    (d / f'{MARKED}.tex').write_text(plain, errors='surrogateescape', encoding='utf-8')
    return tex.run(MARKED), faults, pages_wrong + ['the list of changes is not in marked.pdf, where it does not compile'] * (tail != '')

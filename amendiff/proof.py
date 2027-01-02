"""The marked pages, read against those of the two versions.

Two rules hold for every change, however it is marked:

  new  what is not in the colour of deletions is what the new version prints, with the same signs in the same order
  old  what is in the colour of deletions is something that the old version prints

and a third one for the references, where the list of changes tells fields and not words:

  told  what the old version prints there and the marked one does not, and the other way round, is in the list

The pages are read as letters, digits and signs, without blanks, since the lines break elsewhere. For the same reason a hyphen
at the end of a line may be missing on the other side. What only stands at another place, such as a float or a footnote on
another page, is no difference.
"""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from difflib import SequenceMatcher
from functools import cached_property
from itertools import pairwise, takewhile
from pathlib import Path
from typing import NamedTuple

from . import pdf
from .check import in_colour, no, read_pages, running
from .marks import Colour
from .ruler import AT, POINT, TO_POINT
from .tex import BEFORE, CLEAN, MARKED, overfull

HYPHEN = '-\xad\u2010\u2011'  # the second one in fonts that have another for the end of a line
SEPARATORS = frozenset(',;&') | {'and'}
IN_LISTS = SEPARATORS | {'\u2013', '-', 'p', 'pp', 'page', 'pages'}  # of numbers of pages
CLOSE = 3000  # words of a part that is compared without difflib's shortcut
BRACKETS = '()[]{}|'
BARS = '|\u2223\u2225\u2016'  # one sign, for which a formula takes the glyph of its size; as the stroke of a relation, which some fonts have by itself
APART = .6  # so far from the text, in heights of its letters, a number stands in the margin; a blank is half as wide
PRINTED = re.compile(r'TC[a-z]+[\s{]*(\d+)')
BUILT = re.compile('[\u20d3\u2320-\u23ae\ufe00-\ufe0f\\s]')  # the parts of a large bracket, which is another one when the formula is higher
MOST = 12  # words of a difference that a message quotes
WINDOW = 3  # so many words in a row tell where in the old version a deleted one stands


class Word(NamedTuple):
    """Letters, digits, or a single sign."""
    text: str
    page: int
    x: float
    y: float
    glyph: int  # its first one on the page
    broken: str = ''  # the hyphen behind it, at the end of a line

    @property
    def spot(self) -> tuple[int, int]:
        return self.page, self.glyph


class Spot(NamedTuple):
    """A difference: what the marked pages print, and what they should."""
    rule: str
    marked: list[Word]
    other: list[Word]
    first: tuple[int, int]  # the last word on the marked pages that is right before it, as its page and its place there
    last: tuple[int, int]  # and the first one behind it
    place: int  # in the text of the version that it is held against, which stays when the marks change

    @property
    def at(self) -> tuple[int, int]:
        """Where it is on the marked pages. What is missing is behind the last word that is right."""
        return self.marked[0].spot if self.marked else self.first

    @property
    def kind(self) -> tuple[str, str, str]:
        """What it has in common with others that can have the same cause."""
        return self.rule, plain(self.marked), plain(self.other)

    def __str__(self) -> str:
        page = (self.marked[0].page if self.marked else max(self.first[0], 1))
        here, there = (' '.join(x.text for x in part[:MOST]) + ' ...' * (len(part) > MOST) for part in (self.marked, self.other))
        if self.rule == 'told':
            return f'p. {page}: ' + ' and '.join(f'"{x}" {how}' for x, how in ((there, 'went'), (here, 'came')) if x) + ', which is neither marked nor listed'
        return f'p. {page}: ' + (f'"{here}" is not what the old version prints' if self.rule == 'old' else f'"{here}" instead of "{there}"' if here and there else f'"{here}" is too much' if here else f'"{there}" is missing')


def kind(c: str) -> str:
    return 'a' if c.isalpha() else '1' if c.isdigit() else ''


def follows(last: pdf.Glyph | None, g: pdf.Glyph) -> bool:
    """Whether a glyph stands behind another one without a blank."""
    return last is not None and abs(g.y - last.y) < .05 * g.size and -.3 * g.size < g.x - last.x - last.width < .15 * g.size


def words(pages: Sequence[pdf.Page], skip: Callable[[pdf.Glyph], bool] = no, beyond: Callable[[int, pdf.Glyph], bool] = lambda page, g: False,
          ends: Collection[int] = ()) -> list[Word]:
    """What the pages print, without the numbers of lines, in the order in which it is set. What is printed twice at one place,
    as some links are, is there once. beyond: which glyphs off a page are read too. ends: the heights of heads and feet."""
    out: list[Word] = []
    for n, page in enumerate(pages, 1):
        there = set[tuple[str, float, float]]()
        last: pdf.Glyph | None = None
        aside: pdf.Glyph | None = None
        text_only = [g for g in page.glyphs if g.text.strip() and not g.text.isdecimal() and not (round(g.y) in ends and page.outside(g)) and page.holds(g)]
        left, right = min((g.x for g in text_only), default=0), max((g.x + g.width for g in text_only), default=0)
        for k, g in enumerate(page.glyphs):
            text = BUILT.sub('', unicodedata.normalize('NFKC', g.text))
            if not text or round(g.y) in ends and page.outside(g) or skip(g) or (at := (text, round(g.x, 1), round(g.y, 1))) in there:
                continue
            there.add(at)
            near = follows(last, g)
            if not near and not page.holds(g) and not beyond(n, g):  # what begins on the page and goes over its edge is still one word
                continue
            if not near and g.text.isdecimal() and page.holds(g) and (follows(aside, g) or g.x + g.width < left - APART * g.size or g.x > right + APART * g.size):
                aside = g  # the number of a line
                continue
            if last and not near and len(out) > 1 and out[-1].text in HYPHEN and (abs(g.y - last.y) > .5 * g.size or g.x < last.x):
                hyphen = out.pop()
                out[-1] = out[-1]._replace(broken=hyphen.text)
            joins = near and last is not None and last.font == g.font  # a letter of a formula and a word in it are two
            for c in text:
                if joins and out and kind(c) and kind(c) == kind(out[-1].text[-1]):
                    out[-1] = out[-1]._replace(text=out[-1].text + c)
                else:
                    out.append(Word(c, n, g.x, g.y, k))
                joins = True
            last = g
        if len(out) > 1 and out[-1].text in HYPHEN and out[-2].page == n:  # the word goes on at the next page
            hyphen = out.pop()
            out[-1] = out[-1]._replace(broken=hyphen.text)
    return [x._replace(text=MARKED) if x.text in (BEFORE, CLEAN) else x for x in out]  # a document can print the name of its file


def plain(a: Sequence[Word]) -> str:
    """The letters without any hyphen."""
    return ''.join(x.text for x in a if x.text not in HYPHEN)


def same(a: Sequence[Word], b: Sequence[Word]) -> bool:
    """Whether the letters are the same, but for a hyphen that stands at the end of a line on one side."""
    if plain(a) != plain(b):
        return False
    one, two = (Counter({n: 1 for n, _ in hyphens(x)}) for x in (a, b))
    loose = {n for x in (a, b) for n, at_end in hyphens(x) if at_end}
    return all(n in loose for n in (one - two) + (two - one))


def hyphens(a: Sequence[Word]) -> list[tuple[int, bool]]:
    """Behind how many letters each hyphen stands, and whether at the end of a line."""
    out, n = [], 0
    for x in a:
        if x.text in HYPHEN:
            out.append((n, False))
        else:
            n += len(x.text)
            if x.broken:
                out.append((n, True))
    return out


def differences(a: list[Word], b: list[Word]) -> list[tuple[int, int, int, int]]:
    """Where the first text has something else than the second. Over a whole document difflib does not look at what comes very
    often, as a comma or a letter in formulas, so what it leaves is compared once more."""
    def unequal(i: int, j: int, p: int, q: int, coarse: bool) -> Iterator[tuple[int, int, int, int]]:
        for how, m, n, r, s in SequenceMatcher(None, [x.text for x in a[i:j]], [x.text for x in b[p:q]], coarse).get_opcodes():
            if how != 'equal' and not same(a[i + m:i + n], b[p + r:p + s]):
                yield i + m, i + n, p + r, p + s

    return [y for x in unequal(0, len(a), 0, len(b), True) for y in (unequal(*x, False) if max(x[1] - x[0], x[3] - x[2]) < CLOSE else [x])]


def unbroken(found: list[Word]) -> list[Word]:
    """The words, each as one that a line or a hyphen parts."""
    out: list[Word] = []
    for x in found:
        if out and (out[-1].broken or out[-1].text[-1] in HYPHEN and len(out[-1].text) > 1) and out[-1].page <= x.page and x.text not in HYPHEN:
            out[-1] = out[-1]._replace(text=out[-1].text.rstrip(HYPHEN) + x.text, broken=x.broken)
        elif out and x.text in HYPHEN and kind(out[-1].text[-1]) == 'a':
            out[-1] = out[-1]._replace(text=out[-1].text + x.text)
        else:
            out.append(x)
    return out


def all_there(a: list[Word], b: list[Word]) -> bool:
    """Whether both have the same numbers and letters. Then nothing is missing and nothing too much: a float stands elsewhere, and
    the number of its step is held against that of another, or a word against half of one that a line parts."""
    one, two = (Counter(y for x in part if x.text not in HYPHEN for y in ([x.text] if x.text.isdecimal() else x.text)) for part in (a, b))
    return one == two


def against(rule: str, version: list[Word], marked: list[Word], entry: Callable[[tuple[int, int]], int] = lambda at: -1) -> list[Spot]:
    """The differences, but for what only moved: it went away at one place and came at another. entry: the number of the
    reference at a place, or -1. In one reference nothing moves, but a name can be printed the other way round."""
    at = {x.spot: k for k, x in enumerate(marked)}

    def spot(k: int) -> tuple[int, int]:
        return marked[k].spot if 0 <= k < len(marked) else (0, 0) if k < 0 else (len(marked) and marked[-1].page + 1, 0)

    spots = [Spot(rule, marked[i:j], version[p:q], spot(i - 1), spot(j), p) for i, j, p, q in differences(marked, version)]
    turned = [s for s in spots if (n := entry(s.at)) >= 0 and sum(n == entry(x.at) for x in spots) > 1]
    hyphen = [s for s in spots if s.marked and s.other and plain(s.marked) == plain(s.other)]  # within a line, or it were the same
    shift = [s for s in spots if len(s.marked) == len(s.other) == 1 and s.marked[0].text.isdecimal() and s.other[0].text.isdecimal()
             and at[s.marked[0].spot] + 1 < len(marked) and marked[at[s.marked[0].spot] + 1].text == ')']  # of an equation: each stands in both, one further
    spots = [s for s in spots if s not in turned and s not in hyphen and s not in shift]
    once = False
    while True:
        left, right = [x for s in spots for x in s.marked], [x for s in spots for x in s.other]
        still = differences(left, right)
        first, second = {id(x) for i, j, _, _ in still for x in left[i:j]}, {id(x) for _, _, p, q in still for x in right[p:q]}
        now = [s._replace(marked=[x for x in s.marked if id(x) in first], other=[x for x in s.other if id(x) in second]) for s in spots]
        now = [s for s in now if s.marked or s.other]
        if now == spots:
            if once:
                break
            if all_there([x for s in (*now, *shift) for x in s.marked], [x for s in (*now, *shift) for x in s.other]):
                spots, shift = [], []
                break
            once, now = True, [s._replace(marked=unbroken(s.marked), other=unbroken(s.other)) for s in now]  # a line parts other words there
        spots = now
    spots = [s for s in (*spots, *turned) if entry(s.at) >= 0 or plain(s.marked).strip(BRACKETS) != plain(s.other).strip(BRACKETS)]
    return [s._replace(first=spot(at[s.marked[0].spot] - 1), last=spot(at[s.marked[-1].spot] + 1)) if s.marked else s
            for s in sorted([*spots, *hyphen, *shift], key=lambda s: s.place)]


def only_numbers(s: Spot, marked: dict[tuple[int, int], Word], backref: bool = False) -> bool:
    """Whether the two differ in numbers that can be those of pages, as in a table of contents, or of lines in the margin: the
    marked file has more of both. A number in brackets is none of these. backref: lists of such numbers can be longer too."""
    then = marked.get(s.last)
    here, there = ([x for x in part if not x.text.isdecimal() and not (backref and x.text in IN_LISTS)] for part in (s.marked, s.other))
    return same(here, there) and not (not here and then and then.text in ')]')


def together(found: list[Word]) -> list[list[Word]]:
    """What is in the colour of deletions, as it stands together."""
    out: list[list[Word]] = []
    for x in found:
        if out and out[-1][-1].page == x.page and x.glyph - out[-1][-1].glyph <= len(out[-1][-1].text) + 2:
            out[-1].append(x)
        else:
            out.append([x])
    return out


def head_again(s: Spot, clean: str) -> bool:
    """Whether it is the head of a long table, which the new version prints too, on one more page."""
    return not s.other and s.marked[0].page > s.first[0] and plain(s.marked) in clean


def is_label(s: Spot, marked: dict[tuple[int, int], Word], starts: Collection[tuple[int, int]]) -> bool:
    """Whether it is the label of an entry, which can change with those before it. A style prints it in square brackets, or at
    the beginning of a line in round ones, with a dot, or raised."""
    then = marked.get(s.last)
    numbers = all(x.text.isdecimal() or x.text == '.' for x in [*s.marked, *s.other])
    if numbers and any(x.text.isdecimal() for x in s.marked):
        order, end = list(marked.values()), s.marked[-1]
        line = takewhile(lambda x: x.page == end.page and abs(x.y - end.y) < 1 and x.x <= end.x, reversed(order[:order.index(end) + 1]))
        if all(x.text.isdecimal() or x.text in '.([' for x in line):
            return True
    return then is not None and then.text == ']' and (numbers or any((then.page, k) in starts for k in range(s.first[1] - 1, then.glyph + 4)))


def unlisted(part: list[Word], known: set[str]) -> bool:
    """Whether the list tells less than half of these words. Some can be told of another reference, as a common name."""
    found = [x.text.lower() in known for x in part if kind(x.text) and x.text not in SEPARATORS] or [False] * len(part)
    return 2 * sum(found) < len(found)


def between_names(s: Spot) -> bool:
    """Whether it is what parts the names in an entry, which stays when a name goes."""
    return all(x.text in SEPARATORS for x in [*s.marked, *s.other])


def quoted(run: list[Word]) -> list[Word]:
    """A deleted text without the words that amendiff puts in place of a picture."""
    for k, (x, y) in enumerate(pairwise(run)):
        if (x.text, y.text) == ('picture', 'deleted'):
            end = next((n for n, z in enumerate(run[k:], k) if z.text == ']'), len(run))
            return run[:max(k - 1, 0)] + quoted(run[end + 1:])
    return run


def against_old(before: list[Word], gone: list[list[Word]]) -> list[Spot]:
    """A deleted word is in order when it stands in the old version with the words around it. Beside a formula these can be
    others, so a word that has no such place is in order when the old version has it at all. A citation prints "et al." when its
    entry was cited before, which can be so on the marked pages and not on the old ones."""
    text, known = plain(before), {'et', 'al'} | {x.text for x in before} | {x.text + y.text for x, y in pairwise(before) if x.broken}
    out = []
    for run in map(quoted, gone):
        right: set[int] = set()
        for k in range(len(run) - WINDOW + 1):
            if plain(run[k:k + WINDOW]) in text:
                right.update(range(k, k + WINDOW))
        joined = {n for n, (x, y) in enumerate(pairwise(run)) if x.broken and x.text + y.text in known}
        if wrong := [x for k, x in enumerate(run) if k not in right and x.text not in known and x.text not in BARS and not unicodedata.combining(x.text[0]) and k not in joined and k - 1 not in joined]:
            out.append(Spot('old', wrong, [], run[0].spot, run[0].spot, -1))
    return out


def always(page: int, g: pdf.Glyph) -> bool:
    return True


class Proof:
    """The pages of the two versions, for reading the marked ones against them. pdf.Unreadable when the PDF of the new one cannot be
    read. The old version can still have a run to come, without which its citations print no numbers: settled() waits for it."""

    def __init__(self, d: Path, colours: tuple[Colour, Colour], deletions: bool) -> None:
        self.added, self.deleted = colours
        self.wide = {x for _, _, x in overfull(d / f'{CLEAN}.log')}
        self.new = read_pages(d / f'{CLEAN}.pdf')
        self.old = d / f'{BEFORE}.pdf' if deletions else None
        self.settled: Callable[[], object] = lambda: None
        # The references name the pages on which they are cited, with biblatex or with the package backref.
        self.backref = '\\abx@aux@backref' in (d / f'{CLEAN}.aux').read_text(errors='replace', encoding='utf-8') or (brf := d / f'{CLEAN}.brf').exists() and brf.stat().st_size > 0
        self.seen: dict[tuple[bool, frozenset[int]], list[Word]] = {}
        self.pages: list[pdf.Page] = []  # the marked ones that were read last

    @cached_property
    def before(self) -> list[pdf.Page]:
        self.settled()
        try:
            return read_pages(self.old) if self.old and self.old.exists() else []
        except pdf.Unreadable:  # finish() tells it
            return []

    def version(self, old: bool, ends: Collection[int] = ()) -> list[Word]:
        """All that the old version or the new one prints, but for the lines at these heights."""
        key = old, frozenset(ends)
        if key not in self.seen:
            self.seen[key] = words(self.before if old else self.new, beyond=always, ends=ends)
        return self.seen[key]

    def read(self, file: Path, entries: dict[int, tuple[set[str], set[str]]], log: str) -> tuple[list[Spot], list[tuple[tuple[int, int], int]]]:
        """The differences, and where each numbered mark begins, as page and glyph. entries: what the list tells of the
        references, by the numbers of their marks."""
        try:
            self.pages = read_pages(file)
        except pdf.Unreadable:  # finish() tells it
            self.pages = []
            return [], []
        starts = sorted((self.start(int(page), int(x) / POINT, int(y) / POINT), int(n)) for n, page, x, y in AT.findall(log) if int(page) <= len(self.pages))
        wider = max({x for _, _, x in overfull(file.with_suffix('.log'))} - self.wide, default=0)

        def by_itself(n: int, g: pdf.Glyph) -> bool:
            """Whether a line of the new version runs off the page there, which a mark moved to another place, but did not widen."""
            left, bottom, right, top = self.pages[n - 1].box
            return bottom - 1 <= g.y <= top + 1 and wider < TO_POINT * max(max(left - x.x, x.x + x.width - right) for x in self.pages[n - 1].glyphs if abs(x.y - g.y) < 1)

        ends = running(self.new, self.pages)
        new, kept = self.version(False, ends), words(self.pages, lambda g: in_colour(g, self.deleted), by_itself, ends)
        by_place, begins = {x.spot: x for x in kept}, {at for at, _ in starts}

        def entry(at: tuple[int, int]) -> int:
            return n if (n := mark_at(starts, at)) in entries else -1

        out, clean = [], plain(new)
        for s in against('new', new, kept, entry):
            if not s.marked and not any(self.new[x.page - 1].holds(self.new[x.page - 1].glyphs[x.glyph]) for x in s.other):
                continue
            told = entries.get(mark_at(starts, s.at))
            if not head_again(s, clean) and not (only_numbers(s, by_place, self.backref) if told is None or self.backref else is_label(s, by_place, begins)):
                out.append(s)
        if self.before:
            out += against_old(self.version(True), together(words(self.pages, lambda g: not in_colour(g, self.deleted))))
            if entries:
                ends = running(self.before, self.pages)
                stays = words(self.pages, lambda g: in_colour(g, self.added), ends=ends)
                by_place = {x.spot: x for x in stays}
                went = set[str]().union(*(gone for gone, _ in entries.values()))
                for s in against('told', self.version(True, ends), stays):
                    # What is missing between two references can be of either, and of any other that went or changed when
                    # their order did.
                    here = {n for at in (s.at, s.at if s.marked else s.last) if (n := mark_at(starts, at)) in entries}
                    known = set[str]().union(*(x for n in here for x in entries[n])) if s.marked else went
                    if here and not between_names(s) and not is_label(s, by_place, begins) and any(unlisted(part, known) for part in (s.marked, s.other)):
                        out.append(s)
        return out, starts

    def named(self) -> list[int]:
        """The numbers of the marks that a command did not carry out, but printed by their names."""
        return sorted({int(n) for page in self.pages for n in PRINTED.findall(''.join(g.text for g in page.glyphs))})

    def is_new(self, spot: tuple[int, int]) -> bool:
        """Whether the glyph there is in the colour of what is new."""
        page, k = spot
        return 0 < page <= len(self.pages) and k < len(self.pages[page - 1].glyphs) and in_colour(self.pages[page - 1].glyphs[k], self.added)

    def start(self, page: int, x: float, y: float) -> tuple[int, int]:
        """The glyph at which a mark begins. One at the end of a line begins with the next line."""
        top = self.pages[page - 1].box[3]
        line = [(g.x * TO_POINT, k) for k, g in enumerate(self.pages[page - 1].glyphs) if abs((top - g.y) * TO_POINT - y) < 2.5]
        if right := [(at, k) for at, k in line if at > x - 1]:
            return page, min(right)[1]
        below = [k for k, g in enumerate(self.pages[page - 1].glyphs) if (top - g.y) * TO_POINT >= y - 3]
        return page, max(k for _, k in line) + 1 if line else min(below, default=0)


def mark_at(starts: list[tuple[tuple[int, int], int]], spot: tuple[int, int]) -> int:
    """The last mark that begins at or before a glyph, or -1, as for text behind a list of references."""
    k = bisect_right(starts, spot, key=lambda x: x[0]) - 1
    return starts[k][1] if k >= 0 else -1

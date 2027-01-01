"""The numbers of the lines in the margins of the marked PDF, by which the list names a line: "p. 4, l. 15".

The numbers come last. TeX has set the pages, SyncTeX has told every box on them, and the next run, which adds the list, prints
the numbers beside them. So no line and no page of the document breaks elsewhere, as it can with lineno.

A line is a horizontal box in a vertical one: of a paragraph, of a heading, a row of an align, a displayed formula. When such a
box holds lines itself, they count if they are nearly as wide as the text, as in a caption, or higher than BLOCK, as in a long
table; else it is one line, as a matrix is, or a system with a brace. All numbers of a page stand on one vertical line in the left margin, however far a line
is indented, and what stands side by side has one number. A page with two columns has a second one at the right, which counts on.
"""
from __future__ import annotations

import gzip
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

from . import pdf

POINT = 65536  # sp
BLOCK = 72.0
NARROW = 20.0
GAP = 12.0  # between the numbers and the text
APART = 6.0  # two lines that are closer than the height of a number have one
TO_POINT = 72.27 / 72  # from a unit of the PDF
BOX = re.compile(r'([\[(])\d+,\d+(?:,\d+)?:(-?\d+),(-?\d+):(-?\d+),(-?\d+),(-?\d+)')
AT = re.compile(r'(?m)^TCAT (-?\d+) (\d+) (-?\d+) (-?\d+)$')


class Box(NamedTuple):
    """A box on a page, in points from its left upper corner."""
    kind: str
    x: float
    y: float  # of the baseline
    width: float
    above: float
    below: float
    inside: list[Box]

    @property
    def high(self) -> float:
        return self.above + self.below


class Line(NamedTuple):
    y: float
    bottom: float
    right: float


class Ruler(NamedTuple):
    """The numbered lines of a page: those at the left margin, and then those at the right one."""
    left: float  # the edges of the text
    right: float
    second: float  # the left edge of the second column
    lines: list[Line]
    others: list[Line]

    def number(self, x: float, y: float) -> int:
        """The number of the first line that goes down to a place, or 0. A line at the left can go over both columns."""
        beyond, count = x > self.second - APART, len(self.lines)
        found = [(a.bottom, n) for n, a in enumerate(self.lines + self.others, 1) if a.bottom >= y - .1 and (n > count or a.right > x if beyond else n <= count)]
        return min(found, default=(0, 0))[1]


def boxes(file: Path) -> dict[int, Box]:
    """The box that is each page."""
    out: dict[int, Box] = {}
    page, open_ones = 0, [Box('[', 0, 0, 0, 0, 0, [])]
    with gzip.open(file, 'rt', errors='replace', encoding='utf-8') as lines:
        for line in lines:
            if line[0] == '{':
                page, open_ones = int(line[1:]), [Box('[', 0, 0, 0, 0, 0, [])]
            elif line[0] == '}' and open_ones[0].inside:
                out[page] = open_ones[0].inside[0]
            elif line[0] in '])' and len(open_ones) > 1:
                open_ones.pop()
            elif m := BOX.match(line):
                x, y, width, above, below = (int(n) / POINT for n in m.groups()[1:])
                open_ones[-1].inside.append(box := Box(m[1], x, y, width, above, below, []))
                open_ones.append(box)
    return out


def bodies(pages: dict[int, Box]) -> dict[int, Box]:
    """The box of the text of each page, without the head and the foot. It is the last one that is nearly as high as the one
    around it, or one before it that is as large as on most pages: on a page with a long table the last one is the table."""
    chains = {}
    for n, page in pages.items():
        chain = [page]
        while len(high := [x for x in chain[-1].inside if x.high >= .8 * chain[-1].high]) == 1:
            chain.append(high[0])
        chains[n] = chain
    sizes = Counter((round(x[-1].width), round(x[-1].high)) for x in chains.values())
    usual = max(sizes, key=lambda x: sizes[x], default=(0, 0))
    return {n: next((x for x in chain if (round(x.width), round(x.high)) == usual), chain[-1]) for n, chain in chains.items()}


def blocks(box: Box, wide: float, around: Box | None = None) -> list[Box]:
    """The outermost vertical boxes inside of a box that have lines of their own. wide: how wide a text is. TeX does not know
    where a thing prints that is turned, scaled or laid over another. It is higher or wider than the box around it, and is not
    entered, unless this is as wide as a text, which a long line can run out of. A box without a size, as those in a drawing,
    says nothing on this. A narrow one is a part of a large bracket."""
    around = box if box.width and box.high else around
    out: list[Box] = []
    for x in box.inside:
        if around and (x.high > around.high + 1 or x.width > around.width + 1 and (x.high < around.high - 1 or around.width < .8 * wide)):
            continue
        entered = x.kind == '[' and x.width > NARROW and (x.high >= BLOCK or x.width >= .8 * wide) and lines(x, wide)
        out += [x] if entered else blocks(x, wide, around)
    return out


def lines(box: Box, wide: float) -> list[Box]:
    out: list[Box] = []
    for x in box.inside:
        held = [x] if x.kind == '[' else blocks(x, wide)
        out += [z for y in held for z in lines(y, wide)] if held else [x]
    return out


def apart(found: Iterable[Line]) -> list[Line]:
    out: list[Line] = []
    for a in sorted(found):
        if out and a.y - out[-1].y < APART:
            out[-1] = Line(out[-1].y, max(a.bottom, out[-1].bottom), max(a.right, out[-1].right))
        else:
            out.append(a)
    return out


def rulers(file: Path, pages: Sequence[pdf.Page]) -> dict[int, Ruler]:
    """The ruler of each page that has room for one; none at all when the document numbers its lines itself."""
    out: dict[int, Ruler] = {}
    count, steps = 0, Counter[int]()  # of the lines, and by how much a number in the margin is more than the one above it
    for n, text in (bodies(boxes(file)) if file.exists() else {}).items():
        letters = [(g.x * TO_POINT, (pages[n - 1].box[3] - g.y) * TO_POINT, g.text) for g in pages[n - 1].glyphs if g.text.strip()] if n <= len(pages) else []
        columns = [y for x in ([text] if text.kind == '(' else text.inside) if x.kind == '(' for y in blocks(x, text.width) if y.high > .3 * text.high]
        second = max((x.x for x in columns), default=0.) if len({round(x.x) for x in columns}) > 1 else 0.
        second = second if second > text.x + .4 * text.width else text.x + 2 * text.width
        sides: tuple[list[Line], list[Line]] = [], []
        rows = lines(Box('[', 0, 0, 0, 0, 0, [text]), min((x.width for x in columns), default=text.width) if second < text.x + text.width else text.width)
        for a in rows:
            near = [b.y for b in rows if b.x < a.x + a.width and a.x < b.x + b.width and 0 < abs(b.y - a.y) < a.above + a.below + APART]
            # The line prints something, and not only an index of the line above it.
            if any(a.y - a.above - 1 <= y <= a.y + a.below + 1 and a.x - 3 <= x <= a.x + a.width + 3 and all(abs(y - a.y) <= abs(y - b) for b in near) for x, y, _ in letters):
                sides[a.x >= second - 1].append(Line(a.y, a.y + a.below, a.x + a.width))
        if not any(sides):
            continue
        page = Ruler(text.x, text.x + text.width, second, apart(sides[0]), apart(sides[1]))
        count += len(page.lines) + len(page.others)
        for margin in ([z for z in letters if z[0] < page.left - 3], [z for z in letters if z[0] > page.right + 3]):
            words: dict[int, str] = {}
            for _, y, s in sorted(margin):
                words[round(y)] = words.get(round(y), '') + s
            steps.update(b - a for a, b in pairwise(int(words[y]) for y in sorted(words) if words[y].isdecimal()) if b > a)
        # The numbers are drawn GAP beside the text, and are not wider than this.
        if not any(rows and (x < 0 or x + GAP > (pages[n - 1].box[2] - pages[n - 1].box[0]) * TO_POINT or any(x < z[0] < x + GAP and any(abs(z[1] - a.y) < APART for a in rows) for z in letters))
                   for x, rows in ((page.left - 2 * GAP, page.lines), (page.right + GAP, page.others))):
            out[n] = page
    return {} if any(step * times > .3 * count and times > 2 for step, times in steps.items()) else out


def places(log: str, found: dict[int, Ruler]) -> dict[int, dict[int, int]]:
    """The line of each numbered mark on each page that prints it, and 0 where the lines have no numbers. The last place on a
    page counts: the head comes first."""
    out: dict[int, dict[int, int]] = {}
    for m in AT.finditer(log):
        mark, page, x, y = (int(s) for s in m.groups())
        out.setdefault(mark, {})[page] = found[page].number(x / POINT, y / POINT) if page in found else 0
    return out


def stayed(log: str, later: str, last: int) -> bool:
    """Whether each mark on the pages up to the last one stands at the same height in another run."""
    one, two = ([(m[1], m[2], int(m[4]) / POINT) for m in AT.finditer(x) if int(m[2]) <= last] for x in (log, later))
    return len(one) == len(two) and all(a[:2] == b[:2] and abs(a[2] - b[2]) < 1 for a, b in zip(one, two))


NUMBERS = r'''\makeatletter
\def\TCruler#1#2#3#4#5{\@namedef{TC@ruler@#1}{\TC@numbers{#2}{#3}{#4}{#5}}}
\def\TC@numbers#1#2#3#4{\begingroup\count@\z@\normalfont\fontsize{6.5\p@}{7\p@}\selectfont\color[gray]{.55}%
\@for\TC@y:=#3\do{\advance\count@\@ne\put(#1,-\TC@y){\llap{\the\count@}}}\@for\TC@y:=#4\do{\advance\count@\@ne\put(#2,-\TC@y){\rlap{\the\count@}}}\endgroup}
\ifdefined\AddToHook\AddToHook{shipout/foreground}{\TC@onpage{\csname TC@ruler@\the\TC@sheet\endcsname}}\fi
\makeatother
'''


def drawn(found: dict[int, Ruler]) -> str:
    """The numbers as LaTeX, for the preamble of the marked file."""
    if not found:
        return ''
    return NUMBERS + ''.join(f'\\TCruler{{{n}}}{{{r.left - GAP:.1f}}}{{{r.right + GAP:.1f}}}{{{",".join(f"{a.y:.1f}" for a in r.lines)}}}{{{",".join(f"{a.y:.1f}" for a in r.others)}}}\n' for n, r in found.items())

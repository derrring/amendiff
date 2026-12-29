"""Read a table as rows and cells, and pair those of two tables."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import NamedTuple

from .reader import (
    CELL_ENV,
    LINK,
    NAME,
    conditional_end,
    group_end,
    past,
    weigh,
    with_formulas,
    without_comments,
)

# What stands before the first cell of a row, or before what a cell prints, since TeX takes it only there: the arguments
# of each, B for one in braces and O for an option. What follows them belongs to the cell.
RULES = {'hline': '', 'endhead': '', 'endfirsthead': '', 'endfoot': '', 'endlastfoot': '', 'morecmidrules': '', 'hdashline': 'O', 'toprule': 'O',
         'midrule': 'O', 'bottomrule': 'O', 'addlinespace': 'O', 'cmidrule': 'OPB', 'cline': 'B', 'cdashline': 'BO', 'hhline': 'B', 'noalign': 'B',
         'specialrule': 'BBB', 'Xhline': 'B', 'Xcline': 'BB', 'arrayrulecolor': 'OB', 'rowcolor': 'OBOO', 'cellcolor': 'OBOO', 'SetRow': 'OB', 'SetHline': 'OBB', 'SetCell': 'OB'}
FORM = {'O': r'(?:\s*\[[^\]]*\])?', 'P': r'(?:\s*\([^)]*\))?', 'B': r'\s*\{(?:[^{}]|\{[^{}]*\})*\}'}
COLOURS = ('rowcolor', 'cellcolor', 'SetRow', 'SetCell')  # these belong to the row or the cell that follows
RULE, LINE = (re.compile('|'.join(rf'\\{name}(?![A-Za-z])\*?{"".join(map(FORM.__getitem__, form))}' for name, form in RULES.items() if name not in without)) for without in ((), COLOURS))
BLANK = r'(?:\s|%[^\n]*(?:\n|$))*'
SPAN = re.compile(r'\\multicolumn\s*\{\s*(\d+)\s*\}\s*\{(?:[^{}]|\{[^{}]*\})*\}\s*\{|\\multirow\s*(?:\[[^\]]*\]\s*)?\{[^{}]*\}\s*(?:\[[^\]]*\]\s*)?\{[^{}]*\}\s*(?:\[[^\]]*\]\s*)?\{')
# A row that is put in moves what is set by the number of a row, or what one cell takes of several rows.
BY_NUMBER = re.compile(r'\\multirow|\\SetCell\s*\[[^\]]*\br\s*=|\\rowcolors|(?:row|cell|hline)\s*\{\s*[^}]*\d')
BREAKS = re.compile(r'\\begin\s*\{(?:longtable|longtblr|xltabular|supertabular|mpsupertabular|xtabular)\*?\}')  # these go over pages, and into no box
MOST = 1 / 3  # with a larger share of its rows replaced by others the old table stands by itself
HIGH = 40  # rows on a page: a table that its marks make higher than this does not hold the old values
TALL = 30  # with more rows than this, two tables do not fit on a page one below the other


class Cell(NamedTuple):
    a: int
    b: int      # the whole cell, without the blanks around it
    start: int
    end: int    # what it prints, inside \\multicolumn and \\multirow
    key: str
    span: int   # how many columns it takes


class Row(NamedTuple):
    start: int
    end: int    # with the \\\\ that ends it
    cells: list[Cell]
    closed: bool  # whether there is one
    top: int    # behind the lines that are drawn above it

    @property
    def keys(self) -> list[str]:
        return [c.key for c in self.cells]


def body(s: str, start: int) -> int:
    """The position behind \\begin{name} and its arguments. An environment that is not known has those that follow at once."""
    i = group_end(s, s.index('{', start))
    name = s[s.index('{', start) + 1:i - 1]
    left = CELL_ENV.get(name.rstrip('*'), 9) + name.endswith('*')
    if name.rstrip('*') in CELL_ENV and s[past(BLANK, s, i)] in '[{':
        i = past(BLANK, s, i)
    while left and s[i:i + 1] in ('[', '{') and (j := group_end(s, i, ']' if s[i] == '[' else '}')) > 0:
        left -= s[i] == '{'
        i = j
    return i


def before(s: str, i: int, end: int, what: re.Pattern[str]) -> int:
    """The position behind the blanks, the text that is switched off, and the commands of a kind that follow i."""
    while True:
        i = past(BLANK, s, i)
        if m := what.match(s, i, end):
            i = m.end()
        elif s.startswith('\\iffalse', i) and (j := conditional_end(s, i + 8, end, True)) > 0:
            i = j
        else:
            return i


def cell(s: str, a: int, at: int) -> Cell:
    """The cell from a to at, where at is the end of the last thing in it that is neither a blank nor a comment."""
    a = min(before(s, a, at, RULE), at)
    start, end, span = a, at, 1
    while (m := SPAN.match(s, start, end)) and group_end(s, m.end() - 1) == end:
        span = max(span, int(m[1] or 1))
        start, end = m.end(), end - 1
    return Cell(a, at, start, end, with_formulas(s[start:end]), span)


def grid(s: str, start: int, end: int) -> list[Row]:
    """The rows between start and end. What follows the last \\\\ is no row when it prints nothing."""
    rows: list[Row] = []
    cells: list[Cell] = []
    i = first = last = ink = start
    depth = 0
    while i < end:
        c = s[i]
        if c == '%':
            i = past(r'[^\n]*', s, i)
        elif c.isspace():
            i += 1
        elif c == '{':
            ink = i = max(group_end(s, i), i + 1)
        elif m := LINK.match(s, i, end):
            ink = i = m.end()
        elif c == '\\' and (m := NAME.match(s, i)):
            depth += {'begin': 1, 'end': -1}.get(m[1], 0)
            i = m.end()
            if (m[1] or '').startswith('if') and m[1] not in ('iff', 'ifthenelse') and (j := conditional_end(s, i, end, m[1] == 'iffalse')) > 0:
                i = j  # what is in it is read as one piece
                if m[1] == 'iffalse':
                    continue
            if depth == 0 and (m[2] == '\\' or m[1] == 'tabularnewline'):
                cells.append(cell(s, last, ink))
                i = last = past(r'\*?(?:\s*\[[^\]]*\])?', s, i)
                rows.append(Row(first, i, cells, True, min(before(s, first, i, LINE), cells[0].a)))
                cells, first = [], i
            ink = i
        else:
            i += 1
            if c == '&' and depth == 0:
                cells.append(cell(s, last, ink))
                last = i
            ink = i
    cells.append(cell(s, last, ink))
    if len(cells) > 1 or weigh(without_comments(cells[0].key)):
        rows.append(Row(first, end, cells, False, min(before(s, first, end, LINE), cells[0].a)))
    return rows


def width(rows: list[Row]) -> int:
    return max((sum(c.span for c in r.cells) for r in rows), default=0)


def share(p: Row, q: Row) -> float:
    """How alike two rows are: the part of their cells that is the same, and whether the first one is, which names the row, or
    is empty in both, as in a row of standard errors."""
    a, b = p.keys, q.keys
    same = 2 * sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()) / (len(a) + len(b))
    return (same + (a[0] == b[0])) / 2


def chain(like: list[list[float]]) -> list[tuple[int | None, int | None]]:
    """The pairs in order with the largest sum of what they are alike, and what is left alone on each side."""
    n, m = len(like), len(like[0]) if like else 0
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best[i][j] = max(best[i + 1][j], best[i][j + 1], best[i + 1][j + 1] + like[i][j] if like[i][j] else 0)
    out: list[tuple[int | None, int | None]] = []
    i = j = 0
    while i < n and j < m:
        if like[i][j] and best[i][j] == best[i + 1][j + 1] + like[i][j]:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            out.append((i, None))
            i += 1
        else:
            out.append((None, j))
            j += 1
    return [*out, *((k, None) for k in range(i, n)), *((None, k) for k in range(j, m))]


def pair(P: list[Row], Q: list[Row]) -> list[tuple[int | None, int | None]]:
    """Which old row became which new one."""
    return chain([[x if (x := share(p, q)) >= .3 else 0.0 for q in Q] for p in P])


def columns(P: list[Row], Q: list[Row], rows: list[tuple[int, int]]) -> list[int] | None:
    """The new column of each old one, or None when one is gone or cannot be found."""
    n, m = width(P), width(Q)
    if n == m:
        return [*range(n)]
    full = [(P[i].keys, Q[j].keys) for i, j in rows if len(P[i].cells) == n and len(Q[j].cells) == m]
    if n > m or not full:
        return None
    like = [[x if (x := sum(p[a] == q[b] for p, q in full) / len(full)) >= .5 else 0.0 for b in range(m)] for a in range(n)]
    found = [b for a, b in chain(like) if a is not None]
    return None if None in found else [b for b in found if b is not None]


class Change(NamedTuple):
    stayed: list[tuple[Row, Row]]
    cells: list[tuple[Cell | None, Cell | None]]  # the old and the new one of each cell that changed in a row that stayed
    gone: list[tuple[Row, int, bool]]             # each deleted row, its place in the new source, and whether a \\\\ stands before it
    come: list[Row]                               # the added rows
    to: list[int] | None                          # the new column of each old one
    fits: bool                                    # whether the new table has a place for what the old one had


def compare(old: str, P: list[Row], Q: list[Row], source: str) -> Change:
    """What changed between two tables. Old is the text of the old rows, and source the new table with what stands before it."""
    found = pair(P, Q)
    both = [(i, j) for i, j in found if i is not None and j is not None]
    to = columns(P, Q, both)
    cells: list[tuple[Cell | None, Cell | None]] = []
    above, fits = 0, to is not None
    for i, j in both:
        pairs = across(P[i].cells, Q[j].cells, to)
        above += any(c is not None and d is not None and c.key != d.key for c, d in pairs)  # an old value makes a row half as high again
        fits = fits and all(d is not None for _, d in pairs)
        cells += [(c, d) for c, d in pairs if c is None or d is None or c.key != d.key]
    gone, under, last = [], False, -1
    for i in (i for i, j in found if i is not None and j is None):
        # Under a line in the old table, it goes under the line in the new one, and so do the deleted rows that follow it.
        under, last = before(old, P[i].start, P[i].end, LINE) > past(BLANK, old, P[i].start) or under and last == i - 1, i
        y = max((y for x, y in both if x < i), default=-1)
        gone.append((P[i], Q[y + 1].top, True) if y < 0 or under and y + 1 < len(Q) else (P[i], Q[y].end, Q[y].closed))
    come = [Q[j] for i, j in found if i is None and j is not None]
    if to and len(to) < width(Q):  # the cells of a deleted row find their new places only one by one
        fits = fits and all(len(row.cells) == len(to) for row, _, _ in gone)
    more = len(gone) + above / 2
    fits = fits and min(len(gone), len(come)) <= MOST * len(P) and not (gone and BY_NUMBER.search(source))
    fits = fits and (len(Q) + more <= HIGH or more <= len(Q) / 10 or BREAKS.search(source) is not None)
    return Change([(P[i], Q[j]) for i, j in both], cells, gone, come, to, fits)


def across(p: list[Cell], q: list[Cell], to: list[int] | None) -> list[tuple[Cell | None, Cell | None]]:
    """The cells of two versions of a row, side by side."""
    if [c.span for c in p] == [c.span for c in q]:
        return [*zip(p, q)]
    if to and len(p) == len(to) and all(c.span == 1 for c in [*p, *q]) and len(q) > max(to):
        return [(p[to.index(n)] if n in to else None, c) for n, c in enumerate(q)]
    return [(p[m] if m is not None else None, q[n] if n is not None else None) for m, n in chain([[float(c.key == d.key) for d in q] for c in p])]

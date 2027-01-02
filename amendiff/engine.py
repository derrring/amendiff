"""Compare two versions of a LaTeX document and mark the changes in the new one.

The new source is never altered. An edit is a set of insertions at positions of it, and every edit can be lowered to a
simpler mark or left out by itself, so with all edits out the document is the new source plus the definitions of the marks.

read() turns a source into atoms, align() pairs the atoms of the two versions, edits() turns the pairing into
insertions, and render() writes the marked source.
"""
from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import cached_property
from itertools import count, dropwhile, pairwise
from types import MappingProxyType
from typing import NamedTuple

from . import formula, table
from .files import MACRO
from .marks import MARKS, for_formulas
from .pictures import BARS, PICTURES, Shot
from .reader import (
    CJK_LINE,
    ENTRY,
    HEADING,
    HOLDS,
    INLINE,
    LIST_ENV,
    NAME,
    OPENS,
    OVERLAID,
    STEP,
    Atom,
    Reader,
    begin_document,
    group_end,
    has_percent,
    past,
    plain,
    read,
    title_commands,
    trimmed,
    weigh,
    without_comments,
)

Block = list[int]
# Text that is switched off is a comment, and no change of the document. A document can have a `comment` of its own, which prints.
OWN_COMMENT = re.compile(r'\\\w*(?:new|declare|provide|includecomment)\w*\*?\s*(?:\[[^\]]*\]\s*)?\{comment\}', re.IGNORECASE)
UNSEEN = re.compile(r'\\begin\{comment\}|\\iffalse(?![A-Za-z])'), re.compile(r'\\iffalse(?![A-Za-z])')
BIBLIOGRAPHY = re.compile(r'\\begin\s*\{thebibliography\}[\s\S]*?(?=\\end\s*\{thebibliography\})')


def blocks(atoms: list[Atom]) -> list[Block]:
    """Paragraphs, displays and the structure between them, as lists of indices."""
    out: list[Block] = []
    fresh = True
    for i, a in enumerate(atoms):
        alone = a.kind in ('display', 'block', 'picture', 'table', 'lines') or a.kind == 'struct' and a.key.startswith(('\\begin', '\\end', '\\item')) and not a.key.endswith('[') and not a.key.startswith('\\item\\')
        if alone or fresh or a.par or a.kind == 'struct' and (HEADING.match(a.key) or a.key.startswith(('\\caption', '\\begin', '\\item', '\\bibitem'))):
            out.append([])
        out[-1].append(i)
        fresh = alone
    return out


def align(old: list[Atom], new: list[Atom]) -> list[tuple[int | None, int | None]]:
    """Pairs (i, j) in reading order: both for an unchanged atom and for two versions of a formula, one alone for a
    deleted or an added atom."""
    A, B = blocks(old), blocks(new)
    ka, kb = [tuple(old[i].key for i in b) for b in A], [tuple(new[i].key for i in b) for b in B]
    ca, cb = Counter(ka), Counter(kb)
    where = {k: j for j, k in enumerate(kb)}
    anchors = [(i, where[k]) for i, k in enumerate(ka) if ca[k] == 1 == cb.get(k, 0) and sum(old[x].weight for x in A[i]) >= 12]
    names = by_label(old), by_label(new)
    out: list[tuple[int | None, int | None]] = []
    i = j = 0
    for x, y in [*increasing(anchors), (len(A), len(B))]:
        for p, q in match_blocks([A[k] for k in range(i, x)], [B[k] for k in range(j, y)], old, new, names):
            single = len(p) == 1 == len(q) and old[p[0]].kind == new[q[0]].kind in ('display', 'picture', 'table', 'lines')
            out += [(p[0], q[0])] if single else words(p, q, old, new)
        if x < len(A):
            out += zip(A[x], B[y])
        i, j = x + 1, y + 1
    return kept(out, old, new)


KEPT = 8  # so many words in a row, which each version has once, did not change, whichever paragraphs they are in


ELSEWHERE = re.compile(rf'{HEADING.pattern}|\\[A-Za-z]*(?:note|caption|title|thanks|author|address|marginpar)[A-Za-z]*(?![A-Za-z])|\\date(?![A-Za-z])')  # what prints its text at another place, or in another way


def elsewhere(atoms: list[Atom]) -> list[str]:
    """For each atom the command that takes it out of the text, as \\footnote, or nothing. A colour does not, nor a macro that gives one."""
    out, of = list[str](), dict[int, str]()
    for i, a in enumerate(atoms):
        if a.place not in of:
            m = ELSEWHERE.match(atoms[i - 1].key) if i else None
            of[a.place] = m[0] if m else of.get(atoms[i - 1].place, '')
        out.append(of[a.place])
    return out


def kept(pairs: list[tuple[int | None, int | None]], old: list[Atom], new: list[Atom]) -> list[tuple[int | None, int | None]]:
    """Pairs the words that stayed in their place but not with their paragraph, as when it was split, joined or written anew.
    Rows of words that cross more than they bring, or something else than words, are text that moved."""
    rows = [[i for i, a in enumerate(atoms) if a.kind in INLINE] for atoms in (old, new)]
    where = elsewhere(old), elsewhere(new)
    once: list[dict[tuple[tuple[str, str], ...], int]] = []
    for inline, atoms, out_of in zip(rows, (old, new), where):
        found: dict[tuple[tuple[str, str], ...], int] = {}
        for x, few in enumerate(zip(*([(atoms[i].key, out_of[i]) for i in inline[n:]] for n in range(KEPT)))):
            found[few] = -1 if few in found else x
        once.append(found)
    same = {x: y for few, x in once[0].items() if x >= 0 and (y := once[1].get(few, -1)) >= 0}
    runs: list[list[tuple[int, int]]] = []
    for x in sorted(same):
        row = [*zip(rows[0][x:x + KEPT], rows[1][same[x]:same[x] + KEPT])]
        if same.get(x - 1) == same[x] - 1:
            runs[-1].append(row[-1])
        else:
            runs.append(row)

    def weight(some: Iterable[tuple[int, int]]) -> int:
        return sum(old[i].weight for i, _ in some)

    stay = {i: j for i, j in pairs if i is not None and j is not None}
    moved: dict[int, int] = {}
    for whole in sorted(runs, key=weight, reverse=True):
        run = [*dropwhile(lambda pair: not old[pair[0]].weight, whole)]  # a full stop before the first word belongs to the text before it
        brought = [(i, j) for i, j in run if stay.get(i) != j]
        if not brought:
            continue
        olds, news = zip(*run)
        crossed = [(a, b) for a, b in stay.items() if (bisect_left(olds, a), bisect_right(olds, a)) != (bisect_left(news, b), bisect_right(news, b))]
        if all(old[a].kind in INLINE for a, _ in crossed) and weight(crossed) < weight(brought):
            for a, _ in crossed:
                del stay[a]
            stay |= run
            moved |= brought
    if not moved:
        return pairs
    taken, touched = set(stay.values()), set(moved)
    for i, j in moved.items():
        for step in (1, -1):  # the signs and the commands that stand around these words in both versions
            a, b = i + step, j + step
            while 0 <= a < len(old) and 0 <= b < len(new) and a not in stay and b not in taken and old[a].key == new[b].key and not old[a].weight:
                stay[a] = b
                taken.add(b)
                touched.add(a)
                a, b = a + step, b + step
    for (a, b), (i, j) in pairwise([(-1, -1), *sorted(stay.items()), (len(old), len(new))]):
        if a in touched or i in touched:  # what is left between two words that stayed is paired as two paragraphs are
            p, q = [*range(a + 1, i)], [*range(b + 1, j)]
            if 2 * sum((Counter(old[x].key for x in p) & Counter(new[y].key for y in q)).values()) >= LIKE * (len(p) + len(q)) > 0:
                stay |= {x: y for x, y in words(p, q, old, new) if x is not None and y is not None}
    place = [{at: n for n, pair in enumerate(pairs) if (at := pair[side]) is not None} for side in (0, 1)]
    out: list[tuple[int | None, int | None]] = []
    i = j = 0
    for a, b in [*sorted(stay.items()), (len(old), len(new))]:
        alone = sorted([(place[0][x], 0, x) for x in range(i, a)] + [(place[1][x], 1, x) for x in range(j, b)])
        out += [(None, x) if side else (x, None) for _, side, x in alone]
        out += [(a, b)] * (a < len(old))
        i, j = a + 1, b + 1
    return out


def same_order(old_text: str, new_text: str) -> str:
    """The old source with the entries of its bibliography in the order of the new one, since an entry that only got another
    number has not changed. One that is gone stays behind the one that it followed."""
    def entries(text: str) -> Iterator[tuple[int, list[tuple[str, str]], int]]:
        for m in BIBLIOGRAPHY.finditer(text):
            begins = [x for x in ENTRY.finditer(text, m.start(), m.end()) if x[1]]
            if begins:
                yield begins[0].start(), [(x[1], text[x.start():y]) for x, y in zip(begins, [*(x.start() for x in begins[1:]), m.end()])], m.end()

    before, lists = [*entries(old_text)], [{key: k for k, (key, _) in enumerate(found)} for _, found, _ in entries(new_text)]
    for n, (start, found, end) in reversed([*enumerate(before)]):
        # Each chapter can have a list, with keys that others have too. If one came or went, the list that shares most keys.
        rank = lists[n] if len(lists) == len(before) and any(key in lists[n] for key, _ in found) else max(lists, key=lambda x: sum(key in x for key, _ in found), default={})
        after, order = -1, []
        for k, (key, text) in enumerate(found):
            after = rank.get(key, after)
            order.append((after, key not in rank, k, text))
        old_text = old_text[:start] + ''.join(text for *_, text in sorted(order)) + old_text[end:]
    return old_text


def increasing(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The longest subsequence of pairs that increases in both parts."""
    tails: list[int] = []
    chain: list[int] = []
    before: list[int] = []
    for n, (_, y) in enumerate(pairs):
        k = bisect_left(tails, y)
        before.append(chain[k - 1] if k else -1)
        tails[k:k + 1], chain[k:k + 1] = [y], [n]
    out, n = [], chain[-1] if chain else -1
    while n >= 0:
        out.append(pairs[n])
        n = before[n]
    return out[::-1]


LIKE = .4  # of the words of two paragraphs are in both, or they are no versions of each other
PAIRS = 1_500_000  # with more pairs of blocks than this, it is not each one that is weighed


def alone(P: list[Block], Q: list[Block], old: list[Atom], new: list[Atom]) -> list[tuple[int, int]]:
    """The blocks of both versions that have two words one after the other which no other block has."""
    where: list[dict[tuple[str, str], int]] = []
    for part, atoms in ((P, old), (Q, new)):
        found: dict[tuple[str, str], int] = {}
        for x, block in enumerate(part):
            w = words_of(atoms, block)
            for two in set(pairwise(w)):
                found[two] = -1 if two in found else x
        where.append(found)
    votes = Counter((x, where[1][two]) for two, x in where[0].items() if x >= 0 and where[1].get(two, -1) >= 0)
    best: dict[int, int] = {}
    for x, y in sorted(votes, key=lambda pair: (-votes[pair], pair)):
        best.setdefault(x, y)
    return sorted(best.items())


def by_label(atoms: list[Atom]) -> dict[int, set[str]]:
    """The formulas, tables, algorithms and pictures that have a label, or stand in a float that has one."""
    found = {i: {*a.labels} for i, a in enumerate(atoms) if a.labels and a.kind != 'struct'}
    floats: list[tuple[list[int], set[str]]] = []  # those that are open, each with what stands in it and has no label yet
    for i, a in enumerate(atoms):
        if m := FLOAT.match(a.key):
            if m[1] == 'begin':
                floats.append(([], set()))
            elif floats:
                inside, labels = floats.pop()
                if labels:
                    found |= dict.fromkeys(inside, labels)
                elif floats:
                    floats[-1][0].extend(inside)
        elif floats and a.kind == 'struct':
            floats[-1][1].update(a.labels)
        elif floats and a.kind in ('display', 'picture', *HOLDS) and i not in found:
            floats[-1][0].append(i)
    return found


def match_blocks(P: list[Block], Q: list[Block], old: list[Atom], new: list[Atom], names: tuple[dict[int, set[str]], dict[int, set[str]]]) -> list[tuple[Block, Block]]:
    """Pairs the blocks between two anchors so that they share as much as possible; an unpaired block goes with an empty one.
    names: the labels that each version has, by the atoms that they name."""
    if not P or not Q:
        return [(p, []) for p in P] + [([], q) for q in Q]
    bags = [[Counter(words_of(atoms, b)) for b in part] for part, atoms in ((P, old), (Q, new))]
    size = [[sum(c.values()) for c in bag] for bag in bags]
    keys = [{atoms[b[0]].key for b in part if atoms[b[0]].key.startswith('\\bibitem{')} for part, atoms in ((P, old), (Q, new))]
    everywhere = [set().union(*x.values()) for x in names]

    def share(x: int, y: int) -> float:
        a, b = P[x], Q[y]
        if (key := old[a[0]].key) in keys[1] or new[b[0]].key in keys[0]:  # an entry of the bibliography is itself, whatever it says
            return 1000 if key == new[b[0]].key else 0
        ka, kb = old[a[0]].kind, new[b[0]].kind
        single = len(a) == 1 == len(b) and 'struct' in (ka, kb)
        if single or {'display', 'block', 'picture', *HOLDS} & {ka, kb}:
            if ka != kb:
                return 0
            if single:
                return .5 if old[a[0]].key == new[b[0]].key else 0
        n, m = size[0][x], size[1][y]
        its, other = names[0].get(a[0], set()), names[1].get(b[0], set())
        if ka == kb and its & other:
            return max(sum((bags[0][x] & bags[1][y]).values()), 1)
        if min(n, m) * 4 < max(n, m) and max(n, m) > 12:
            return 0
        both = sum((bags[0][x] & bags[1][y]).values())
        # Two entries have much in common even so, as the name of a journal; one that only got another key has nearly all. So it is
        # with a formula or a table whose label names another one in the other version.
        another = bool(its & everywhere[1] or other & everywhere[0])
        return both if 2 * both >= (.8 if another or key.startswith('\\bibitem') else LIKE) * (n + m) or ka == kb and ka in ('block', 'picture') and not another else 0

    n, m = len(P), len(Q)
    if n * m > PAIRS:
        sure = increasing([(x, y) for x, y in alone(P, Q, old, new) if share(x, y)])
        if not sure:  # they have next to nothing in common
            return [(P[x] if x < n else [], Q[x] if x < m else []) for x in range(max(n, m))]
        ends = [(-1, -1), *sure, (n, m)]
        return [pair for (x, y), (u, v) in pairwise(ends)
                for pair in [*([(P[x], Q[y])] if x >= 0 else []), *match_blocks(P[x + 1:u], Q[y + 1:v], old, new, names)]]
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    gain = [[0.0] * m for _ in range(n)]
    for x in range(n - 1, -1, -1):
        for y in range(m - 1, -1, -1):
            g = gain[x][y] = share(x, y)
            best[x][y] = max(best[x + 1][y], best[x][y + 1], best[x + 1][y + 1] + g if g else 0)
    out: list[tuple[Block, Block]] = []
    x = y = 0
    while x < n and y < m:
        # An environment stands close around what is the same in it: of several places as good, a \\begin takes the last one, and an
        # \\end the first. A deleted slide stood in the next one, which it ran off.
        later = gain[x][y] and old[P[x][0]].key.startswith('\\begin') and best[x][y] in (best[x + 1][y], best[x][y + 1])
        if gain[x][y] and best[x][y] == best[x + 1][y + 1] + gain[x][y] and not later:
            out.append((P[x], Q[y]))
            x, y = x + 1, y + 1
        elif best[x][y] == best[x + 1][y]:
            out.append((P[x], []))
            x += 1
        else:
            out.append(([], Q[y]))
            y += 1
    return out + [(p, []) for p in P[x:]] + [([], q) for q in Q[y:]]


def closing(s: str) -> str:
    """The braces that keep the blank behind a piece of source, which TeX skips when a command ends the piece."""
    _, command, name = s.rpartition('\\')
    return '{}' if command and name.rstrip().isalpha() else ''


def side_by_side(texts: Iterable[str]) -> str:
    """Pieces of a source with a blank between them. All that put such pieces together do it here."""
    *pieces, last = [*texts] or ['']
    return ''.join(f'{x.rstrip()}{end} ' if (end := closing(x)) else f'{x} ' for x in pieces) + last


def words_of(atoms: list[Atom], block: Block) -> list[str]:
    if len(block) == 1 and atoms[block[0]].kind in HOLDS:
        return [a.key for a in atoms[block[0]].inner]
    if len(block) == 1 and atoms[block[0]].kind in ('display', 'block', 'picture'):
        return re.findall(r'\\[A-Za-z]+|[^\W_]+|[^\s\w]', atoms[block[0]].key)
    return [atoms[i].key for i in block]


def words(p: Block, q: Block, old: list[Atom], new: list[Atom]) -> list[tuple[int | None, int | None]]:
    """The word-level pairing of two blocks. A word that both have is no change, however much changed around it."""
    if not p or not q:
        return [(i, None) for i in p] + [(None, j) for j in q]
    out: list[tuple[int | None, int | None]] = []
    for tag, a, b, c, d in SequenceMatcher(None, [old[i].key for i in p], [new[j].key for j in q], autojunk=False).get_opcodes():
        out += zip(p[a:b], q[c:d]) if tag == 'equal' else [(i, None) for i in p[a:b]] + [(None, j) for j in q[c:d]]
    return versions(out, old, new)


def versions(pairs: list[tuple[int | None, int | None]], old: list[Atom], new: list[Atom]) -> list[tuple[int | None, int | None]]:
    """Pairs a deleted formula in the line with an added one that differs from it in a part, and a deleted picture with an added one."""
    out: list[tuple[int | None, int | None]] = []
    gone: list[int] = []
    come: list[int] = []

    def close() -> None:
        i = j = 0
        for x, y in [(x, y) for x, a in enumerate(gone) if old[a].kind in ('math', 'picture') for y, b in enumerate(come) if new[b].kind == old[a].kind]:
            p, q = old[gone[x]], new[come[y]]
            if x >= i and y >= j and (p.kind == 'picture' or len(q.key) >= 12 and formula.likeness(p.key, q.key) >= .6):
                out.extend([(a, None) for a in gone[i:x]] + [(None, b) for b in come[j:y]] + [(gone[x], come[y])])
                i, j = x + 1, y + 1
        out.extend([(a, None) for a in gone[i:]] + [(None, b) for b in come[j:]])
        gone.clear()
        come.clear()

    for i, j in [*pairs, (0, 0)]:
        if i is not None and j is not None:
            close()
            out.append((i, j))
        elif i is not None:
            gone.append(i)
        elif j is not None:
            come.append(j)
    return out[:-1]


FULL = 0   # the level of the full mark
WHOLE = 1  # of a formula marked in parts: the level at which it is marked as a whole instead


class Piece(NamedTuple):
    """A position in the new source, and what is inserted there at each level but the last."""
    at: int
    levels: tuple[str, ...]


@dataclass
class Edit:
    """One mark: 'add', 'del', 'cell' for a cell of a table with its old value, 'change' for a formula marked in parts,
    'picture' for one that came, went or changed, which the end of the marked file shows, 'entry' for a reference of
    biblatex, 'split' where a paragraph begins that did not, or 'join' where one does no longer.

    Level 0 is the full mark, every further one is simpler, and at the last level nothing is inserted. The pieces of
    an edit all have the same levels.
    """
    kind: str
    pieces: list[Piece]
    weight: int
    come: str = ''
    gone: str = ''
    before: str = ''  # the old formula of a 'change'
    steps: list[tuple[str, str]] = field(default_factory=list)  # and its changes, as (deleted, added)
    said: str | None = None  # what the list says for an added line of an algorithm, if not `come`
    table: int = -1  # where the table begins that the list tells as one change, of which this is a part
    number: int = 0  # of a picture
    old_at: int = -1  # and where it begins in the old source, if the old one is to be shown
    entry: str = ''  # the key of an entry of biblatex
    old_shot: Shot | None = None  # and itself, once a run of each version has taken it out
    new_shot: Shot | None = None
    at_end: bool = True  # whether the marked file shows changed pictures at its end
    level: int = 0
    lines: list[tuple[int, int]] = field(default_factory=list)  # of each piece in the marked source, as render() left it
    spans: list[tuple[int, int]] = field(default_factory=list)  # and its characters there

    def __post_init__(self) -> None:
        assert len({len(p.levels) for p in self.pieces}) == 1, self.pieces

    @property
    def at(self) -> int:
        """Where the edit begins in the new source."""
        return self.pieces[0].at

    @cached_property
    def out(self) -> int:
        """The level at which the edit is out of the marked file."""
        return len(self.pieces[0].levels)

    @property
    def shown(self) -> bool:
        return self.level < self.out

    @property
    def told(self) -> bool:
        """Whether the marked file shows the change: a picture at its end, if it has one, whatever becomes of the sign in the text."""
        return bool((self.old_shot or self.old_at < 0) and (self.new_shot or not self.come)) if self.kind == 'picture' and self.at_end else self.shown

    def lower(self) -> None:
        """One level simpler."""
        self.level = min(self.level + 1, self.out)

    def drop(self) -> None:
        """Out of the marked file: the change is then listed and not shown."""
        self.level = self.out


@dataclass
class Missing:
    """A change that no edit shows."""
    kind: str  # 'add', 'del', or 'note' when the text is not of the document but says what changed
    text: str
    weight: int
    at: int  # where it is, or would be, in the new source


STAR = re.compile(r'\\(begin|end)\{(equation|align|gather|multline|flalign|alignat|eqnarray|dmath|xalignat)\}')


def split_top(s: str, at: str) -> list[str]:
    """Splits a formula at '&' or at '\\\\', but not inside a group or an environment; a separator stays with what precedes it."""
    out, last, j, depth = [], 0, 0, 0
    while j < len(s):
        if s[j] == '{':
            j = max(group_end(s, j), j + 1)
        elif s[j] == '\\':
            m = NAME.match(s, j)
            depth += {'begin': 1, 'end': -1}.get(m[1], 0) if m else 0
            if at == '\\\\' and depth == 0 and m and m[2] == '\\':
                j = past(r'\*?(?:\[[^\]]*\])?', s, m.end())
                out.append(s[last:j])
                last = j
            else:
                j = m.end() if m else j + 1
        else:
            j += 1
            if at == '&' and depth == 0 and s[j - 1] == '&':
                out.append(s[last:j])
                last = j
    return [*out, s[last:]]


INNER = {'align': 'aligned', 'flalign': 'aligned', 'alignat': 'alignedat', 'xalignat': 'alignedat', 'xxalignat': 'alignedat', 'gather': 'gathered', 'multline': 'gathered', 'eqnarray': 'aligned', 'IEEEeqnarray': 'aligned'}
DISPLAY = re.compile(r'\s*(?:\$\$([\s\S]*)\$\$|\\\[([\s\S]*)\\\]|\\begin\{(\w+)\*?\}([\s\S]*)\\end\{\3\*?\})\s*')
BRACE = re.compile(r'\\empheq(big)?([lr])(brace|brack|angle|paren|vert|Vert|floor|ceil)')
SIGN = {'brace': r'\%sbrace', 'brack': '%s', 'angle': r'\%sangle', 'paren': '%s', 'vert': '|', 'Vert': r'\|', 'floor': r'\%sfloor', 'ceil': r'\%sceil'}


def options(s: str) -> dict[str, str]:
    """The keys and values of an option list."""
    out, depth, last = {}, 0, 0
    for j, c in enumerate(s + ','):
        depth += {'{': 1, '}': -1}.get(c, 0)
        if c == ',' and depth == 0:
            key, _, value = s[last:j].partition('=')
            value = value.strip()
            out[key.strip()] = value[1:-1] if value[:1] == '{' and group_end(value, 0) == len(value) else value
            last = j + 1
    return out


def delimiter(m: re.Match[str]) -> str:
    sign = {'brack': {'l': '[', 'r': ']'}, 'paren': {'l': '(', 'r': ')'}}.get(m[3], {}).get(m[2]) or SIGN[m[3]] % m[2] if '%' in SIGN[m[3]] else SIGN[m[3]]
    return sign


def one_box(shown: str) -> str | None:
    """A displayed formula as one box: its alignment inside aligned or gathered, and no numbers. None when it is not known how."""
    m = DISPLAY.fullmatch(shown)
    if not m:
        return None
    if re.search(r'\\(?:short)?intertext(?![A-Za-z])', shown):
        return None
    body = re.sub(r'\\(?:displaybreak(?:\[\d\])?|raisetag\{[^}]*\}|IEEE(?:yes|no)number|IEEEeqnarraynumspace)', '', next(x for x in (m[1], m[2], m[4]) if x is not None))
    body = re.sub(r'\\shove(?:left|right)\s*(?:\[[^\]]*\])?(?=\{)', '', body)
    name = m[3]
    if name == 'empheq':
        k = past(r'\s*', body)
        e = group_end(body, k, ']') if body[k:k + 1] == '[' else k
        env = re.compile(r'\s*\{(\w+)\*?(=\d+)?\}').match(body, max(e, k))
        if e < 0 or not env:
            return None
        inside = one_box(f'\\begin{{{env[1]}}}{"{" + env[2][1:] + "}" if env[2] else ""}{body[env.end():]}\\end{{{env[1]}}}')
        if inside is None:
            return None
        given = options(body[k + 1:e - 1]) if e > k else {}
        left, right = given.get('left', ''), given.get('right', '')
        a, b = BRACE.search(left), BRACE.search(right)
        if a or b:
            inside = f'\\left{delimiter(a) if a else "."}{inside}\\right{delimiter(b) if b else "."}'
        return BRACE.sub('', left) + inside + BRACE.sub('', right)
    if name in ('numcases', 'subnumcases'):
        k = past(r'\s*', body)
        e = group_end(body, k)
        if e < 0:
            return None
        rows = [split_top(row, '&') for row in split_top(body[e:], '\\\\')]
        cells = ''.join(c if n == 0 else re.sub(r'^([\s\S]*?)(\s*(?:\\\\(?:\[[^\]]*\])?)?\s*)$', r'\\quad\\text{\1}\2', c, count=1) for row in rows for n, c in enumerate(row))
        return f'{body[k + 1:e - 1]}\\left\\{{\\begin{{aligned}}{cells}\\end{{aligned}}\\right.'
    if name in INNER:
        head = ''
        if name in ('alignat', 'xalignat', 'xxalignat', 'IEEEeqnarray') and (g := re.match(r'\s*(?:\[[^\]]*\])?\s*(\{[^}]*\})', body)):
            head, body = g[1] if name != 'IEEEeqnarray' else '', body[g.end():]
        if name in ('eqnarray', 'IEEEeqnarray'):
            # Three columns become two: the sign goes with what follows it.
            body = ''.join(row[0] + ''.join(c.rstrip('&') + ' ' if n == 0 and len(row) > 2 else c for n, c in enumerate(row[1:])) for row in (split_top(r, '&') for r in split_top(body, '\\\\')))
        return f'\\begin{{{INNER[name]}}}{head}{trimmed(body)}\\end{{{INNER[name]}}}'
    if name not in (None, 'equation', 'displaymath', 'dmath', 'math'):
        return None
    return trimmed(re.sub(r'\\(begin|end)\{split\}', r'\\\1{aligned}', body))


TALL = 14  # a formula with more rows than this has to break across pages, so it is not put in a box


def rows(formula: str) -> int:
    return formula.count('\\\\') + 1


# Packages that number a formula only when something refers to it; there a deleted reference must not count.
REFERENCED_ONLY = re.compile(r'(?m)^[^%\n]*(?:\{autonum\}|showonlyrefs)')
CALL = re.compile(r'\\(?!h(?:yper)?ref(?![A-Za-z]))((eq|[cC]|auto)?ref|[A-Za-z]*(?:ref|cite[A-Za-z]*))(\*?\s*(?:\[[^\]]*\]\s*)*)\{([^{}]*)\}')


ONE_COMMAND = r'\\(?:[A-Za-z]+|[^\W\d_]+|\S)'  # with XeLaTeX its name can have other letters
DEFINITION = re.compile(rf'(?<!\\)(?:\\\\)*(\\(def|(?:re|provide)?newcommand|providecommand|DeclareMathOperator|DeclareRobustCommand)\*?\s*\{{?({ONE_COMMAND})\s*\}}?)')
COMMAND = re.compile(ONE_COMMAND)
INNER_COMMAND = re.compile(r'\\[A-Za-z@]*@')


def commands(source: str) -> set[str]:
    return set(COMMAND.findall(without_comments(source)))


def defined(source: str, style: bool = False) -> Iterator[tuple[str, str]]:
    """The commands that a source defines, each with its definition as it is written there. One inside of another definition is a
    part of that. One with an inner command, as in a style file, is left out, since that can need what is set around it."""
    clear, at = without_comments(source, blanks=True), 0
    while m := DEFINITION.search(clear, at):
        at = start = m.end()
        if m[2] == 'def':  # what its arguments stand between goes up to the brace
            start = clear.find('{', at)
        else:
            while clear[(start := past(r'\s*', clear, start)):start + 1] == '[' and (stop := group_end(clear, start, ']')) > 0:
                start = stop
        end = -1 if start < 0 else group_end(clear, start) if clear[start:start + 1] == '{' else past(f'(?:{ONE_COMMAND}|.)?', clear, start)
        if end < 0:
            continue
        at = end
        inner = style or clear.rfind('\\makeatletter', 0, m.start(1)) > clear.rfind('\\makeatother', 0, m.start(1))
        if not (inner and INNER_COMMAND.search(clear, m.start(1), end)):
            yield m[3], source[m.start(1):end]


def of_styles(sources: Iterable[str]) -> dict[str, str]:
    """What style files define."""
    return {name: x for source in sources for name, x in defined(source, style=True)}


def meanings(text: str, styles: Mapping[str, str], undefined: Collection[str]) -> dict[str, str]:
    """What the old version defines, by the commands. Of several definitions the last one of the preamble counts, and in the body the
    first one. One that needs a command that neither version has for it is left out."""
    begin = begin_document(text).start(1)
    out = {**styles, **dict(defined(text[:begin]))}
    for name, x in defined(text[begin:]):
        out.setdefault(name, x)
    while lost := [name for name, x in out.items() if any(y[1:] in undefined and y not in out for y in commands(x) if y != name)]:
        for name in lost:
            del out[name]
    return out


def needed(used: str, known: Mapping[str, str]) -> dict[str, str]:
    """Those of the definitions that a text without comments needs, with those that they need themselves."""
    found, new = set[str](), set(COMMAND.findall(used)) & known.keys()
    while new:
        found |= new
        new = {x for name in new for x in commands(known[name])} & known.keys() - found
    return {name: x for name, x in known.items() if name in found}


# A label has five entries where hyperref is loaded and since LaTeX of June 2023, and two before.
ENTRIES = '\\def\\TC@entries{\\@ifpackageloaded{hyperref}\\@firstoftwo{\\@ifl@t@r\\fmtversion{2023/06/01}\\@firstoftwo\\@secondoftwo}}\n'
# The fourth is the place in the PDF, such as equation.2, which in the marked file is that of another formula. So an old label has
# equation.TCold:KEY there, whose beginning \\autoref reads, and the link goes to where the new version has that label. Without
# one there is no link.
LINKS = r'''\def\TC@oldkey#1.TCold:#2.TCold:#3\@nil{#2}\def\TC@anchor#1#2#3#4#5\@nil{#4}
\AtBeginDocument{\ifdefined\hyper@link\let\TC@goto\hyper@link\def\hyper@link#1#2#3{\edef\TC@to{#2}\edef\TC@key{\expandafter\TC@oldkey\TC@to.TCold:.TCold:\@nil}%
\ifx\TC@key\@empty\TC@goto{#1}{#2}{#3}\else
\edef\TC@to{\ifcsname r@\TC@key\endcsname\expandafter\expandafter\expandafter\TC@anchor\csname r@\TC@key\endcsname\@empty\@empty\@empty\@empty\@nil\fi}%
\ifx\TC@to\@empty#3\else\TC@goto{#1}{\TC@to}{#3}\fi\fi}\fi}
'''


LINK_TO = re.compile(r'(\\hyperref\s*\[)([^\[\]{}]*)\]')  # \hyperref[key]{text}


def fields(value: str) -> list[str]:
    """The entries of a label in the .aux file, without their braces."""
    out, i = [], 0
    while value[i:i + 1] == '{' and (j := group_end(value, i)) > 0:
        out.append(value[i + 1:j - 1])
        i = j
    return out


class Names:
    """The numbers that the old version printed for its labels and citations, read from its .aux file. In deleted text a key gets the
    prefix TCold: and definitions() gives it the old number. Under biblatex the key of an entry that went or changed gets it too,
    and finds the old entry; `entries` has these keys, and is None without biblatex. A reference command that the new version does
    not use, such as \\cref without its package, is replaced: by the number alone, or by \\cite. One that the document defines is
    replaced by its definition, where the keys stand in the commands of LaTeX."""

    def __init__(self, aux: str, new_text: str, old_text: str = '', lacking: frozenset[str] = frozenset(), entries: Collection[str] | None = None) -> None:
        self.lacking = unknown = lacking  # what neither the new version defines nor lost_macros() brings back is printed by its name
        self.unknown = re.compile(rf'(\\\\)|\\({"|".join(sorted(unknown, key=len, reverse=True))})(?![A-Za-z])') if unknown else None
        self.quiet = bool(REFERENCED_ONLY.search(new_text))
        self.commands = set(re.findall(r'\\([A-Za-z]+)', without_comments(new_text)))  # what the new version uses, and so defines
        self.known: dict[str, str] = {}
        self.used: dict[str, str] = {}
        self.entries, self.sources = entries, dict[str, str]()
        self.macros = {m[1] or m[3]: (int(m[2] or 0) if m[1] else len(m[4]) // 2, without_comments(old_text[m.end() + 1:group_end(old_text, m.end()) - 1])) for m in MACRO.finditer(old_text) if m[1] or m[3]}
        self.macros = {name: (n, body) for name, (n, body) in self.macros.items() if '@' not in body and '##' not in body and not re.search(rf'\\{name}(?![A-Za-z])', body)
                       and any('#' in x[4] for x in CALL.finditer(body)) and all(int(x) <= n for x in re.findall(r'#(\d)', body))}
        for m in re.finditer(r'(?m)^\\(bibcite|newlabel)\{([^{}]+)\}(?=\{)', aux):
            j = group_end(aux, m.end())
            if j > 0 and '#' not in aux[m.end():j]:
                self.known[f'{m[1][0]}:{m[2]}'] = aux[m.end() + 1:j - 1]

    def rename(self, source: str) -> str:
        if '\\' not in source:
            return source
        out, at = '', 0
        for start, end, text in self.macros_in(source):
            written = self.rename(text)
            self.sources[written] = source[start:end]
            out, at = out + self.renamed(source[at:start]) + written, end
        return out + self.renamed(source[at:])

    def renamed(self, source: str) -> str:
        source = CALL.sub(self.call, LINK_TO.sub(self.link, source))
        return self.unknown.sub(lambda m: m[1] or f'\\TCname{{{m[2]}}}', source) if self.unknown else source

    def source(self, text: str) -> str:
        """Deleted text with the macros and the citations of the old source again where rename() wrote others."""
        for written, before in reversed(self.sources.items()):  # a macro in another one was written first
            text = text.replace(written, before)
        return text

    def macros_in(self, source: str) -> Iterator[tuple[int, int, str]]:
        """Where a macro of the document stands that refers to its arguments, and what it stands for."""
        at = 0
        for m in re.finditer(rf'\\({"|".join(sorted(self.macros, key=len, reverse=True))})(?![A-Za-z@])', source) if self.macros else ():
            count, body = self.macros[m[1]]
            args = ['']  # the first is #1
            end = m.end()
            while len(args) <= count and source.startswith('{', start := past(r'\s*', source, end)) and (stop := group_end(source, start)) > 0:
                args.append(source[start + 1:stop - 1])
                end = stop
            if m.start() >= at and len(args) > count:
                yield m.start(), end, ''.join(args[int(x)] if k % 2 else x for k, x in enumerate(re.split(r'#(\d)', body)))
                at = end

    def link(self, m: re.Match[str]) -> str:
        return m[1] + (f'TCold:{m[2]}' if self.use(f'n:{m[2]}') else m[2]) + ']'

    def use(self, key: str) -> bool:
        self.used |= {f'{key}{x}': self.known[f'{key}{x}'] for x in ('', '@cref') if f'{key}{x}' in self.known}
        return key in self.known

    def call(self, m: re.Match[str]) -> str:
        kind, keys = 'b' if 'cite' in m[1] else 'n', []
        of_biblatex = kind == 'b' and self.entries is not None
        for key in m[4].split(','):
            key = key.strip()
            keys.append(f'TCold:{key}' if (key in (self.entries or ()) if of_biblatex else self.use(f'{kind}:{key}')) else key)
        if kind == 'n' and (self.quiet and (m[2] or m[1] == 'ref') or m[1] not in self.commands | {'ref', 'pageref'}):
            return ('(\\TCref{%s})' if m[2] == 'eq' else '\\TCref{%s}') % ','.join(keys)
        # A cite command that the new version does not have is replaced by \\cite; \\ref is LaTeX's own.
        there = m[1] in self.commands or of_biblatex and m[1] not in self.lacking
        return f'\\{m[1] if kind == "n" or there else "cite"}{m[3]}{{{",".join(keys)}}}'

    def definitions(self) -> str:
        out = []
        for key, value in self.used.items():
            name = f'\\expandafter\\gdef\\csname {"b" if key[0] == "b" else "r"}@TCold:{key[2:]}\\endcsname'
            if key[0] == 'n' and not key.endswith('@cref'):
                parts = [*fields(value), *[''] * 5][:5]
                if parts[3]:
                    parts[3] = f'{parts[3].partition(".")[0]}.TCold:\\detokenize{{{key[2:]}}}'
                parts = [f'{{{x}}}' for x in parts]
                out.append(f'\\TC@entries{{{name}{{{"".join(parts)}}}}}{{{name}{{{"".join(parts[:2])}}}}}\n')
            else:
                out.append(f'{name}{{{value}}}\n')
        return f'\\makeatletter\n{ENTRIES + LINKS}{"".join(out)}\\makeatother\n' if out else ''


DISPLAY_HEAD = re.compile(r'\\begin\{(?:(x*alignat)\*?\}\s*\{\d+|(\w+)\*?)\}')
EMPHEQ = re.compile(r'\\begin\{empheq\}\s*(\[(?:[^\[\]{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\])?\s*\{(\w+)\*?(?:=\d+)?\}')
NUMBERED = {'align', 'gather', 'flalign', 'alignat', 'xalignat', 'eqnarray'}


def inside(s: str) -> tuple[int, int, str, str] | None:
    """Where the formula itself stands in the source of a formula, its environment, and what else must agree."""
    for mark in ('$$', '$', '\\[', '\\('):
        if s.startswith(mark):
            return len(mark), len(s) - len(mark), '', ''
    if m := EMPHEQ.match(s):
        return m.end(), s.rfind('\\end'), m[2], m[1] or ''
    m = DISPLAY_HEAD.match(s)
    if not m or not (name := m[1] or m[2]) or name in ('empheq', 'numcases', 'subnumcases', 'IEEEeqnarray'):
        return None
    return m.end(), s.rfind('\\end'), name, ''


COUNTED = re.compile(r'\\begin\s*\{(?!displaymath\})[A-Za-z]+\}')  # a displayed formula with a number: no star, and not \[
BOXES = ('math', 'call')  # ulem makes one box of each
# What says nothing by itself: the end of a group or an environment, a column, a row, and a label, which is not printed.
CLOSER = re.compile(r'[{}\]&]|\\end(?![A-Za-z])|\\\\|\\label(?![A-Za-z])')


@dataclass
class Gone:
    """A part of what was deleted at one place: text that runs on, a heading, a displayed formula, a picture or one of HOLDS."""
    kind: str
    source: str
    weight: int
    starts: bool = False  # a paragraph
    item: bool = False  # it begins an item of a list
    picture: tuple[int, int, str] | None = None  # its number, place and source; `source` is what stands for it


class Marker:
    """Turns the pairing into edits, and keeps a list of the changes that no edit shows."""

    def __init__(self, old_text: str, new_text: str, old: list[Atom], new: list[Atom], names: Names, deletions: bool, redrawn: Callable[[str], bool], numbers: Iterator[int]) -> None:
        self.old_text, self.new_text, self.old, self.new = old_text, new_text, old, new
        self.names, self.deletions, self.redrawn, self.numbers = names, deletions, redrawn, numbers  # the last ones of pictures
        self.out: list[Edit] = []
        self.missing: list[Missing] = []
        self.allowed = places_for_text(new)
        self.lines = ''  # as in Reader, when it marks the lines of an algorithm
        self.floats = in_floats(old), in_floats(new)
        self.front = next((i for i in range(len(old) - 1, -1, -1) if old[i].key == '\\maketitle' or old[i].start < begin_document(old_text).start(1)), -1)
        self.behind = next((j for j, a in enumerate(new) if a.key == '\\maketitle'), -1)

    def within(self, old: tuple[Atom, ...], new: tuple[Atom, ...]) -> Marker:
        """One for what is inside of a table or an algorithm."""
        return Marker(self.old_text, self.new_text, [*old], [*new], self.names, self.deletions, self.redrawn, self.numbers)

    def run(self, pairs: list[tuple[int | None, int | None]]) -> None:
        todo: list[tuple[int | None, int | None]] = []
        ready: dict[int, Edit] = {}
        for i, j in pairs:
            if i is not None and j is not None and self.old[i].key != self.new[j].key and self.old[i].kind in ('display', 'math'):
                if edit := self.change(self.old[i], self.new[j], self.allowed[j]):
                    ready[j] = edit
                else:
                    todo += [(i, None), (None, j)]
                    continue
            todo.append((i, j))
        k, seen = 0, -1  # seen: the last atom of the new source that was passed
        while k < len(todo):
            i, j = todo[k]
            if i is not None and j is not None:
                if self.new[j].kind in HOLDS:
                    (self.tabular if self.new[j].kind == 'table' else self.algorithm)(self.old[i], j)
                    seen, k = j, k + 1
                    continue
                if self.new[j].kind == 'picture':
                    self.picture(i, j)
                elif j in ready:
                    self.out.append(ready[j])
                self.arguments(self.old[i], self.new[j])
                seen, k = j, k + 1
                continue
            gone: list[int] = []
            come: list[int] = []
            while k < len(todo) and (todo[k][0] is None or todo[k][1] is None):
                i, j = todo[k]
                if i is not None:
                    if come and starts_block(self.old, i) or gone and (self.old[i].key.startswith('\\bibitem') or self.lines and self.old[i].par):
                        break
                    gone.append(i)
                elif j is not None:
                    come.append(j)
                k += 1
            # Where only structure changed, such as \\section to \\subsection around the same words, no mark stands.
            if not self.lines and all(self.old[i].kind == 'struct' for i in gone) and all(self.new[j].kind == 'struct' for j in come):
                at = self.new[come[0]].start if come else self.new[seen + 1].start if seen + 1 < len(self.new) else self.new[-1].end
                for kind, text, atoms, run in (('del', self.old_text, self.old, gone), ('add', self.new_text, self.new, come)):
                    self.missing += [Missing(kind, opened(text[atoms[x].start:atoms[x].end]), lost(atoms[x]), at) for x in run if not CLOSER.match(atoms[x].key)]
                seen = come[-1] if come else seen
                continue
            if gone and self.deletions:
                # The text of an item and the next \item: rather that item with its own \item, before the one that stays.
                first = gone[0] - 1
                if seen > 0 and first >= 0 and self.old[gone[-1]].key == '\\item' == self.old[first].key == self.new[seen].key and gone == [*range(gone[0], gone[-1] + 1)]:
                    self.deletion([first, *gone[:-1]], seen - 1)
                else:
                    for part, behind in self.slides(gone, seen):
                        self.deletion(part, behind)
            if come:
                self.addition(come)
                seen = come[-1]

    @cached_property
    def slide_ends(self) -> list[int]:
        return [j for j, a in enumerate(self.new) if FRAME.match(a.key)]

    def slides(self, gone: list[int], seen: int) -> list[tuple[list[int], int]]:
        """What was deleted, in parts, each with the atom of the new source that it goes behind: slides that went as a whole
        go behind the one that they would stand in, since the text of a slide has no other page to go on."""
        edge = next(iter(self.slide_ends[bisect_left(self.slide_ends, seen + 1):]), None)
        keys = [self.old[i].key for i in gone]
        ends = [n for n, key in enumerate(keys) if key == '\\end{frame}']
        first = next((n for n, key in enumerate(keys) if key.startswith('\\begin{frame}') and ends and n < ends[-1]), None)
        if edge is None or first is None or not self.new[edge].key.startswith('\\end'):
            return [(gone, seen)]
        rest = gone[:first] + gone[ends[-1] + 1:]
        return [(rest, seen)] * bool(rest) + [(gone[first:ends[-1] + 1], edge)]

    def picture(self, i: int | None, j: int) -> None:
        """A picture that came or changed gets a sign beside it and no mark inside. One from a file can change under its name."""
        b = self.new[j]
        come, gone = self.new_text[b.start:b.end], ''
        if i is not None:
            a = self.old[i]
            gone = self.old_text[a.start:a.end]
            if a.key == b.key and not self.redrawn(come):
                return
        n, before = next(self.numbers), self.old[i] if i is not None else None
        weight = b.weight + (before.weight if before else 0) if not before or before.key != b.key else 0
        self.out.append(Edit('picture', [Piece(b.start, ('\\TCpicture{}',)), Piece(b.end, ('\\TCpictured{}',))], weight,
                             come=come, gone=gone, number=n, old_at=before.start if before and self.deletions else -1))

    def paragraphs(self, pairs: list[tuple[int | None, int | None]]) -> None:
        """The signs for the paragraphs that were split or joined. At a place with other marks the sign comes first, but behind
        deleted paragraphs, which end the one that the sign stands in. An empty line before a displayed formula, behind a list or in a
        footnote is in `missing`."""
        before, out_of = set(pairs), elsewhere(self.new)
        for kind, j in breaks(pairs, self.old, self.new):
            at = self.new[j].start
            if kind == 'split' or self.deletions:
                behind = next((n for n, e in enumerate(self.out) if e.at > at or e.at == at and not e.pieces[0].levels[0].startswith('\\par')), len(self.out))
                self.out.insert(behind, Edit(kind, [Piece(at, (f'\\TC{kind}{{}}',))], 0))
        for x, y in pairs:
            if x and y and (x - 1, y - 1) in before and self.old[x].par != self.new[y].par and (
                    self.new[y].kind == 'display' or in_line(self.new[y]) and (out_of[y] or self.new[y - 1].key.startswith('\\end{'))):
                self.missing.append(Missing('add' if self.new[y].par else 'del', '\\par', 0, self.new[y].start))

    def arguments(self, a: Atom, b: Atom) -> None:
        """What two paired atoms hide in their keys: an argument of \\begin{...} that is not text, such as a width, the label of
        an entry of the bibliography, an overlay of beamer, and whether a displayed formula has a number. No mark shows a change in it. It is listed without a
        weight, since most of it is not text."""
        old, new = self.old_text[a.start:a.end], self.new_text[b.start:b.end]
        if a.kind == 'struct' and plain(old) != plain(new) and (old.startswith(('\\begin', '\\bibitem')) and new.startswith(old[:6]) or OVERLAID.match(old) or OVERLAID.match(new)):
            self.missing += [Missing('del', old, 0, b.start), Missing('add', new, 0, b.start)]
        if a.kind == 'display' and bool(COUNTED.match(old)) != bool(COUNTED.match(new)):
            self.missing += [Missing(kind, s[:s.index('}') + 1] if s.startswith('\\begin') else s[:2], 0, b.start) for kind, s in (('del', old), ('add', new))]

    def change(self, a: Atom, b: Atom, allowed: bool) -> Edit | None:
        """A formula marked in parts; the next levels mark it as a whole."""
        old, new = self.old_text[a.start:a.end], self.new_text[b.start:b.end]
        p, q = inside(old), inside(new)
        if not p or not q or p[3] != q[3]:
            return None
        inline = b.kind == 'math'
        found = formula.compare(old[p[0]:p[1]], new, q[:2], q[2] in NUMBERED, inline, .6 if inline else .5, cuts=self.deletions)
        if not found:
            return None
        if inline:
            cut = ['', '']
            if self.deletions:
                cut = [f'\\TCdelbox{{{old}}} ', f'{{\\TCgoing {old}}} ']
            first, last = ('', cut[0] + '\\TCaddbox{', cut[1] + '{\\color{tcadd}'), ('', '}', '}')
        else:
            cut = [f'\\begingroup\\TCgoing {x}\\endgroup ' for x in deleted_display(old)] if self.deletions else ['', '']
            wrap = '\\begingroup\\color{tcadd}'
            box = allowed and rows(new) <= TALL
            first, last = ('', cut[0] + ('\\TCopen ' if box else wrap), cut[1] + wrap), ('', '\\TCclose ' if box else '\\endgroup ', '\\endgroup ')
        rename = self.names.rename
        pieces = [Piece(b.start, tuple(map(rename, first))), *(Piece(b.start + at, (rename(text), '', '')) for at, text in sorted(found.pieces.items())), Piece(b.end, last)]
        come, gone = ' '.join(found.come), ' '.join(found.gone)
        return Edit('change', pieces, a.weight + b.weight, come, gone, old, found.steps)

    def nested(self, old: tuple[Atom, ...], new: tuple[Atom, ...]) -> None:
        """Marks inside a cell, with the atoms of it alone. Words that took the place of others are one mark with these, so that
        they can stand above each other where the cell cannot break its line."""
        part = self.within(old, new)
        part.run(words([*range(len(old))], [*range(len(new))], part.old, part.new))
        out: list[Edit] = []
        for e in sorted(part.out, key=lambda e: e.at):
            if out and (out[-1].kind, e.kind) == ('del', 'add') and not self.new_text[out[-1].at:e.at].strip():
                gone = out.pop()
                full, plain_one = (x.strip() + (' ' if x != x.strip() else '') for x in gone.pieces[0].levels)
                first, last = e.pieces[0], e.pieces[-1]
                e = Edit('cell', [Piece(first.at, (f'\\TCswap{{{full}}}{{{first.levels[0]}', plain_one + first.levels[1])), *e.pieces[1:-1],
                                  Piece(last.at, (last.levels[0] + '}', last.levels[1]))], gone.weight + e.weight, e.come, gone.gone)
            out.append(e)
        self.out += out
        self.missing += part.missing

    def tabular(self, a: Atom, j: int) -> None:
        """A table that changed: in its cells, where the old values have a place in the new one; else the new table with its
        changes in colour, and the old one whole below it."""
        b, old_text, new_text = self.new[j], self.old_text, self.new_text
        tops = table.body(old_text, a.start), table.body(new_text, b.start)
        begins = old_text[a.start:tops[0]], new_text[b.start:tops[1]]
        if plain(begins[0]) != plain(begins[1]):
            self.missing += [Missing('del', begins[0], 0, b.start), Missing('add', begins[1], 0, b.start)]
        if a.key == b.key:
            return
        P, Q = table.grid(old_text, tops[0], a.inner[-1].start), table.grid(new_text, tops[1], b.inner[-1].start)
        change = table.compare(old_text, P, Q, new_text[max(new_text.rfind('\n\n', 0, b.start), 0):b.end])
        self.frames(a, b, change.stayed)
        whole = b.start if self.deletions and not change.fits else -1
        if self.deletions and change.fits:
            for row, at, closed in change.gone:
                self.deleted_row(row, at, closed, change.to if change.to and len(change.to) < table.width(Q) else None)
        first = len(self.out)
        for c, d in change.cells:
            if c and d and change.fits and self.deletions:
                self.cell(a, b, c, d)
            elif d:
                self.added([d], whole)
        if len(cells := [e for e in self.out[first:] if e.kind == 'cell']) > MANY:
            for e in cells:
                e.table = b.start
        for row in change.come:
            self.added(row.cells, whole)
        if self.deletions and not change.fits:
            self.beside(a, j, [c for c, _ in change.cells if c] + [c for row, _, _ in change.gone for c in row.cells], len(P) + len(Q))

    def algorithm(self, a: Atom | None, j: int) -> None:
        """An algorithm that changed: line by line, as other text. Where a line went that opened or closed a block, or that has a
        word of its own, the lines around it had another meaning, so the old algorithm stands crossed out below the new one."""
        b, inner = self.new[j], a.inner if a else ()
        if a and a.key == b.key:
            return
        part = self.within(inner, b.inner)
        part.lines = 'begin' if b.inner[0].key == '\\begin{algorithmic}' else 'end'
        pairs = align(part.old, part.new)
        caption = in_captions(part.old)
        whole = self.deletions and any(n is None and part.old[m].key.startswith('\\item') and not STEP.fullmatch(part.old[m].key) for m, n in pairs if m is not None)
        if whole:
            gone = [part.old[m] for m, n in pairs if m is not None and n is None and m not in caption]
            pairs = [(m, n) for m, n in pairs if n is not None or m in caption]
        part.run(pairs)
        if a and whole:
            source, weight = self.names.rename(self.old_text[a.start:a.end]), sum(x.weight for x in gone)
            text = side_by_side(self.old_text[x.start:x.end] for x in gone if x.kind != 'struct')
            lines = sum(x.par for x in (*inner, *b.inner))
            if part.lines == 'begin' and lines <= table.TALL:
                piece = Piece(b.end, tuple(f'%\n{x}' for x in deleted_lines(source)))
            else:
                k = next((k for k in range(j + 1, len(self.new)) if self.allowed[k] and not self.floats[1][k]), None)
                piece = Piece(self.new[k].start if k is not None else self.new[-1].end, (deleted_lines(source)[1],) * 2)
            part.out.append(Edit('del', [piece], weight, gone=text))
        for e in part.out:
            if e.said is None:
                e.said = e.come or e.gone
            if whole or not a:
                e.table = b.start
        self.out += part.out
        self.missing += [x for x in part.missing if not x.text.startswith('\\begin{algorithm')]

    def frames(self, a: Atom, b: Atom, rows: list[tuple[table.Row, table.Row]]) -> None:
        """Lists what changed around the cells of the rows that stayed, such as a colour or how many columns a cell takes."""
        def around(text: str, atoms: tuple[Atom, ...], starts: list[int], row: table.Row) -> list[Atom]:
            found = atoms[bisect_left(starts, row.start):bisect_left(starts, row.cells[-1].b)]
            return [x for x in found if x.key[:1] == '\\' != x.key[1:2] and not table.LINE.match(text, x.start) and not any(c.start <= x.start < c.end for c in row.cells)]

        starts = [x.start for x in a.inner], [x.start for x in b.inner]
        for p, q in rows:
            was, now = around(self.old_text, a.inner, starts[0], p), around(self.new_text, b.inner, starts[1], q)
            for kind, text, mine, theirs in (('del', self.old_text, was, now), ('add', self.new_text, now, was)):
                rest = Counter(x.key for x in theirs)
                for x in mine:
                    if not rest[x.key]:
                        self.missing.append(Missing(kind, opened(text[x.start:x.end]), 0, q.start))
                    rest[x.key] -= 1

    def deleted_row(self, row: table.Row, at: int, closed: bool, to: list[int] | None) -> None:
        """A row of the old table at a place of the new one; with columns that came, its cells stand in their new places."""
        text, levels = self.old_text, []
        for full in (True, False):
            marks = [opening('del', text[c.start:c.end]) if full else '{\\TCgoing ' for c in row.cells]
            shown = [f'{text[c.a:c.start]}{{{mark}{self.names.rename(text[c.start:c.end])}}}}}{text[c.end:c.b]}' if c.key else '' for c, mark in zip(row.cells, marks)]
            if to:
                shown = [shown[to.index(n)] if n in to else '' for n in range(max(to) + 1)]
            line = ' & '.join(shown)
            levels.append(f' {line} \\\\ ' if closed else f' \\\\ {line}')
        gone = [text[c.start:c.end] for c in row.cells]
        self.out.append(Edit('del', [Piece(at, tuple(levels))], sum(map(weigh, gone)), gone=side_by_side(gone)))

    def added(self, cells: list[table.Cell], whole: int) -> None:
        """New cells, in colour. In a table that the list tells as one change, whole is where it begins."""
        cells = [c for c in cells if c.key]
        pieces = [p for c in cells for p in (Piece(c.start, ('{' + opening('add', self.new_text[c.start:c.end]), '{{\\color{tcadd}')), Piece(c.end, ('}}', '}}')))]
        come = [self.new_text[c.start:c.end] for c in cells]
        if weight := sum(map(weigh, come)):
            self.out.append(Edit('add', pieces, weight, side_by_side(come), table=whole))

    def cell(self, a: Atom, b: Atom, c: table.Cell, d: table.Cell) -> None:
        """One cell with its old value."""
        new = tuple(x for x in b.inner if d.start <= x.start and x.end <= d.end)
        old = tuple(x for x in a.inner if c.start <= x.start and x.end <= c.end)
        gone, come = self.old_text[c.start:c.end], self.new_text[d.start:d.end]
        if [x.key for x in old if x.kind != 'struct'] == [x.key for x in new if x.kind != 'struct']:
            self.missing += [Missing('del', gone, 0, d.start), Missing('add', come, 0, d.start)]
        elif old and new and (min(weigh(gone), weigh(come)) > LONG or '\\footnote' in gone + come or any(x.kind == 'picture' for x in old + new)):
            # A box holds no note, and a picture has no mark inside.
            self.nested(old, new)
        else:
            shown = self.names.rename(gone)
            levels = (f'{{\\TCcell{{{shown}}}{{', f'{{{{\\TCgoing {shown}}} {{\\color{{tcadd}}')
            if has_percent(gone + come):  # as for opening()
                levels = levels[1], levels[1]
            self.out.append(Edit('cell', [Piece(d.start, levels), Piece(d.end, ('}}', '}}'))], weigh(gone) + weigh(come), come, gone))

    def beside(self, a: Atom, j: int, gone: list[table.Cell], rows: int) -> None:
        """The old table, crossed out: below the new one, or in a paragraph of its own when the two do not fit on a page."""
        b, source = self.new[j], self.names.rename(self.old_text[a.start:a.end])
        text, weight = side_by_side(self.old_text[c.start:c.end] for c in gone), sum(weigh(self.old_text[c.start:c.end]) for c in gone)
        if rows <= table.TALL and not table.BREAKS.match(self.old_text, a.start) and not table.BREAKS.match(self.new_text, b.start):
            pieces = [Piece(b.start, ('\\TCtables ',)), Piece(b.end, (f'\\TCunder{{{unlabelled(source)}}}',))]
        else:
            k = next((k for k in range(j + 1, len(self.new)) if self.allowed[k] and not self.floats[1][k]), None)
            pieces = [Piece(self.new[k].start if k is not None else self.new[-1].end, tuple(f'\\par\\noindent {x}\\par ' for x in deleted_table(source)))]
        self.out.append(Edit('del', pieces, weight, gone=text, table=b.start))

    def addition(self, come: list[int]) -> None:
        text, new, out, missing = self.new_text, self.new, self.out, self.missing
        run: list[int] = []
        # The text of an \\item is marked, and the \\item is not listed as well. One at the end has its text after what was
        # added; where the added text itself follows an \\item, that is the one that was there before.
        bare = [j for j in come if new[j].key.startswith('\\item') and all(new[k].kind == 'struct' for k in come if k > j)]
        lone = bare[-1] if bare and new[bare[-1]].key != new[come[0] - 1].key else -1

        def close() -> None:
            if any(new[j].weight or new[j].kind in ('word', 'math') for j in run):  # a comma, or $+$, has no letter
                out.append(Edit('add', self.marked(run), sum(new[j].weight for j in run), come=text[new[run[0]].start:new[run[-1]].end]))
            run.clear()

        begins = [j for j in range(len(new)) if new[j].par] if self.lines else []
        last = -1  # of the atoms that an added line has marked
        for j in come:
            a = new[j]
            if j <= last:
                continue
            if self.lines and a.key.startswith('\\item'):
                close()
                if a.key.startswith('\\item\\') and not STEP.fullmatch(a.key):
                    last = self.line(j, next((k for k in begins if k > j), len(new)), {*come})
                elif a.key.startswith('\\item}') and j + 1 < len(new) and (j + 1 in come or not new[j + 1].key.startswith('\\item{')):
                    # What TeX prints between two blocks of a command or behind the last, such as "else" and "end".
                    end = new[j + 1].end if new[j + 1].key.startswith('\\item{') else a.end
                    out.append(Edit('add', [Piece(a.start, ('\\TCpush ',)), Piece(end, ('\\TCpop ',))], 0, said=''))
                continue
            if run and (a.kind not in INLINE or j != run[-1] + 1 or a.place != new[run[-1]].place or a.par):
                close()
            if a.kind in INLINE:
                run.append(j)
            elif a.kind == 'picture':
                self.picture(None, j)
            elif a.kind == 'lines':
                self.algorithm(None, j)
            elif a.kind == 'table':
                top = table.body(text, a.start)
                missing.append(Missing('add', text[a.start:top], 0, a.start))
                for row in table.grid(text, top, a.inner[-1].start):
                    self.added(row.cells, a.start)
            elif a.kind in ('display', 'block'):
                # Code, whose key has its \\end{...}: some packages take nothing after that in its line, or drop it.
                code = a.kind == 'block' and a.key.endswith(text[text.rfind('\\end{', a.start, a.end):a.end])
                wrap, shut = ('\\TCcode ', '\n\\endgroup ') if code else ('\\begingroup\\color{tcadd}', '\\endgroup ')
                box = a.kind == 'display' and a.flow == 'text' and rows(text[a.start:a.end]) <= TALL
                out.append(Edit('add', [Piece(a.start, ('\\TCopen ' if box else wrap, wrap)), Piece(a.end, ('\\TCclose ' if box else shut, shut))], a.weight, come=text[a.start:a.end]))
            elif a.weight or a.key.startswith('\\begin') or SHORT.match(a.key) or a.key.startswith('\\item') and j == lone:
                missing.append(Missing('add', opened(text[a.start:a.end]) if SHORT.match(a.key) else text[a.start:a.end], lost(a), a.start))
        if run:
            close()

    def marked(self, run: list[int]) -> list[Piece]:
        """The marks of added words, formulas and commands that follow each other."""
        text, new = self.new_text, self.new
        a, b = new[run[0]].start, new[run[-1]].end
        marks = {a: '\\TCadd{'}  # the mark that begins at a place: of words, or of a formula or a command
        for j in run:
            if new[j].kind in BOXES:
                marks |= {new[j].start: opening('add', text[new[j].start:new[j].end]), new[j].end: '\\TCadd{'}
        marks.pop(b, None)
        return [*(Piece(at, (x, '{\\color{tcadd}') if at == a else (f'}}{x}', '')) for at, x in sorted(marks.items())), Piece(b, ('}', '}'))]

    def line(self, j: int, stop: int, come: set[int]) -> int:
        """An added line of an algorithm from j up to stop that has a word of its own, such as \\If: the words that TeX prints for
        the command get the colour too. It returns the last atom that it marked."""
        new, runs = self.new, list[list[int]]()
        name = new[j].key[6:]
        head = ' '.join(re.findall('[A-Z]?[a-z]+|[A-Z]+', re.sub('^(?:Kw|[a-z])(?=[A-Z])', '', name))).lower()  # \\KwIn, \\uIf
        for k in range(j + 1, stop):
            if new[k].kind in INLINE:
                if runs and runs[-1][-1] == k - 1 and new[k].place == new[k - 1].place:
                    runs[-1].append(k)
                else:
                    runs.append([k])
        full = come >= {*range(j, stop)} and not any(new[k].kind in ('display', *HOLDS) for k in range(j, stop))
        block = stop < len(new) and new[stop].key.startswith('\\item{')
        end = new[stop].end if block else new[stop - 1].end
        if not full:
            runs = []
        # The words that a line without a block prints before its own can stand in a box, which sets the colour again.
        mark = '\\TCpush ' if block or self.lines == 'begin' and name.lower() in OPENS else '\\TCline '
        marks = [p for run in runs for p in self.marked(run)]
        words = side_by_side(self.new_text[new[run[0]].start:new[run[-1]].end] for run in runs)
        self.out.append(Edit('add', [Piece(new[j].start, (mark,) * 2), *(Piece(p.at, (p.levels[0], '')) for p in marks), Piece(end, ('\\TCpop ',) * 2)],
                             sum(new[k].weight for run in runs for k in run), words, said='' if head.startswith('end') else f'{head} {words}'.strip()))
        return stop - 1 if full else j

    def parts(self, gone: list[int], here: int) -> list[Gone]:
        """What was deleted at one place of the new source, in the parts that print apart from each other. What prints nothing by
        itself, or cannot be printed, goes to the list with the place `here`."""
        text, old, missing = self.old_text, self.old, self.missing
        out: list[Gone] = []
        heading = None  # the place of the heading that the atoms belong to
        fresh = False
        last, item = None, False
        title_at, closes = None, False  # the place of the title of a deleted environment, and whether it has words
        spaced = False  # whether a blank stood before this atom, or before the braces that precede it
        for i in gone:
            a = old[i]
            raw = text[a.start:a.end]
            spaced = spaced or last is None or a.start > last
            if a.kind == 'call' and 'includegraphics' in raw:
                missing.append(Missing('del', raw, a.weight, here))
            elif a.kind in INLINE:
                raw = self.names.rename(raw)
                raw = f'\ue000{raw}\ue001' if a.kind in BOXES else raw
                gap, spaced = ' ' if spaced else '', False
                kind = 'text' if heading is None else 'heading'
                opens = title_at is not None and not closes
                said = '(' + raw if opens else raw
                if out and out[-1].kind == kind and not a.par and not fresh:
                    out[-1].source = side_by_side([out[-1].source, said]) if gap else out[-1].source + said
                    out[-1].weight += a.weight
                else:
                    out.append(Gone(kind, said, a.weight, a.par or fresh or kind == 'heading', item))
                closes = closes or opens
                item = False
                fresh = False
            elif a.kind in ('display', *HOLDS):
                item = False
                out.append(Gone(a.kind, self.names.rename(raw), a.weight))
                if a.kind == 'table':
                    missing.append(Missing('del', raw[:table.body(raw, 0)], 0, here))
            elif a.kind == 'block':
                missing.append(Missing('del', raw, a.weight, here))
            elif a.kind == 'picture':
                n = next(self.numbers)
                out.append(Gone('picture', f'\\TCnopicture{{{n}}}', a.weight, picture=(n, a.start, raw)))
            else:
                if a.weight or a.key.startswith('\\begin') or SHORT.match(a.key) or a.key.startswith('\\item') and all(old[k].kind == 'struct' for k in gone if k > i):
                    missing.append(Missing('del', opened(raw) if SHORT.match(a.key) else raw, lost(a), here))
                item = a.key.startswith(('\\item', '\\bibitem')) or item and a.kind == 'struct'
                if a.key.startswith('\\begin') and a.key.endswith('['):
                    title_at, closes = a.place, False
                elif a.key == ']' and a.place == title_at:  # in brackets, as every theorem has it, or it runs into the text
                    if closes:
                        out[-1].source += ')'
                    title_at = None
                if HEADING.match(a.key):
                    heading = a.place
                elif a.place == heading:
                    heading, fresh = None, True
                fresh = fresh or bool(HEADING.match(a.key)) or a.key.startswith(('\\begin', '\\end', '\\item', '\\bibitem', '\\caption', '\\footnote'))
            last = a.end if a.kind in INLINE or a.key in ('{', '}') else None
        if title_at is not None and closes:  # the title of another environment ends behind it
            out[-1].source += ')'
        return out

    def went(self, x: Gone, piece: Piece) -> None:
        if x.picture:
            number, start, raw = x.picture
            self.out.append(Edit('picture', [piece], x.weight, gone=raw, number=number, old_at=start))
        else:
            words = in_words(x.kind, self.names.source(x.source) if x.kind == 'lines' else x.source)
            self.out.append(Edit('del', [piece], x.weight, gone=words, said=words if x.kind == 'lines' else None))

    def deletion(self, gone: list[int], seen: int) -> None:
        """Puts what was deleted at one place of the new source: in the line where the change is inside a paragraph, else between paragraphs."""
        old, new, out = self.old, self.new, self.out
        parts = self.parts(gone, new[seen + 1].start if seen + 1 < len(new) else new[-1].end)
        if not parts:
            return
        after = new[seen] if seen >= 0 else None
        before = new[seen + 1] if seen + 1 < len(new) else None
        if old[gone[0]].key.startswith('\\bibitem'):  # behind the definitions at the head of the bibliography
            before = next((x for x in new[seen + 1:] if x.kind != 'struct' or x.key.startswith(('\\bibitem', '\\end'))), before)
        if self.lines == 'end' and old[gone[0]].par and before and before.par and all(x.kind == 'text' for x in parts):
            body = side_by_side(x.source for x in parts)
            out.append(Edit('del', [Piece(before.start, tuple(f'\\TColdend{{{x}}} ' for x in (struck(body), bare(body))))], sum(x.weight for x in parts), gone=bare(body)))
            return
        if parts[0].item and before and re.match(rf'\\(?:item|bibitem)(?![A-Za-z])|\\end\{{(?:{"|".join(LIST_ENV)})\}}', before.key):
            for x in parts:
                lead = '\\par ' if not x.item else '\\TColdstep' if self.lines else '\\item[] '
                texts = SHOWN[x.kind](x.source) if x.kind in SHOWN else (struck(x.source), bare(x.source))
                self.went(x, Piece(before.start, tuple(f'{lead}{{\\TCgoing {y}}} ' for y in texts)))
            return
        # The rest of a paragraph whose beginning went stays with it; one that went whole is a paragraph here too.
        begins = gone[0] > 0 and old[gone[0]].par
        within = gone[-1] + 1 < len(old) and not old[gone[-1] + 1].par and in_line(old[gone[-1] + 1]) and before is not None and before.flow == 'text' and in_line(before)
        if len(parts) == 1 and parts[0].kind == 'text' and (self.lines or not (parts[0].starts and begins) or within):
            spot = after if after and after.kind in INLINE and not (begins and within and not self.lines) else before if before and (before.kind in INLINE or within) else None
            if spot:
                body = parts[0].source
                side = (self.new_text[spot.end - 1], bare(body)[0]) if spot is after else (bare(body)[-1], self.new_text[spot.start])
                gap = '' if any(map(CJK_LINE.match, side)) else ' '
                ends = closing(self.new_text[spot.start:spot.end]) if gap and spot.kind == 'word' else ''  # other commands can read what follows them
                lead, trail = (ends + gap, '') if spot is after else ('', gap)
                out.append(Edit('del', [Piece(spot.end if spot is after else spot.start, (f'{lead}{struck(body)}{trail}', f'{lead}{{\\TCgoing {bare(body)}}}{trail}'))], parts[0].weight, gone=bare(body)))
                return
        # What stood in the title goes below it.
        title = gone[0] <= self.front and old[gone[0]].flow == 'arg'
        # Text of the paragraphs goes behind a float: with much of it the float is higher than any page.
        loose = not all(self.floats[0][i] for i in gone if old[i].weight)
        j = next((j for j in range(max(seen, self.behind if title else -1) + 1, len(new)) if self.allowed[j] and not (loose and self.floats[1][j])), None)
        at = new[j].start if j is not None else new[-1].end
        for n, x in enumerate(parts):
            kind, body = x.kind, x.source
            shut = '\\par ' if n + 1 == len(parts) and not (within and j == seen + 1) or n + 1 < len(parts) and parts[n + 1].starts or kind == 'heading' else ' '
            if kind == 'display':
                shut = '\\par ' if n + 1 == len(parts) and j is not None and new[j].par else ''
                levels = [f'\\begingroup\\TCgoing {y}\\endgroup {shut}' for y in deleted_display(body)]
            elif kind == 'table':
                levels = [f'\\par\\noindent {y}\\par ' for y in deleted_table(body)]
            elif kind == 'lines':
                levels = [*deleted_lines(body, caption=True)]
            elif kind == 'heading':
                levels = [f'\\par\\noindent{{\\bfseries {y}}}{shut}' for y in (struck(body), f'\\TCgoing {bare(body)}')]
            else:
                texts = SHOWN[kind](body) if kind in SHOWN else (struck(body), f'{{\\TCgoing {bare(body)}}}')
                levels = [f'{chr(92) + "par " if x.starts or n == 0 else ""}{y}{shut}' for y in texts]
            self.went(x, Piece(at, tuple(levels)))


def opening(kind: str, body: str) -> str:
    """The beginning of the mark of a formula or a command. An address with a percent sign gets the colour alone: in the
    argument of a mark that sign begins a comment."""
    return ('{\\TCgoing ' if kind == 'del' else '{\\color{tcadd}') if has_percent(body) else f'\\TC{kind}box{{'


def struck(body: str) -> str:
    """Deleted text with its marks. A formula or a command stands between two characters that no text has."""
    return ''.join(f'{opening("del", x)}{x[1:-1]}}}' if x[0] == '\ue000' else f'\\TCdel{{{x}}}' for x in re.split('(\ue000[^\ue001]*\ue001)', body) if x)


def bare(body: str) -> str:
    return re.sub('[\ue000\ue001]', '', body)


def deleted_display(source: str) -> tuple[str, str]:
    """A deleted displayed formula without its numbers: as one box, crossed out, and as it was, in colour."""
    shown = re.sub(r'\\(?:label|tag\*?)\s*\{[^}]*\}|\\(?:nonumber|notag)(?![A-Za-z])', '', STAR.sub(r'\\\1{\2*}', without_comments(source)))
    shown = re.sub(r'\n\s*(?=\n)', '', shown)
    box = one_box(shown)
    return f'\\[\\TCblock{{{box}}}\\]' if box and rows(box) <= TALL else shown, shown


FRAME = re.compile(r'\\(?:begin|end)\{frame\}')
SHORT = re.compile(rf'(?:{HEADING.pattern}|\\caption)\s*\[(?P<title>.+)\]\s*\{{$', re.DOTALL)  # the title for the list of contents
FLOAT = re.compile(r'\\(begin|end)\{\w*(?:figure|table|algorithm|listing)\*?\}')
MANY = 8  # changed cells of a table; with more the list gives only their number
LONG = 40  # letters in a cell; with more in the old and the new one, its words are marked


def unlabelled(source: str) -> str:
    return re.sub(r'\\label\s*\{[^{}]*\}', '', without_comments(source))


def in_words(kind: str, body: str) -> str:
    """A deleted part as the list tells it: a table by what its cells print."""
    if kind == 'lines':
        return side_by_side(body[a.start:a.end] for a in read_alone(body) if a.kind in INLINE)
    if kind != 'table':
        return bare(body)
    return side_by_side(body[c.start:c.end] for row in table.grid(body, table.body(body, 0), body.rindex('\\end')) for c in row.cells if c.key)


def deleted_table(source: str) -> tuple[str, str]:
    """A deleted table: crossed out, and in colour only."""
    plain_one = f'\\TColdplain{{{unlabelled(source)}}}'
    return (plain_one if table.BREAKS.match(source) else f'\\TColdtable{{{unlabelled(source)}}}'), plain_one


def deleted_lines(source: str, caption: bool = False) -> tuple[str, str]:
    """A deleted algorithm: crossed out, and in colour only. That of algorithm2e is a float, which stands here and has no
    number; `caption` puts the words of its caption before it."""
    title = ''
    source = unlabelled(source)
    if source.startswith('\\begin{algorithmic}'):
        return f'\\TColdlines{{{source}}}', f'\\TColdfloat{{{source}}}'
    source = re.sub(r'^(\\begin\{\w+)\*?\}(?:\s*\[[^\]]*\])?', r'\1}[H]', re.sub(r'\*\}$', '}', source))
    while (m := re.search(r'\\caption(?![A-Za-z])\s*(?:\[[^\]]*\])?\s*(?=\{)', source)) and (stop := group_end(source, m.end())) > 0:
        title += f'\\par\\noindent{{\\bfseries {source[m.end() + 1:stop - 1]}}}\\par ' if caption else ''
        source = source[:m.start()] + source[stop:]
    return (f'\\TColdfloat{{{title}{source}}} ',) * 2


def as_it_is(mark: str) -> tuple[str]:
    return (mark,)


SHOWN = {'display': deleted_display, 'table': deleted_table, 'lines': deleted_lines, 'picture': as_it_is}


def read_alone(source: str) -> list[Atom]:
    reader = Reader(source)
    reader.read(0, len(source), 0, 'text')
    return [y for x in reader.atoms for y in x.inner or (x,)]


def in_captions(atoms: list[Atom]) -> set[int]:
    out, place = set(), None
    for i, a in enumerate(atoms):
        if a.key.startswith('\\caption'):
            place = a.place
        if place is not None:
            out.add(i)
        if a.key == '}' and a.place == place:
            place = None
    return out


def lost(a: Atom) -> int:
    """What a piece of structure counts when no mark shows it: an environment by its name."""
    if m := SHORT.match(a.key):
        return a.weight or weigh(m['title'])
    return a.weight or (weigh(a.key.split('{')[-1]) if a.key.startswith(('\\begin', '\\item')) else 0)


def opened(raw: str) -> str:
    """A piece of structure as the list shows it, with a sign for the text that follows in its last argument."""
    return raw + {'{': '...}', '[': '...]'}.get(raw[-1], '')


NO_TEXT = re.compile(rf'\\(?:begin|end|item|bibitem|caption)(?![A-Za-z])|{HEADING.pattern}|[&^_#]')


def breaks(pairs: list[tuple[int | None, int | None]], old: list[Atom], new: list[Atom]) -> Iterator[tuple[str, int]]:
    """Where a paragraph was split in two, or two were joined: 'split' or 'join', and the atom of the new version that the sign
    goes before. The text on one side of the break has to be the old one: where both sides changed, their marks show the break.
    Where a formula, a heading or the like came or went, no one can tell to which side the break belongs."""
    def begun(atoms: list[Atom], out_of: list[str], first: int, last: int) -> list[int] | None:
        """The atoms behind `first`, up to `last`, that begin a paragraph, or None if not all between the two is text."""
        found, begins = [], False
        for i in range(first + 1, last + 1):
            a = atoms[i]
            if a.kind not in INLINE and (a.kind != 'struct' or NO_TEXT.match(a.key)):
                return None
            if not out_of[i]:
                begins = begins or a.par or a.key == '\\par'
                if begins and in_line(a):
                    found.append(i)
                    begins = False
        return found

    where = elsewhere(old), elsewhere(new)
    paired = {i: j for i, j in pairs if i is not None and j is not None}
    stayed = {i: j for i, j in paired.items() if old[i].weight and new[j].weight and old[i].kind == new[j].kind in (*INLINE, 'display')}
    its_new = set(stayed.values())
    for (a, b), (i, j) in pairwise((i, j) for i, j in stayed.items() if not where[0][i] and not where[1][j]):
        before, now = (begun(old, where[0], a, i), begun(new, where[1], b, j)) if new[j].kind in INLINE else (None, None)
        if before == [] and now:
            if next(x for x in range(now[-1], j + 1) if new[x].weight and new[x].kind in INLINE) in its_new:
                yield 'split', now[-1]
            elif next(x for x in range(now[0] - 1, b - 1, -1) if new[x].weight) in its_new:
                yield 'split', now[0]
        elif now == [] and before:
            if (y := next(x for x in range(before[-1], i + 1) if old[x].weight and old[x].kind in INLINE)) in stayed:
                yield 'join', next(paired[x] for x in range(before[-1], y + 1) if x in paired)  # with the bracket or the \emph{ that it begins with
            elif (y := next(x for x in range(before[0] - 1, a - 1, -1) if old[x].weight)) in stayed:
                yield 'join', next(x for x in range(stayed[y] + 1, j + 1) if in_line(new[x]) and new[x].start > new[x - 1].end or x == j)


def starts_block(atoms: list[Atom], i: int) -> bool:
    return atoms[i].par or atoms[i].kind in ('display', 'block', 'picture', 'struct')


def in_line(a: Atom) -> bool:
    """Whether an atom stands in the line: a word, a formula, or the beginning of \\emph{...} and the like."""
    return a.kind in INLINE or a.kind == 'struct' and bool(re.fullmatch(r'\\(?!caption)[A-Za-z]+\{', a.key)) and not HEADING.match(a.key)


def places_for_text(new: list[Atom]) -> list[bool]:
    """For each atom, whether a paragraph may be put before it."""
    out, inside = [], ''
    title = next((j for j, a in enumerate(new) if a.key == '\\maketitle'), -1)
    for j, a in enumerate(new):
        out.append(a.flow == 'text' and not inside and not (j <= title and a.place == 0) and not a.key.startswith(('\\bibitem', '\\\\')))
        if a.key.startswith('\\begin{'):
            inside = a.key if a.key[7:].split('}')[0].rstrip('*') in LIST_ENV else ''
        elif a.key.startswith(('\\item', '\\bibitem')):
            inside = ''
    return out


def in_floats(atoms: list[Atom]) -> list[bool]:
    """For each atom, whether it is inside a figure, a table or the like."""
    out, depth = [], 0
    for a in atoms:
        out.append(depth > 0)
        if m := FLOAT.match(a.key):
            depth = max(0, depth + (1 if m[1] == 'begin' else -1))
    return out


OLD_MACROS = '% Macros of the old version, for the deleted text:\n', '% These were the macros of the old version.\n'


def lost_macros(known: Mapping[str, str], undefined: Collection[str], new_text: str, used: str) -> str:
    """The definitions that the deleted text needs. What the new version uses it has, with its own meaning. Of the other commands TeX
    has told which are missing, and it is asked in the marked file for those whose names are signs or other letters."""
    there, out = commands(new_text), ''
    for name, x in needed(used, known).items():
        if name not in there and (name[1:] in undefined or not re.fullmatch('[A-Za-z]+', name[1:])):
            out += f'\\TClost{name}{{{re.sub(r"^\\(?:re|provide)(?:newcommand|command)", r"\\newcommand", x)}}}{{}}\n'
    begin, end = OLD_MACROS
    return f'{begin}\\makeatletter\\def\\TClost#1{{\\@ifundefined{{\\expandafter\\@gobble\\string#1}}}}\\makeatother\n{out}{end}' if out else ''


def without_macros(extra: str) -> str:
    begin, end = OLD_MACROS
    return extra[:extra.index(begin)] + extra[extra.index(end) + len(end):] if begin in extra else extra


WITH_WORDS = re.compile(r'\\TC(?:(?:add|del)(?:box)?|cut|new|cell|block|split|join)(?=\{)|\\TCopen(?= )')
COLOURED = re.compile(r'\\color\{tcadd\}|\\TCgoing ')


def definitions(extra: str = '') -> str:
    """What render() puts before the body."""
    return '\n' + MARKS + extra


def numbered(piece: str, n: int) -> str:
    """The beginning of a mark with its number, by which the marked file tells where it prints. One that begins before a
    displayed formula, and not inside of it, gets none, since the line there is the one above."""
    if m := re.match(r'\\TCbib\{[^{}]*\}\{', piece):
        return f'{m[0]}\\TCat{{{n}}}{piece[m.end():]}'
    m = WITH_WORDS.search(piece) or (None if '\\begingroup' in piece else COLOURED.search(piece))
    if not m:
        return piece
    how = '\\TCat{%d}' if m.re is COLOURED else '{%d}' if m[0] == '\\TCopen' else '%d'
    return piece[:m.end()] + how % n + piece[m.end():]


def render(new_text: str, marks: list[Edit], extra: str = '', places: bool = False) -> str:
    """The marked source; records in each edit the lines it takes there. With every edit out only the definitions are added.
    places: each mark has its number."""
    begin = begin_document(new_text).start(1)
    first = min((e.at for e in marks), default=begin)
    at = next((a for a, b in title_commands(new_text, begin) if first <= b), begin)
    todo = sorted(((p.at, n, k) for n, e in enumerate(marks) if e.shown for k, p in enumerate(e.pieces)), key=lambda t: (t[0], t[0] == marks[t[1]].at, t[1], t[2]))  # what closes comes before what opens
    todo.insert(next((x for x, t in enumerate(todo) if t[0] >= at), len(todo)), (at, -1, 0))
    out: list[str] = []
    last, line, at = 0, 1, 0
    for e in marks:
        e.lines, e.spans = [], []
    done: set[int] = set()
    for pos, n, k in todo:
        piece = definitions(extra) if n < 0 else marks[n].pieces[k].levels[marks[n].level]
        if places and n >= 0 and n not in done and (with_number := numbered(piece, n)) != piece:
            piece = with_number
            done.add(n)
        out += [new_text[last:pos], piece]
        line += new_text.count('\n', last, pos)
        at += pos - last
        if n >= 0:
            marks[n].lines.append((line, line + piece.count('\n')))
            marks[n].spans.append((at, at + len(piece)))
        line += piece.count('\n')
        at += len(piece)
        last = pos
    return ''.join([*out, new_text[last:]])


KEY = re.compile(r'(?:%.*\n|[^\w%\\])*[A-Za-z][\w -]*=\s*')


def keys(new: str, marks: list[Edit]) -> list[Edit]:
    """The marks of a key before its value in braces, as in \\affiliation{city={Bath}}. A command knows a key by its name, so
    only the value can take a mark."""
    def begins(at: int) -> bool:
        return re.sub(r'(?:%.*\n|\s)*\Z', '', new[max(at - 200, 0):at])[-1:] in ('{', ',')

    return [e for e in marks if e.kind == 'add' and KEY.fullmatch(e.come) and new[e.pieces[-1].at:].lstrip().startswith('{')
            and (begins(e.at) or ',' in re.sub('%.*', '', e.come))]


def compare(old_text: str, new_text: str, style: str = 'line', old_aux: str = '', deletions: bool = True, undefined: frozenset[str] = frozenset(),
            redrawn: Callable[[str], bool] = lambda source: False, entries: Collection[str] | None = None, styles: Mapping[str, str] = MappingProxyType({})) -> tuple[list[Edit], list[Missing], str]:
    """The edits, what they leave out, and the definitions that the marks need. Without deletions only what is new is marked.
    redrawn: whether the file that a command for a picture names has changed. entries: the keys of biblatex of which a deleted citation
    needs the old entry. styles: what style files of the author define, which only the old version may have."""
    old_text = same_order(old_text, new_text)
    known = meanings(old_text, styles, undefined)
    (old, _), (new, _) = read(old_text), read(new_text)
    marker = Marker(old_text, new_text, old, new, Names(old_aux, new_text, old_text, undefined - {x[1:] for x in known}, entries), deletions, redrawn, count(1))
    marker.run(pairs := align(old, new))
    marker.paragraphs(pairs)
    macros = lost_macros(known, undefined, new_text, ' '.join(text for e in marker.out for p in e.pieces for text in p.levels if e.gone))
    for e in marker.out:
        e.gone, e.said = marker.names.source(e.gone), e.said and marker.names.source(e.said)
    kinds = {e.kind for e in marker.out}
    unseen = UNSEEN[bool(OWN_COMMENT.search(old_text + new_text))]
    return marker.out, [x for x in marker.missing if (deletions or x.kind == 'add') and not unseen.match(x.text)], for_formulas(style, new_text) + macros + marker.names.definitions() + (BARS if kinds & {'picture', 'split', 'join'} else '') + (PICTURES if 'picture' in kinds else '')

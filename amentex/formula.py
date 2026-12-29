"""Compare two formulas and mark the parts that changed, by insertions into the new one.

parse() reads a formula into units: a nucleus with its scripts, a command with its arguments, a pair \\left \\right or an
environment. changes() pairs the units of the two formulas and goes inside a pair of the same shape.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache

from .reader import SWITCH, past, symbols, trimmed, without_comments

NAME = re.compile(r'\\([A-Za-z@]+)\*?|\\(.)', re.DOTALL)
BLANK = re.compile(r'(?:\s|~|%[^\n]*(?:\n|$))+')
SPACING = re.compile(r'\\(?:[,;:!> ]|(?:quad|qquad|enspace|thinspace|medspace|thickspace|displaystyle|textstyle|scriptstyle|allowbreak|nobreak|relax)(?![A-Za-z])|(?:hspace|vspace|mspace|hskip|mskip|kern|mkern)\*?\s*(?:\{[^{}]*\}|-?[\d.]+\s*[a-z]{2}))')
# What a mark must not enclose, with & and the braces of a group: these stay where they are and are not compared.
FIXED = re.compile(r'\\(?:label\s*\{[^{}]*\}|(?:nonumber|notag|IEEEnonumber|IEEEyesnumber|qedhere|hline|displaybreak|limits|nolimits)(?![A-Za-z])(?:\[[^\]]*\])?)')
DELIMITER = r'\s*(?:\\[A-Za-z]+|\\[{}|]|[()\[\]|./<>])'
BIG = re.compile(r'\\(?:[bB]igg?[lrm]?|not|mathop|mathbin|mathrel)(?![A-Za-z])')
# Commands whose arguments are formulas. An argument of any other command is compared as a whole.
OPEN = {'frac': 2, 'dfrac': 2, 'tfrac': 2, 'cfrac': 2, 'binom': 2, 'dbinom': 2, 'tbinom': 2, 'sqrt': 1, 'overline': 1, 'underline': 1, 'widehat': 1, 'widetilde': 1, 'overbrace': 1, 'underbrace': 1, 'underset': 2, 'overset': 2, 'stackrel': 2, 'boxed': 1, 'substack': 1, 'mathop': 1}
# The accents of LaTeX and its alphabets take one too, with braces or without.
OPEN |= dict.fromkeys('hat check breve acute grave tilde bar vec dot ddot mathring mathbf mathrm mathit mathsf mathtt mathcal mathnormal mathbb mathfrak mathscr boldsymbol bm'.split(), 1)
CLOSED = re.compile(r'(?:text|math|mbox|hbox|operatorname|ref|eqref|cite|color|tag|begin|end|boldsymbol|bm|intertext|shortintertext|phantom|hphantom|vphantom|rule|raisebox)')
LIGHT = set(',.;:()[]|+-')
WHOLE = {'tikzpicture', 'tikzcd', 'picture'}
RELATIONS = {'=', '<', '>', '\\le', '\\leq', '\\ge', '\\geq', '\\in', '\\to', '\\approx', '\\sim', '\\subset', '\\subseteq', '\\equiv', '\\neq', '\\ne', '\\ll', '\\gg', '\\mapsto', '\\rightarrow', '\\coloneqq'}
BREAKS = RELATIONS | {'+', '-', '\\cdot', '\\times', '\\cup', '\\cap', '\\pm', '\\wedge', '\\vee', '\\oplus', '\\otimes', '\\circ', '\\mid'}
SHORT = 40  # letters of a formula without a relation that are printed for its name
RELATES = RELATIONS | {'\\leqslant', '\\geqslant', '\\lesssim', '\\gtrsim', '\\simeq', '\\cong', '\\propto', '\\triangleq', '\\Rightarrow', '\\iff', '\\implies'}  # a line is not broken at the last ones


@dataclass(frozen=True)
class Unit:
    key: str
    start: int
    end: int
    kind: str                   # 'unit'; 'sep' for \\\\; 'tag' for what cannot be marked in the line
    shape: str                  # two units of the same shape are compared part by part
    parts: tuple[Part, ...] = ()
    size: int = 1


@dataclass(frozen=True)
class Part:
    """An argument, a script or an inside. bare: without braces, so that a mark has to bring them."""
    start: int
    end: int
    bare: bool
    units: tuple[Unit, ...]


@dataclass
class Change:
    """The insertions that mark a formula: the text at each position of the new source."""
    pieces: dict[int, str]
    gone: list[str]
    come: list[str]
    cuts: bool = True  # whether to show what was deleted
    steps: list[tuple[str, str]] = field(default_factory=list)  # each change as (deleted, added)

    def put(self, at: int, text: str) -> None:
        if text:
            self.pieces[at] = self.pieces.get(at, '') + text


def closing(s: str, i: int, end: int) -> int:
    """The position after the group or option that opens at i, or -1."""
    shut, depth, j = {'{': '}', '[': ']'}[s[i]], 0, i
    while j < end:
        if s[j] == '\\':
            j += 2
            continue
        depth += {'{': 1, '}': -1}.get(s[j], 0)
        if depth < 0:
            return -1
        if depth == 0 and s[j] == shut and j > i:
            return j + 1
        j += 1
    return -1


def bracket(s: str, i: int, end: int) -> int:
    """The position after the round bracket that opens at i, when both stand in one cell, or -1."""
    depth, j = 0, i
    while j < end:
        if s[j] == '{':
            j = closing(s, j, end)
            if j < 0:
                return -1
            continue
        if s[j] == '\\':
            m = NAME.match(s, j, end)
            if not m or m[1] in ('begin', 'end', 'left', 'right', 'middle', 'label', 'tag') or m[2] == '\\' or BIG.match(s, j, end):
                return -1
            j = m.end()
            continue
        if s[j] in '&%':
            return -1
        depth += {'(': 1, ')': -1}.get(s[j], 0)
        j += 1
        if depth == 0:
            return j
    return -1


def tokens(s: str) -> str:
    return ' '.join(re.findall(r'\\[A-Za-z@]+\*?|\\.|\d+|\S', without_comments(s), re.DOTALL))


@lru_cache(4096)
def parse(s: str, i: int, end: int) -> tuple[Unit, ...]:
    out: list[Unit] = []
    while i < end:
        if m := BLANK.match(s, i, end) or SPACING.match(s, i, end) or FIXED.match(s, i, end):
            i = m.end()
            continue
        if s[i] == '&':  # only places what stands around it
            i += 1
            continue
        if s.startswith('\\\\', i):
            j = past(r'\\\\\*?(?:\s*\[[^\]\n]*\])?', s, i, end)
            out.append(Unit('\\\\', i, j, 'sep', '\\\\', size=0))
            i = j
            continue
        unit = scripts(s, nucleus(s, i, end), end)
        out += unit.parts[0].units if unit.shape == '{}' and not SWITCH.search(s, i + 1, unit.end) else [unit]
        i = unit.end
    return tuple(out)


def whole(s: str, i: int, j: int, kind: str = 'unit') -> Unit:
    key = ' '.join(symbols(without_comments(s[i:j])))
    return Unit(key, i, j, kind, key, size=max(1, len(re.findall(r'\\[A-Za-z]+|[^\W_]', s[i:j])) // (1 if kind == 'tag' else 2)))


def build(shape: str, i: int, j: int, parts: list[Part], own: int = 1) -> Unit:
    return Unit(f"{shape}({'|'.join(' '.join(u.key for u in p.units) for p in parts)})", i, j, 'unit', shape, tuple(parts), own + sum(u.size for p in parts for u in p.units))


def nucleus(s: str, i: int, end: int) -> Unit:
    if s[i] == '{' and (j := closing(s, i, end)) > 0:
        return build('{}', i, j, [Part(i + 1, j - 1, False, parse(s, i + 1, j - 1))], 0)
    if s[i] == '(' and (j := bracket(s, i, end)) > 0:
        return build('()', i, j, [Part(i + 1, j - 1, False, parse(s, i + 1, j - 1))])
    if s[i] != '\\':
        j = past(r'\d+|[\s\S]', s, i, end)
        return Unit(s[i:j], i, j, 'unit', s[i:j])
    m = NAME.match(s, i, end)
    if not m:
        return Unit(s[i], i, i + 1, 'unit', s[i])
    name, j = m[1] or m[2], m.end()
    if name == 'left' and (d := re.compile(DELIMITER).match(s, j, end)):
        depth = 1
        for x in re.compile(rf'\\(left|right)(?![A-Za-z]){DELIMITER}').finditer(s, d.end(), end):
            depth += 1 if x[1] == 'left' else -1
            if depth == 0:
                return build(tokens(s[i:d.end()] + x[0]), i, x.end(), [Part(d.end(), x.start(), False, parse(s, d.end(), x.start()))], 2)
    if name in ('middle', 'right', 'left'):
        d = re.compile(DELIMITER).match(s, j, end)
        return whole(s, i, d.end() if d else j, 'tag')
    if BIG.match(s, i, end) and name != 'mathop' and (d := re.compile(DELIMITER + r'|\s*[=<>]|\s*\\[A-Za-z]+').match(s, j, end)):
        return whole(s, i, d.end())
    if name == 'begin' and (g := re.compile(r'\s*\{([^{}]*)\}').match(s, j, end)):
        depth = 1
        for x in re.compile(rf'\\(begin|end)\s*\{{{re.escape(g[1])}\}}').finditer(s, g.end(), end):
            depth += 1 if x[1] == 'begin' else -1
            if depth == 0:
                if g[1] in WHOLE:
                    return whole(s, i, x.end(), 'tag')
                head = re.compile(r'(?:\[[^\]]*\])?' + (r'\s*\{(?:[^{}]|\{[^{}]*\})*\}' if g[1].rstrip('*') in ('array', 'alignedat', 'tabular', 'subarray') else '')).match(s, g.end(), end)
                a = head.end() if head else g.end()
                return build(tokens(s[i:a]), i, x.end(), [Part(a, x.start(), False, parse(s, a, x.start()))], 0)
    if name in ('tag', 'intertext', 'shortintertext', 'raisetag') or name.startswith('end'):
        g = re.compile(r'\s*(?=\{)').match(s, j, end)
        k = closing(s, g.end(), end) if g else -1
        return whole(s, i, k if k > 0 else j, 'tag')
    groups: list[tuple[int, int]] = []
    k = j
    while True:
        gap = past(r'\s*', s, k, end)
        if gap >= end or s[gap] not in '[{' or s[gap] == '[' and not (name in ('sqrt', 'xrightarrow', 'xleftarrow') or (e := closing(s, gap, end)) > 0 and s[e:e + 1] == '{' and name not in ('in', 'to', 'cdot', 'times', 'colon')):
            break
        if name in OPEN and s[gap] == '{' and sum(s[a] == '{' for a, _ in groups) == OPEN[name]:
            break
        e = closing(s, gap, end)
        if e < 0:
            break
        groups.append((gap, e))
        k = e
    if name in OPEN:
        parts = [Part(a + 1, b - 1, False, parse(s, a + 1, b - 1)) for a, b in groups]
        while sum(s[a] == '{' for a, _ in groups) + sum(p.bare for p in parts) < OPEN[name]:
            gap = past(r'\s*', s, k, end)
            if gap >= end:
                break
            u = argument(s, gap, end)
            parts.append(Part(u.start, u.end, True, (u,)))
            k = u.end
        return whole(s, i, k) if CLOSED.match(name) else build(m[0], i, k, parts)
    if not groups:
        return Unit(m[0], i, j, 'unit', m[0])
    if CLOSED.match(name):
        return whole(s, i, k)
    return build(m[0], i, k, [Part(a + 1, b - 1, False, parse(s, a + 1, b - 1)) for a, b in groups])


def argument(s: str, i: int, end: int) -> Unit:
    """What TeX takes as an argument without braces: one token, or a command with its arguments."""
    return nucleus(s, i, end) if s[i] == '\\' else Unit(s[i], i, i + 1, 'unit', s[i])


def scripts(s: str, unit: Unit, end: int) -> Unit:
    if unit.kind != 'unit':
        return unit
    found: dict[str, Part] = {}
    primes, i = 0, unit.end
    while True:
        j = past(r'(?:\s|\\(?:no)?limits(?![A-Za-z]))*', s, i, end)
        if j < end and s[j] == "'":
            primes, i = primes + 1, j + 1
        elif j + 1 < end and s[j] in '^_' and s[j] not in found:
            k = past(r'\s*', s, j + 1, end)
            if k >= end:
                break
            if s[k] == '{' and (e := closing(s, k, end)) > 0:
                found[s[j]], i = Part(k + 1, e - 1, False, parse(s, k + 1, e - 1)), e
            else:
                u = argument(s, k, end)
                found[s[j]], i = Part(u.start, u.end, True, (u,)), u.end
        else:
            break
    if not found and not primes:
        return unit
    inner = Part(unit.start, unit.end, False, (unit,)) if unit.parts else None
    parts = [*([inner] if inner else []), *(found[c] for c in '_^' if c in found)]
    return build((unit.shape if inner else unit.key) + "'" * primes + ''.join(c for c in '_^' if c in found), unit.start, i, parts, 0 if inner else unit.size)


def size(units: tuple[Unit, ...] | list[Unit]) -> int:
    return sum(u.size for u in units)


class Unmarkable(Exception):
    """The two formulas differ in something that has no mark inside the formula."""


Step = tuple[str, int, int, int, int]


def slide(P: tuple[Unit, ...], Q: tuple[Unit, ...], ops: list[Step]) -> list[Step]:
    """Moves an insertion or a deletion of whole rows, which can often start at several units, to the border of a row."""
    out: list[Step] = []
    for tag, a, b, c, d in ops:
        k = 0
        if tag in ('insert', 'delete', 'replace') and (a == b) != (c == d) and out and out[-1][0] == 'equal':
            U, x, y = (P, a, b) if c == d else (Q, c, d)
            k = border(U, x, y, out[-1][2] - out[-1][1])
        if k:
            _, a0, b0, c0, d0 = out.pop()
            if b0 - k > a0:
                out.append(('equal', a0, b0 - k, c0, d0 - k))
            out += [(tag, a - k, b - k, c - k, d - k), ('equal', b - k, b, d - k, d)]
        else:
            out.append((tag, a, b, c, d))
    return out


def border(U: tuple[Unit, ...], x: int, y: int, most: int) -> int:
    """By how many units U[x:y], if it has a row end, can move back so that it covers whole rows; 0 when it cannot."""
    if not any(u.key == '\\\\' for u in U[x:y]):
        return 0
    for k in range(most + 1):
        if k and U[x - k].key != U[y - k].key:
            return 0
        if U[x - k].key == '\\\\' or U[y - k - 1].key == '\\\\' and (x == k or U[x - k - 1].key == '\\\\'):
            return k
    return 0


def pairs(P: tuple[Unit, ...], Q: tuple[Unit, ...]) -> list[Step]:
    """The opcodes of the pairing, with 'inside' for two units of one shape that differ in a part. Brackets and commas
    between two changes count as changed."""
    ops = SequenceMatcher(None, [u.key for u in P], [u.key for u in Q], autojunk=False).get_opcodes()
    fine: list[Step] = []
    for op, a, b, c, d in ops:
        if op != 'replace':
            fine.append((op, a, b, c, d))
            continue
        x, y = a, c
        for m in SequenceMatcher(None, [u.shape for u in P[a:b]], [u.shape for u in Q[c:d]], autojunk=False).get_matching_blocks():
            for k in range(m.size):
                i, j = a + m.a + k, c + m.b + k
                if P[i].kind == 'unit' and P[i].parts and len(P[i].parts) == len(Q[j].parts) and alike(P[i], Q[j]) >= .4:
                    if (x, y) != (i, j):
                        fine.append(('replace', x, i, y, j))
                    fine.append(('inside', i, i + 1, j, j + 1))
                    x, y = i + 1, j + 1
        if (x, y) != (b, d):
            fine.append(('replace', x, b, y, d))
    out: list[Step] = []
    for n, (tag, a, b, c, d) in enumerate(fine):
        if tag == 'equal' and 0 < n < len(fine) - 1 and {fine[n - 1][0], fine[n + 1][0]}.isdisjoint({'inside'}) and b - a <= 2 and all(u.key in LIGHT for u in P[a:b]):
            tag = 'replace'
        if out and {tag, out[-1][0]}.isdisjoint({'equal', 'inside'}):
            out[-1] = ('replace', out[-1][1], b, out[-1][3], d)
        else:
            out.append((tag, a, b, c, d))
    return slide(P, Q, out)


def common(P: tuple[Unit, ...], Q: tuple[Unit, ...]) -> int:
    total = 0
    for tag, a, b, c, d in pairs(P, Q):
        if tag == 'equal':
            total += size(P[a:b])
        elif tag == 'inside':
            total += P[a].size - sum(size(p.units) for p in P[a].parts) + sum(common(p.units, q.units) for p, q in zip(P[a].parts, Q[c].parts))
    return total


def alike(p: Unit, q: Unit) -> float:
    return 2 * common_of(p, q) / max(1, p.size + q.size)


def common_of(p: Unit, q: Unit) -> int:
    return p.size - sum(size(x.units) for x in p.parts) + sum(common(x.units, y.units) for x, y in zip(p.parts, q.parts))


def unwrap(units: tuple[Unit, ...], start: int, end: int) -> tuple[tuple[Unit, ...], int, int]:
    """A formula that is one environment of rows is compared by its rows."""
    while len(units) == 1 and units[0].kind == 'unit' and re.match(r'\\begin \{ (?:s p l i t|a l i g n e d|g a t h e r e d|a l i g n e d a t|m u l t l i n e d)', units[0].shape) and len(units[0].parts) == 1:
        start, end, units = units[0].parts[0].start, units[0].parts[0].end, units[0].parts[0].units
    return units, start, end


def compare(old: str, new: str, span: tuple[int, int], numbered: bool, inline: bool = False, least: float = .5, wide: int = 70, cuts: bool = True) -> Change | None:
    """The marks inside new[span] that turn old into it, or None when the formula is better replaced as a whole."""
    P, _, _ = unwrap(parse(old, 0, len(old)), 0, len(old))
    full = parse(new, *span)
    Q, a, b = unwrap(full, *span)
    if not P or not Q or 2 * common(P, Q) < least * (size(P) + size(Q)):
        return None
    for way in (sequence, by_rows):
        out = Change({}, [], [], cuts)
        try:
            way(old, new, P, Q, a, b, numbered and Q is full, inline, out, wide)
        except Unmarkable:
            continue
        return out
    return None


def split(units: tuple[Unit, ...]) -> list[tuple[Unit, ...]]:
    out: list[list[Unit]] = [[]]
    for u in units:
        if u.key == '\\\\':
            out.append([])
        else:
            out[-1].append(u)
    return [tuple(row) for row in out]


def by_rows(old: str, new: str, P: tuple[Unit, ...], Q: tuple[Unit, ...], start: int, end: int, numbered: bool, inline: bool, out: Change, wide: int) -> None:
    """Pairs the rows first and compares each pair; for a formula whose changes run across the ends of rows."""
    A, B = split(P), split(Q)
    if len(A) < 2 and len(B) < 2:
        raise Unmarkable
    ends = [u for u in Q if u.key == '\\\\']
    first = [start, *(u.end for u in ends)]
    last = [*(u.start for u in ends), end]
    gain = [[2 * common(p, q) / max(1, size(p) + size(q)) if p and q else 0 for q in B] for p in A]
    best = [[0.0] * (len(B) + 1) for _ in range(len(A) + 1)]
    for x in range(len(A) - 1, -1, -1):
        for y in range(len(B) - 1, -1, -1):
            best[x][y] = max(best[x + 1][y], best[x][y + 1], best[x + 1][y + 1] + gain[x][y] if gain[x][y] >= .4 else 0)
    x = y = 0
    stop = ' \\nonumber' if numbered else ''
    while x < len(A) or y < len(B):
        if x < len(A) and y < len(B) and gain[x][y] >= .4 and best[x][y] == best[x + 1][y + 1] + gain[x][y]:
            sequence(old, new, A[x], B[y], first[y], last[y], False, inline, out, wide)
            x, y = x + 1, y + 1
        elif x < len(A) and (y == len(B) or best[x][y] == best[x + 1][y]):
            if out.cuts and size(A[x]):
                row = cell(old, A[x], A[x][0].start - (len(old[:A[x][0].start]) - len(old[:A[x][0].start].rstrip(' \t\n&'))), A[x][-1].end, out)
                out.put(first[y], f'{row}{stop} \\\\ ') if y < len(B) else out.put(end, f' \\\\ {row}{stop}')
                out.steps.append((' '.join(out.gone[-1:]), ''))
            x += 1
        else:
            if any(u.kind == 'tag' for u in B[y]):
                raise Unmarkable
            for i, j in segments(new, B[y], inline):
                out.put(i, '\\TCnew{')
                out.put(j, '}')
                out.come.append(new[i:j])
                out.steps.append(('', new[i:j]))
            y += 1


def sequence(old: str, new: str, P: tuple[Unit, ...], Q: tuple[Unit, ...], start: int, end: int, numbered: bool, inline: bool, out: Change, wide: int = 10**6) -> None:
    extra: dict[int, int] = {}
    for tag, a, b, c, d in pairs(P, Q):
        if tag == 'equal':
            continue
        if tag == 'inside':
            for p, q in zip(P[a].parts, Q[c].parts):
                if p.units != q.units and any(tag != 'equal' for tag, *_ in pairs(p.units, q.units)):
                    out.put(q.start, '{' if q.bare else '')
                    sequence(old, new, p.units, q.units, q.start, q.end, False, inline, out)
                    out.put(q.end, '}' if q.bare else '')
            continue
        gone, come = P[a:b], Q[c:d]
        had = len(out.gone), len(out.come)
        if any(u.kind == 'tag' for u in (*gone, *come)):
            raise Unmarkable
        if (rows(gone) and any(u.kind == 'unit' for u in come)) or (rows(come) and gone):
            raise Unmarkable
        at = come[0].start if come and come[0].kind == 'unit' else Q[c - 1].end if c else start
        if rows(gone) and not any(u.kind == 'unit' for u in come):
            if out.cuts:
                lines(old, new, P, Q, a, b, c, d, start, end, numbered, out)
        else:
            row = sum(u.key == '\\\\' for u in Q[:c])
            for x, y in segments(old, gone):
                if out.cuts:
                    out.put(at, f'\\TCcut{{{trimmed(old[x:y])}}}')
                    out.gone.append(old[x:y])
                    extra[row] = extra.get(row, 0) + size([u for u in gone if x <= u.start < y])
        for x, y in segments(new, come, inline):
            out.put(x, '\\TCnew{')
            out.put(y, '}')
            out.come.append(new[x:y])
        out.steps.append((' '.join(out.gone[had[0]:]), ' '.join(out.come[had[1]:])))
    row, width = 0, 0
    for u in (*Q, Unit('\\\\', end, end, 'sep', '\\\\', size=0)):
        width += u.size
        if u.key == '\\\\':
            if extra.get(row) and width + extra[row] > wide:
                raise Unmarkable
            row, width = row + 1, 0


def rows(units: tuple[Unit, ...]) -> bool:
    return any(u.key == '\\\\' for u in units) and any(u.kind == 'unit' for u in units)


def segments(s: str, units: tuple[Unit, ...], inline: bool = False) -> list[tuple[int, int]]:
    """The stretches of the units that one mark can enclose: within a cell, without a label, and in the line up to a possible break."""
    out: list[tuple[int, int]] = []
    fresh = True
    for u in units:
        if u.kind != 'unit':
            fresh = True
            continue
        if not fresh and not FIXED.search(s, out[-1][1], u.start) and not re.search(r'[{}]|(?<!\\)&', s[out[-1][1]:u.start]):
            out[-1] = (out[-1][0], u.end)
        else:
            out.append((u.start, u.end))
        fresh = inline and u.key in BREAKS
    return out


def lines(old: str, new: str, P: tuple[Unit, ...], Q: tuple[Unit, ...], a: int, b: int, c: int, d: int, start: int, end: int, numbered: bool, out: Change) -> None:
    """Whole rows that were deleted are put in as rows of their own, without a number."""
    if P[a].key != '\\\\' and a and P[a - 1].key == '\\\\' and P[b - 1].key == '\\\\' and c and Q[c - 1].key == '\\\\':
        a, b, c = a - 1, b - 1, c - 1
    stop = ' \\nonumber' if numbered else ''
    if P[a].key == '\\\\' and (b == len(P) or P[b].key == '\\\\'):
        # From a row end to the next one: new rows after the row that ends at `at`.
        at = next((u.start for u in Q[c:] if u.key == '\\\\'), end)
        if any(u.kind == 'unit' for u in Q[c:] if u.start < at):
            raise Unmarkable
        begins = [u.end for u in P[a:b] if u.key == '\\\\']
        finishes = [*(u.start for u in P[a + 1:b] if u.key == '\\\\'), P[b].start if b < len(P) else P[-1].end]
        out.put(at, ''.join(f' \\\\ {cell(old, P[a:b], x, y, out)}{stop}' for x, y in zip(begins, finishes)))
    elif a == 0 and P[b - 1].key == '\\\\' and c == 0:
        finishes = [u.start for u in P[:b] if u.key == '\\\\']
        begins = [0, *(u.end for u in P[:b - 1] if u.key == '\\\\')]
        out.put(start, ''.join(f'{cell(old, P[:b], x, y, out)}{stop} \\\\ ' for x, y in zip(begins, finishes)))
    else:
        raise Unmarkable


def cell(old: str, units: tuple[Unit, ...], start: int, end: int, out: Change) -> str:
    """The row old[start:end], crossed out cell by cell."""
    text: list[str] = []
    last = start
    for x, y in segments(old, tuple(u for u in units if start <= u.start and u.end <= end and u.kind == 'unit')):
        text += ['&'] * len(re.findall(r'(?<!\\)&', without_comments(old[last:x])))
        text.append(f'\\TCcut{{{trimmed(old[x:y])}}}')
        out.gone.append(old[x:y])
        last = y
    return ''.join(text)


def beginning(s: str, i: int, end: int) -> str:
    """What names a formula that has no number: its left side up to the first relation, or as much of it as is short when it
    has none. Labels and what aligns its rows are no part of it."""
    row = [u for u in split(unwrap(parse(s, i, end), i, end)[0])[0] if not u.key.startswith(('\\tag', '\\raisetag'))]
    inside = 0  # brackets that parse() does not pair

    def joined(units: list[Unit]) -> str:
        return ''.join((' ' if n and units[n - 1].end < x.start else '') + s[x.start:x.end] for n, x in enumerate(units))

    for k, u in enumerate(row):
        inside += (u.key in ('[', '\\{')) - (u.key in (']', '\\}'))
        if u.kind != 'unit':
            return ''
        if k and u.key in RELATES and inside <= 0:
            return joined(row[:k + 1]) + ' \\dots'
    n = sum(u.end - row[0].start <= SHORT for u in row)
    return joined(row[:n]) + (' \\dots' if 0 < n < len(row) else '')


def likeness(old: str, new: str) -> float:
    """The share of two formulas that agrees, from 0 to 1."""
    P, Q = unwrap(parse(old, 0, len(old)), 0, len(old))[0], unwrap(parse(new, 0, len(new)), 0, len(new))[0]
    return 2 * common(P, Q) / max(1, size(P) + size(Q))

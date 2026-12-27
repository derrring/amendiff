"""Checks of a result that do not use the engine's own pairing of the two versions."""
from __future__ import annotations

import re
from collections import Counter
from itertools import pairwise

from .engine import Edit, render
from .marks import MARKS
from .reader import COMMENT, group_end

# What may differ between a formula and its marked form without a mark: the order of scripts, spacing, braces, row ends.
SAME_SYMBOLS = re.compile(r'\\(?:nonumber|notag|limits|nolimits|displaystyle|textstyle|quad|qquad|qedhere)(?![A-Za-z])|\\label\s*\{[^}]*\}|' + COMMENT + r'\n?|\\\\\*?(?:\[[^\]]*\])?|\\(?:begin|end)\{[^}]*\}(?:\{\d+\})?|\\[hv]space\*?\{[^}]*\}|\\[,;:!> \[\]()]|[&{}\s$~]|TCold:')


def as_written(s: str) -> str:
    """Deleted text as the old source had it: without the prefix of old labels, and with the commands that the marked file
    prints by name as commands again."""
    return re.sub(r'\\TCname\{([A-Za-z]+)\}', r'\\\1 ', s.replace('TCold:', ''))


def source_kept(new: str, marks: list[Edit], extra: str) -> bool:
    """With every edit out, the marked file is the new source and the definitions of the marks, byte for byte."""
    levels = [e.level for e in marks]
    for e in marks:
        e.drop()
    bare = render(new, marks, extra)
    for e, level in zip(marks, levels):
        e.level = level
    return bare.replace('\n' + MARKS + extra, '', 1) == new


def undone(e: Edit, new: str) -> bool:
    """Whether a formula marked in parts gives back the old one when the added parts go and the deleted ones stay.

    The symbols are compared, as a bag: both sides are read by the same few patterns and not by the formula parser.
    """
    cuts = [p.at for p in e.pieces]
    between = ['', *(new[a:b] for a, b in pairwise(cuts)), '']
    s = ''.join(x for pair in zip(between, [p.levels[0] for p in e.pieces] + ['']) for x in pair)
    for name, keep in (('TCnew', False), ('TCcut', True)):
        while m := re.search(r'\\' + name + r'\{', s):
            j = group_end(s, m.end() - 1)
            s = s[:m.start()] + ' ' + (s[m.end():j - 1] if keep else '') + ' ' + s[j:]

    def symbols(x: str) -> Counter[str]:
        return Counter(re.findall(r'\\[A-Za-z]+|\\.|\S', SAME_SYMBOLS.sub(' ', x)))

    return symbols(as_written(s)) == symbols(e.before)

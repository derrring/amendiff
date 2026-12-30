"""Checks of a result that do not use the engine's own pairing of the two versions.

Four of them run every time. printed() compares the words of the marked PDF with those of the PDF of the new version, and
unexplained() the words of the two sources, less what is marked or listed. silent() compares the words of the PDFs of the
two versions, since a definition can change what is printed where the text stayed, and references() reads the lists of
references. None of them knows a class or a package, so they report a fault that gives no error and no wrong number,
whatever its cause.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator
from itertools import pairwise
from pathlib import Path

from . import pdf
from .engine import Edit, Missing, render
from .marks import ADDED, DELETED, MARKS, Colour
from .reader import (
    BIBITEM,
    CJK,
    COMMENT,
    DEFINE,
    HIDDEN,
    begin_document,
    end_document,
    group_end,
    title_commands,
    without_comments,
)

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


# The words of a source, read without the engine. What these commands take is not printed where it stands, and neither is
# the text of a definition.
DEFINED = (rf'(?:{DEFINE.pattern})(?![A-Za-z])\*?\s*(?:\\[A-Za-z@]+|\{{[^{{}}]*\}})(?:\s*\[[^\]]*\]|\s*\#\d)*'
           r'(?:\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}){0,2}')
UNSEEN = '|'.join(rf'(?:{"|".join(k for k, n in HIDDEN.items() if n == count)})(?![A-Za-z])\*?\s*(?:\[[^\]]*\])?(?:\s*\{{[^{{}}]*\}}|\s*\\[A-Za-z@]+){{0,{count}}}' for count in (1, 2, 3))
NOT_WORDS = re.compile(r'\\csname[^\\{}]*\\endcsname|\\iffalse[\s\S]*?\\(?:fi|else)(?![A-Za-z])|\\begin\{comment\}[\s\S]*?\\end\{comment\}|'
                       rf'{BIBITEM}|\\(?:{UNSEEN}|{DEFINED})|\\(?:begin|end|includegraphics|textcolor|colorbox)\b\*?(?:\[[^\]]*\])?(?:\([^)]*\))?(?:\{{[^}}]*\}})?|\\[A-Za-z@]+')


def words(s: str) -> Counter[str]:
    """The words of a source, without commands and the names of environments, labels or lengths. {H}amiltonian is one word."""
    s = NOT_WORDS.sub(' ', without_comments(s))
    return Counter(re.findall(r'[A-Za-z]{3,}', re.sub(r'\{([A-Za-z]+)\}(?=[A-Za-z])|(?<=[A-Za-z])\{([A-Za-z]+)\}', r'\1\2', s)))


def compared(s: str) -> str:
    """What the comparison covers: the title commands and the body. The title may stand before \\begin{document} in one
    version and after it in the other."""
    begin = begin_document(s)
    return ' '.join(s[a:b] for a, b in title_commands(s, begin.start(1))) + s[begin.end():end_document(s)]


def unexplained(old: str, new: str, marks: list[Edit], missing: list[Missing]) -> tuple[Counter[str], Counter[str]]:
    """The words of the old source, and those of the new one, that changed and are neither marked nor listed: the words of
    the new source, less the added ones, plus the deleted ones, have to be those of the old source."""
    want, have = words(compared(old)), words(compared(new))
    for e in marks:
        have.subtract(words(e.come))
        have.update(words(as_written(e.gone)))
    for x in missing:
        if x.kind != 'note':
            (have.subtract if x.kind == 'add' else have.update)(words(x.text))
    return +(want - have), +(have - want)


def apart(one: Counter[str], other: Counter[str]) -> tuple[Counter[str], Counter[str]]:
    """The words that only one of two texts has, without those that are only split or joined in another way."""
    first, second = list(one.elements()), list(other.elements())
    for mine, theirs in ((first, second), (second, first)):
        for w in sorted(mine, key=len, reverse=True):
            if len(w) > 2 and (whole := next((x for x in theirs if w in x), None)):
                mine.remove(w)
                theirs.remove(whole)
                theirs += [x for x in whole.split(w, 1) if x]
    return Counter(w for w in first if len(w) > 2), Counter(w for w in second if len(w) > 2)


def running(pages: list[pdf.Page]) -> list[set[int]]:
    """For each page the heights of the glyphs in its running head and foot. The first or last line of a page is one when a
    quarter of the pages have theirs at the same height, and most of these come again on another page, but for their digits."""
    ends: list[list[tuple[int, str, set[int]]]] = []  # of each page: its first and last line, as height, text, heights
    for page in pages:
        shown = [g for g in page.glyphs if g.text.strip() and page.holds(g)]
        ends.append([])
        for end in (max, min) if shown else ():
            edge = end(shown, key=lambda g: g.y)
            line = [g for g in shown if abs(g.y - edge.y) < .7 * edge.size]  # an accent stands higher than its letter
            y = Counter(round(g.y) for g in line).most_common(1)[0][0]
            ends[-1].append((y, re.sub(r'\d', '', ''.join(g.text for g in line if round(g.y) == y)), {round(g.y) for g in line}))
    out: list[set[int]] = [set() for _ in pages]
    for side in (0, 1):
        lines = Counter(e[side][:2] for e in ends if e)
        at, again = Counter[int](), Counter[int]()
        for (y, _), n in lines.items():
            at[y] += n
            again[y] += n if n > 1 else 0
        for heights, e in zip(out, ends):
            if e and 4 * at[e[side][0]] >= len(pages) and 2 * again[e[side][0]] >= at[e[side][0]]:
                heights |= e[side][2]
    return out


Part = tuple[str, bool]  # a run of letters, and whether a hyphen at the end of a line follows it


def parts(pages: list[pdf.Page], skip: Callable[[pdf.Glyph], bool]) -> Iterator[Part]:
    """The runs of letters of a PDF, in the order in which they are set."""
    for page, ends in zip(pages, running(pages)):
        run: list[pdf.Glyph] = []
        shown = [g for g in page.glyphs if round(g.y) not in ends and g.text.strip() and not skip(g)]
        for g, then in zip(shown, [*shown[1:], None]):
            run.append(g)
            if then and then.font == g.font and abs(then.y - g.y) < .05 * g.size and -.3 * g.size < then.x - g.x - g.width < .15 * g.size:
                continue
            found = re.findall(r'[^\W\d_]+|-', ''.join(x.text for x in run))
            breaks = found[-1:] == ['-'] and (then is None or abs(then.y - g.y) > .5 * g.size or then.x < g.x)
            for k, x in enumerate(found):
                if x != '-':
                    yield x, breaks and k == len(found) - 2
            run = []


def no(g: pdf.Glyph) -> bool:
    return False


def in_colour(g: pdf.Glyph, *colours: Colour) -> bool:
    return len(g.colour) == 3 and any(all(abs(a - b / 255) < .01 for a, b in zip(g.colour, c)) for c in colours)


def whole(found: list[Part], known: set[str], most: int = 60) -> Counter[str]:
    """The words, with a broken one joined to the next run of letters that makes a known word of it. Between the two there
    can be a foot, a head, or a float at the top of the page."""
    out: Counter[str] = Counter()
    used: set[int] = set()
    for i, (x, broken) in enumerate(found):
        if i in used:
            continue
        if broken and (j := next((j for j in range(i + 1, min(len(found), i + most)) if j not in used and x + found[j][0] in known), None)):
            used.add(j)
            x += found[j][0]
        out[x] += 1
    return out


def unlike(here: list[Part], there: list[Part], known: set[str], told: set[str]) -> tuple[Counter[str], Counter[str]]:
    """The words that only the first PDF prints, and those that only the second does, without those in `told`. known: words
    that a broken one can be."""
    known = known | {x for x, broken in here + there if not broken}
    joined = [{x + y for (x, broken), (y, _) in pairwise(found) if broken} for found in (here, there)]
    first, second = whole(here, known | joined[1]), whole(there, known | joined[0])
    return apart(*(Counter({x: n for x, n in only.items() if x.lower() not in told}) for only in (first - second, second - first)))


LETTERS = re.compile(r'[^\W\d_]+')


def silent(old: list[pdf.Page], new: list[pdf.Page], marked: list[pdf.Page], sources: list[str], listed: list[str], colours: tuple[Colour, Colour] = (ADDED, DELETED)) -> tuple[Counter[str], Counter[str]]:
    """The words that only the PDF of one version prints, but for those that the marked PDF prints in the colour of a mark,
    and those of the texts in `listed`. Scripts without blanks between words are left out: a changed letter there makes
    another word of the whole passage."""
    known = {x for s in sources for x in LETTERS.findall(s)}
    here, there, coloured = (list(parts(pages, skip)) for pages, skip in ((old, no), (new, no), (marked, lambda g: not in_colour(g, *colours))))
    told = {x.lower() for x in [*whole(coloured, known), *(x for x, _ in coloured), *(x for s in listed for x in LETTERS.findall(s))]}
    return unlike(here, there, known, told | {x.lower() for x, _ in here + there if re.search(f'[{CJK}]', x)})


def references(text: str) -> dict[str, str]:
    """The entries of a list of references, by their keys: from \\bibitem, or from the file that biber writes. What biber
    counts over all entries is left out."""
    out = {}
    for piece in re.split(r'\\(?:bibitem(?![A-Za-z])|entry(?=\{))', without_comments(text))[1:]:
        body = re.split(r'\\end(?:entry(?![A-Za-z])|\{thebibliography\})', piece)[0]
        if m := re.match(r'\s*(?:\[.*?\]\s*)?\{([^{}]*)\}', body, re.DOTALL):
            out[m[1].strip()] = ' '.join(x for x in body[m.end():].split() if not re.match(r'\\(?:strng|true|false)|\\field\{(?:sort|extra|label)', x))
    return out


def cited(d: Path, job: str, text: str) -> dict[str, str]:
    """What biblatex printed for the citations of a run in this folder; {} when it did not, or numbers each list by itself."""
    bbl, log = ((d / f'{job}{x}').read_text(errors='replace', encoding='utf-8') if (d / f'{job}{x}').exists() else '' for x in ('.bbl', '.log'))
    return {} if 'defernumbers' in text else biber_labels(bbl, log)


def biber_labels(bbl: str, log: str) -> dict[str, str]:
    """What biblatex prints for its citations, by their keys: the label of an alphabetic style, or the place in the list for
    a style that builds on the numeric one, where an entry can have a shorthand instead. None where it counts otherwise, as in
    several lists or by authors."""
    found = [(m[1], m[3]) for m in re.finditer(r'\\entry\{([^{}]*)\}\{[^{}]*\}\{([^{}]*)\}([\s\S]*?)\\endentry', bbl) if 'skiplab=true' not in m[2]]
    if bbl.count('\\datalist[entry]') != 1 or '\\inset{' in bbl:
        return {}
    if '\\field{labelalpha}' in bbl:
        more = {key: chr(96 + int(x[1])) if (x := re.search(r'\\field\{extraalpha\}\{(\d+)\}', body)) else '' for key, body in found}
        return {key: m[1] + more[key] for key, body in found if (m := re.search(r'\\field\{labelalpha\}\{([^{}]*)\}', body))}
    if 'File: numeric.bbx' not in log:
        return {}
    short = {key: m[1] for key, body in found if (m := re.search(r'\\field\{shorthand\}\{([^{}]*)\}', body))}
    return short | {key: str(n) for n, key in enumerate((key for key, _ in found if key not in short), 1)}


def printed(clean: list[pdf.Page], marked: list[pdf.Page], deleted: Colour = DELETED) -> tuple[Counter[str], Counter[str], list[int]]:
    """The words that only the PDF of the new version prints, and those that only the marked one does, both without what is
    in the colour of deletions; and the pages of the marked one from which something runs off."""
    gone, come = unlike(list(parts(clean, no)), list(parts(marked, lambda g: in_colour(g, deleted))), set(), set())
    before, now = ([sum(g.text.strip() != '' and not page.holds(g) for g in page.glyphs) for page in pages] for pages in (clean, marked))
    off = [k + 1 for k, n in enumerate(now) if n] if sum(now) > sum(before) else []  # a document can do this by itself
    return gone, come, off


def said(words: Counter[str], most: int = 8) -> str:
    """The most frequent words, with how often each is meant."""
    first = ', '.join(f'{w} ({n})' if n > 1 else w for w, n in words.most_common(most))
    return first + (f' and {len(words) - most} more' if len(words) > most else '')

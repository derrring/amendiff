"""Checks of a result that do not use the engine's own pairing of the two versions.

Four of them run every time. off_page() finds text of the marked PDF that runs off its page, and unexplained() compares the
words of the two sources, less what is marked or listed. silent() compares the words of the PDFs of the two versions, since a
definition can change what is printed where the text stayed, and references() reads the lists of references. None of them
knows a class or a package, so they report a fault that gives no error and no wrong number, whatever its cause. proof.py
reads the marked pages against those of the two versions.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from itertools import pairwise
from pathlib import Path

from . import pdf
from .engine import Edit, Missing, render
from .files import LIMITS, NUMBERS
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
    spelled,
    title_commands,
    without_comments,
)
from .ruler import POINT, TO_POINT
from .tex import wrote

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


LATIN = '[A-Za-z\u00c0-\u024f\u1e00-\u1eff]'  # with its accents


def words(s: str) -> Counter[str]:
    """The words of a source, without commands and the names of environments, labels or lengths. {H}amiltonian is one word."""
    s = NOT_WORDS.sub(' ', spelled(without_comments(s)))
    return Counter(re.findall(rf'{LATIN}{{3,}}', re.sub(rf'\{{({LATIN}+)\}}(?={LATIN})|(?<={LATIN})\{{({LATIN}+)\}}', r'\1\2', s)))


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


LOOSE = 3  # in points, since the last line of a page stands right at the limit


def read_pages(file: Path) -> list[pdf.Page]:
    """The pages of a document. Between which heights the text stands on each, TeX writes into the log."""
    limits = [tuple(int(x) / POINT / TO_POINT for x in m) for m in LIMITS.findall(wrote(file.with_suffix('.log')))]
    found = pdf.read(file)
    return [page._replace(text=(page.box[3] - end - LOOSE, page.box[3] - begin + LOOSE)) for page, (begin, end) in zip(found, limits)] + found[len(limits):]


def running(*versions: Sequence[pdf.Page]) -> set[int]:
    """The heights of heads and feet: they stand outside the text, and on a third of the pages of the versions or more. An index
    in a formula at the end of a page can hang out as well, or a figure that is too high, but not on so many."""
    found = Counter(y for pages in versions for page in pages for y in {round(g.y) for g in page.glyphs if g.text.strip() and page.outside(g)})
    return {y for y, n in found.items() if n > 1 and 3 * n >= sum(map(len, versions))}


Part = tuple[str, bool]  # a run of letters, and whether a hyphen at the end of a line follows it


def parts(pages: list[pdf.Page], skip: Callable[[pdf.Glyph], bool], ends: Collection[int] = ()) -> Iterator[Part]:
    """The runs of letters of a PDF, in the order in which they are set. ends: the heights of heads and feet."""
    for page in pages:
        run: list[pdf.Glyph] = []
        shown = [g for g in page.glyphs if g.text.strip() and not (round(g.y) in ends and page.outside(g)) and not skip(g)]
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


def printed(sources: list[str]) -> set[str]:
    """The words of these sources as a page can have them: a font draws a letter with its accent, or the two apart."""
    return {x for s in sources for x in LETTERS.findall(f'{s} {spelled(s)}')}


def silent(old: list[pdf.Page], new: list[pdf.Page], marked: list[pdf.Page], sources: list[str], listed: list[str], colours: tuple[Colour, Colour] = (ADDED, DELETED)) -> tuple[Counter[str], Counter[str]]:
    """The words that only the PDF of one version prints, but for those that the marked PDF prints in the colour of a mark,
    and those of the texts in `listed`. Scripts without blanks between words are left out: a changed letter there makes
    another word of the whole passage."""
    known = printed(sources)
    ends = running(old, new, marked)
    here, there, coloured = (list(parts(pages, skip, ends)) for pages, skip in ((old, no), (new, no), (marked, lambda g: not in_colour(g, *colours))))
    told = {x.lower() for x in [*whole(coloured, known), *(x for x, _ in coloured), *printed(listed)]}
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
    bbl, log = (wrote(d / f'{job}{x}') for x in ('.bbl', '.log'))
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
    if NUMBERS not in log:
        return {}
    short = {key: m[1] for key, body in found if (m := re.search(r'\\field\{shorthand\}\{([^{}]*)\}', body))}
    return short | {key: str(n) for n, key in enumerate((key for key, _ in found if key not in short), 1)}


def off_page(clean: list[pdf.Page], marked: list[pdf.Page]) -> list[int]:
    """The pages of the marked PDF from which something runs off."""
    before, now = ([sum(g.text.strip() != '' and not page.holds(g) for g in page.glyphs) for page in pages] for pages in (clean, marked))
    return [k + 1 for k, n in enumerate(now) if n] if sum(now) > sum(before) else []  # a document can do this by itself


def said(words: Counter[str], most: int = 8) -> str:
    """The most frequent words, with how often each is meant."""
    first = ', '.join(f'{w} ({n})' if n > 1 else w for w, n in words.most_common(most))
    return first + (f' and {len(words) - most} more' if len(words) > most else '')

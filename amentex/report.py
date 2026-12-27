"""The list of changes: what changed in each paragraph, where, and on which page.

It is collected from the edits themselves. Page numbers come from SyncTeX, so nothing is added to either file for them,
and section numbers from the .aux file of the clean new version.
"""
from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from pathlib import Path

from .engine import CALL, Edit, Missing, Names, blocks
from .reader import (
    COMMENT,
    HEADING,
    HEADINGS,
    INLINE,
    Atom,
    Reader,
    group_end,
    read,
)
from .tex import Error, Tex, labels, pages


def own_lines(text: str, at: list[int]) -> str:
    """The source with a line end in place of the blank before each position, where that prints the same."""
    s = list(text)
    for p in at:
        if p and s[p - 1] == ' ' and not re.search(COMMENT, text[text.rfind('\n', 0, p) + 1:p]) and text[text.rfind('\n', 0, p) + 1:p].strip():
            s[p - 1] = '\n'
    return ''.join(s)


WORD = {'part': 'Part', 'chapter': 'Chapter'}  # what a heading is called in the list; the levels below are sections


def headings(new: list[Atom], text: str, aux: str) -> list[tuple[int, str]]:
    """Where each part, chapter or section begins in the source, and its number, or its title when it has none."""
    levels = HEADINGS[:HEADINGS.index('paragraph')]
    numbers = {x: re.findall(rf'\\contentsline \{{{x}\}}\{{(?:\\numberline \{{([^{{}}]*)\}})?', aux) for x in levels}
    found = [(a, m[1], m[2]) for a in new if a.kind == 'struct' and (m := HEADING.match(a.key)) and m[1] in levels]
    out = []
    for level in levels:
        mine = [a for a, name, star in found if name == level and not star]
        fits = len(mine) == len(numbers[level])
        for a, name, star in found:
            if name == level:
                number = numbers[level][mine.index(a)] if fits and not star else ''
                title = text[a.end:max(a.end, group_end(text, a.end - 1) - 1)]
                out.append((a.start, f'{WORD.get(level, "Section")} {number}' if number else ' '.join(title.split())))
    return sorted(out)


class Quotes:
    """Short extracts of deleted and added text, with the numbers that references had or have."""

    def __init__(self, d: Path, new_text: str) -> None:
        self.known = {kind: Names((d / name).read_text(errors='replace') if (d / name).exists() else '', '').known for kind, name in (('del', 'before.aux'), ('add', 'clean.aux'))}

    def number(self, kind: str, key: str, cite: bool = False) -> str:
        value = self.known[kind].get(f'{"b" if cite else "n"}:{key.strip()}', '')
        first = value[1:group_end(value, 0) - 1] if value.startswith('{') else value
        return first if re.fullmatch(r'[\w.\-]{1,12}', first) else '?'

    def reference(self, kind: str, raw: str) -> str:
        m = CALL.fullmatch(raw)
        if not m:
            return ''
        cite = 'cite' in m[1]
        numbers = ', '.join(self.number(kind, k, cite) for k in m[4].split(','))
        return f'[{numbers}]' if cite else f'({numbers})' if m[2] == 'eq' else numbers

    def formula(self, kind: str, raw: str) -> str:
        found = [n for k in re.findall(r'\\label\{([^}]*)\}', raw) if (n := self.number(kind, k)) != '?']
        return f'formula ({found[0]})' if found else 'formula'

    def text(self, kind: str, source: str, most: int = 9) -> str:
        """The beginning of a passage: its words, its short formulas and its references."""
        reader = Reader(source)
        reader.read(0, len(source), 0, 'arg')
        out = ''
        end, count = -1, 0
        for a in reader.atoms:
            if a.kind not in INLINE and a.kind != 'display':
                continue
            raw = source[a.start:a.end]
            if a.kind == 'display':
                raw = self.formula(kind, raw)
            elif a.kind == 'math':
                raw = raw if len(raw) <= 40 and raw[0] == '$' else 'formula'
            elif a.kind == 'call':
                raw = self.reference(kind, raw.replace('TCold:', ''))
            count += a.start != end
            if count > most:
                return ' '.join(out.split()) + ' ...'
            out += raw if a.start == end else f' {raw}'
            end = a.end
        return ' '.join(out.split())


Entry = tuple[str, str, list[tuple[str, str]], int]
# A bookmark of the list, for hyperref, beside those of the highest headings. The printed contents stay those of the document.
BOOKMARK = '\\ifdefined\\pdfbookmark\\pdfbookmark[-1]{Changes}{TCchanges}\\fi'


def entries(new_text: str, marks: list[Edit], d: Path) -> list[Entry]:
    """One entry for each changed paragraph: where it is, its page in the marked file, what changed, and how much more."""
    new, begin = read(new_text)
    starts = [new[b[0]].start for b in blocks(new)]
    tables = {job: pages(d, job) for job in ('numbered', 'marked')}
    order = {job: sorted(table) for job, table in tables.items()}
    front = next((a.start for a in new if a.key == '\\maketitle'), begin)  # the title block ends here
    numbered = own_lines(new_text, [e.at for e in marks])
    parts = headings(new, new_text, (d / 'clean.aux').read_text(errors='replace'))
    quotes = Quotes(d, new_text)

    def page(job: str, line: int, in_title: bool) -> str:
        """The page of a line of a source. A line without a page of its own was taken as an argument before it was
        set, as a slide of beamer is, or a table inside \\resizebox{...}{!}{...}; it is set where the argument ends, at
        the next line that has a page. What the title block takes gets no page: the class prints it where it likes,
        an address often at the end."""
        table, lines = tables[job], order[job]
        if line in table:
            return str(table[line])
        if in_title or not lines:
            return ''
        return str(table[lines[min(bisect_left(lines, line), len(lines) - 1)]])

    # What was deleted before a paragraph is an entry of its own.
    groups: dict[tuple[int, bool], list[Edit]] = {}
    for e in sorted((e for e in marks if e.shown), key=lambda e: e.at):
        at = e.at
        k = bisect_left(starts, at)
        alone = e.kind == 'del' and k < len(starts) and starts[k] == at
        groups.setdefault((k if alone else bisect_right(starts, at), not alone), []).append(e)
    out: list[Entry] = []
    for group in groups.values():
        at = group[0].at
        k = bisect_left([p for p, _ in parts], at) - 1
        here = page('numbered', numbered.count('\n', 0, at) + 1, at < front)
        where = ', '.join(x for x in (f'p. {here}' if here else 'title' if at < front else '', parts[k][1] if k >= 0 else '') if x)
        items: list[tuple[str, str]] = []
        for e in group:
            if e.kind == 'change':
                items.append(('formula', quotes.formula('add', new_text[e.at:e.pieces[-1].at])))
                for step in dict.fromkeys(e.steps):
                    items += [(kind, f'${" ".join(s.split())}$' if len(s) <= 40 else 'a part') for kind, s in zip(('del', 'add'), step) if s]
            elif q := quotes.text(e.kind, e.gone or e.come):
                items.append((e.kind, q))
        if items:
            there = page('marked', group[0].lines[0][0], at < front)
            out.append((where, there if there != here else '', items[:8], max(0, len(items) - 8)))
    return out


def write_list(found: list[Entry], marks: list[Edit], missing: list[Missing], to: Path, plain: bool = False) -> str:
    """Writes the list as Markdown, and returns it as LaTeX for the end of the marked file; plain: with words only."""
    word = {'del': 'deleted', 'add': 'added'}
    text, tex = ['# Changes', ''], ['\n\\clearpage' + BOOKMARK + '\\par\\noindent{\\large\\bfseries Changes}\\par\\medskip\n{\\small\\raggedright\n']
    for where, page, items, more in found:
        tail = f' (and {more} more)' if more else ''
        said: list[str] = []
        for (kind, q), (before, p) in zip(items, [('', ''), *items]):
            if (before, kind) == ('del', 'add'):
                said[-1] = f'"{p}" changed to "{q}"'
            else:
                said.append(f'{q}:' if kind == 'formula' else f'{word[kind]} "{q}"')
        text.append('- ' + (f'{where}: ' if where else '') + '; '.join(said).replace(':;', ':') + tail)
        if plain:
            items = [(kind, re.sub(r'\\[A-Za-z@]+|[\\{}^_&#%~]', ' ', re.sub(r'\$[^$]*\$', 'formula', q))) for kind, q in items]
            where = re.sub(r'\\[A-Za-z@]+|[\\{}^_&#%~$]', ' ', where)
        shown = ' '.join({'del': '\\TCdel{%s}', 'add': '\\TCadd{%s}', 'formula': '%s'}[kind] % q for kind, q in items)
        place = where + (f' (here p. {page})' if page else '')
        tex.append(f'\\par\\noindent {f"{place}: " if place else ""}{shown}{tail}\n')
    lost = [(x.kind, x.text) for x in missing] + [(k, s) for e in marks if not e.shown for k, s in (('del', e.gone), ('add', e.come)) if s]
    if lost:
        text += ['', '## Not marked in the PDF', ''] + [f'- {word[k]}: `{" ".join(s.split())[:90]}`' for k, s in lost]
        tex.append(f'\\par\\medskip\\noindent Changes that are not marked here: {len(lost)}; they are in the separate list.\n')
    to.write_text('\n'.join(text) + '\n', errors='replace')
    return ''.join(tex) + '\\par}\n'


def finish(tex: Tex, new: str, marks: list[Edit], missing: list[Missing], fixed: dict[str, str]) -> list[Error]:
    """The last runs: the page numbers, the list, and the marked file with the list at its end."""
    d = tex.d
    # The pages of the new version come from one run of it. That run needs the contents of the clean version as well as
    # its references: without them the table of contents is empty, and every page after it has too low a number.
    tex.start('numbered')
    (d / 'numbered.tex').write_text(own_lines(new, [e.at for e in marks]), errors='surrogateescape')
    tex.run('numbered', synctex=True)
    marked = (d / 'marked.tex').read_text(errors='surrogateescape')
    if found := tex.run('marked', synctex=True):
        return found
    listed, before = entries(new, marks, d), labels(d / 'marked.aux')
    end = marked.rfind('\\end{document}')
    if m := re.search(r'\\end\{(CJK\*?)\}\s*(?:\\clearpage\s*)?\Z', marked[:end]):  # after it there are no Chinese characters
        end = m.start()
    for plain in (False, True):
        tail = write_list(listed, marks, missing, d / 'changes.md', plain)
        (d / 'marked.tex').write_text(marked[:end] + tail + marked[end:], errors='surrogateescape')
        found, now = tex.run('marked'), labels(d / 'marked.aux')
        if not found and all(now.get(k) == before.get(k) for k in fixed):
            return tex.run('marked') if (d / 'marked.out').exists() else []  # a bookmark shows in the run after its own
    # The list stays a file of its own when it does not compile here.
    (d / 'marked.tex').write_text(marked, errors='surrogateescape')
    return tex.run('marked')

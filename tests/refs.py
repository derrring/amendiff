"""Bibliographies of biblatex made up for the test: refs.py [documents] [first seed] [style].

Each document is built from a seed: entries of many types, with names, titles and dates of the forms that are met in .bib
files, and a second version in which entries came, went and changed. Nothing says what the marked list has to look like. It is
held against the lists that TeX prints for the two versions alone, by rules that hold for every change:

  new     the marked list without what is marked as deleted has the words of the new list, in their order
  foreign every word that is marked as deleted is one of the old list
  lost    a word that the old list prints, and the marked one does not, is in changes.md
  silent  a word without a mark that the old list does not print is in changes.md
  marks   the marked file has no error, and every entry that changed is marked, be it as a whole
  signs   the same as new, for the signs between the words

The label of an entry is left out: it is that of the new version, as the README tells.

Needs pdflatex and biber.
"""
from __future__ import annotations

import random
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from amendiff import pdf, pipeline
from amendiff.check import in_colour
from amendiff.marks import ADDED, DELETED
from amendiff.tex import BEFORE, CLEAN

Entry = dict[str, str]  # the fields, and the type under ''
STYLES = ('numeric', 'alphabetic', 'authoryear', 'apa', 'ieee', 'authortitle', 'numeric-comp', 'nature', 'mla', 'phys', 'trad-abbrv', 'chem-acs', 'verbose')
BY_STYLE = {'and', 'online', 'available', 'https', 'org', 'visited', 'on'}  # which a style prints with a name, an address or its date, and the list does not tell
OPTIONS = ('', 'giveninits=true', 'maxbibnames=2,minbibnames=1', 'sorting=none', 'doi=false', 'maxbibnames=99,giveninits=true')
HOOKS = ('', '', '', '\\AtEveryBibitem{\\clearfield{month}\\clearfield{number}}', '\\AtEveryBibitem{\\clearlist{location}\\clearfield{note}}', '\\DeclareFieldFormat[article]{title}{#1}')
MARGIN = 56  # of 2 cm, with the numbers of the lines
PAGE = r'''\documentclass{article}
\usepackage[T1]{fontenc}
\usepackage[paperwidth=100cm,paperheight=100cm,margin=2cm]{geometry}
\usepackage[backend=biber,style=%s]{biblatex}
%s
\begin{filecontents}[overwrite]{own.bib}
%s\end{filecontents}
\addbibresource{own.bib}
\pagestyle{empty}
\begin{document}
Text.\nocite{*}
\clearpage
\printbibliography
\end{document}
'''
PLAIN = '''bounds walks graphs steps limits waves shocks fields grids schemes kernels traces norms jumps paths trees flows cells
layers fronts pulses drifts orbits knots sheaves germs folds cusps strata ridges'''.split()
SMALL = 'of in on for with and under between beyond'.split()
FORMS = ('{D}irichlet', '{PDE}s', '{Euler}', '{N}avier--{S}tokes', '{MCMC}', 'H{\\"o}lder', 'Poincar\\\'e', '$L^2$', '$W^{1,p}$', '\\emph{in vivo}', '{\\"O}rsted',
         'R\\&D', '``slow\'\'', 'non-local', '{LaTeX}', 'Émile', '\\textit{E. coli}', "Green's", '1.5', '{$H^1$}', '{\\O}re')
FAMILIES = 'Beck Moore Nash Cole Hill Young Frost Low Dole Gole Hole Kole Zed Adler Birch Crane Drake Egan Finch Grove'.split()
GIVEN = 'Anna Carl Eva Ian Per Max Edith Jean-Pierre Ulf W.~H. J. Ömer Zo\\"e'.split()
WHOLE = ('{World Health Organization}', '{The {ATLAS} Team}', '{IEEE}', 'Plato', 'von der Berg, Anna', 'King, Jr., Martin', 'de la Cruz, Eva', 'M{\\"u}ller, Kurt', '{\\O}stergaard, Per', "O'Neill, Una")
FIELDS = {
    'article': ('journaltitle', 'volume', 'number', 'pages', 'doi', 'eprint', 'note', 'issn', 'series', 'subtitle', 'language', 'url', 'issuetitle'),
    'book': ('publisher', 'location', 'edition', 'series', 'volume', 'editor', 'isbn', 'note', 'subtitle', 'pagetotal', 'translator', 'url', 'addendum'),
    'inproceedings': ('booktitle', 'pages', 'editor', 'eventtitle', 'venue', 'publisher', 'series', 'volume', 'doi', 'organization', 'booktitleaddon'),
    'incollection': ('booktitle', 'editor', 'pages', 'publisher', 'location', 'chapter', 'edition', 'booksubtitle'),
    'thesis': ('type', 'institution', 'location', 'note', 'url', 'pagetotal'),
    'online': ('url', 'urldate', 'note', 'organization', 'titleaddon', 'version'),
    'report': ('type', 'institution', 'number', 'location', 'version', 'doi', 'pubstate'),
    'misc': ('howpublished', 'note', 'eprint', 'url', 'version'),
}


class Library:
    """Two versions of a .bib file."""

    def __init__(self, seed: int, style: str | None = None) -> None:
        self.rng = rng = random.Random(seed)
        self.style = style or STYLES[seed % len(STYLES)]
        self.options, self.hook = rng.choice(OPTIONS), rng.choice(HOOKS)
        self.old: dict[str, Entry] = {}
        self.new: dict[str, Entry] = {}
        for k in range(10):
            entry, act = self.entry(), rng.random()
            if act < .8:
                self.old[f'k{k}'] = entry
            if act >= .2:
                self.new[f'k{k}'] = entry if act < .35 or act >= .8 else self.other(entry)

    def title(self) -> str:
        rng = self.rng
        words = [rng.choice(FORMS) if rng.random() < .3 else rng.choice(SMALL) if k and rng.random() < .25 else rng.choice(PLAIN) for k in range(rng.randint(2, 7))]
        words = [w.capitalize() if w in PLAIN and (not k or rng.random() < .5) else w for k, w in enumerate(words)]
        text = ' '.join(words)
        shape = rng.random()
        return f'{{{text}}}' if shape < .08 else text.replace(' ', ': ', 1) if shape < .16 else f'{text}?' if shape < .2 else text

    def name(self) -> str:
        return self.rng.choice(WHOLE) if self.rng.random() < .25 else f'{self.rng.choice(FAMILIES)}, {self.rng.choice(GIVEN)}'

    def names(self, most: int = 4) -> str:
        return ' and '.join([*dict.fromkeys(self.name() for _ in range(self.rng.randint(1, most))), *['others'] * (self.rng.random() < .06)])

    def date(self) -> str:
        rng = self.rng
        year = rng.randint(1950, 2026)
        return rng.choice((f'{year}', f'{year}', f'{year}-{rng.randint(1, 12):02}', f'{year}-{rng.randint(1, 12):02}-{rng.randint(1, 28):02}', f'{year}/{year + rng.randint(1, 3)}'))

    def value(self, name: str) -> str:
        rng = self.rng
        n = rng.randint(2, 400)
        ways: dict[str, Callable[[], str]] = {
            'author': self.names, 'editor': lambda: self.names(2), 'translator': lambda: self.names(1), 'date': self.date,
            'pages': lambda: rng.choice((f'{n}--{n + 17}', f'{n}', f'e{n}', f'{n}--{n + 3}, {n + 9}')), 'volume': lambda: str(n), 'number': lambda: rng.choice((str(n), f'{n}A')),
            'edition': lambda: rng.choice(('2', '3', 'Revised')), 'doi': lambda: f'10.1000/abc_{n}', 'url': lambda: f'https://example.org/a_{n}', 'urldate': lambda: f'2020-05-{n % 27 + 1:02}',
            'eprint': lambda: f'2001.{n:05}', 'isbn': lambda: f'978-0-00-{n:06}-0', 'issn': lambda: f'0000-{n:04}', 'pagetotal': lambda: str(n), 'chapter': lambda: str(n % 20 + 1),
            'publisher': lambda: rng.choice(('West Press', 'East Press', 'Smith {\\&} Sons', '{North and South}')), 'location': lambda: rng.choice(('Leeds', 'Bath', 'York and Oslo')),
            'language': lambda: rng.choice(('french', 'german')), 'type': lambda: rng.choice(('phdthesis', 'mathesis', 'techreport', 'Draft')), 'version': lambda: f'{n / 10}', 'pubstate': lambda: rng.choice(('inpress', 'submitted')),
        }
        return ways.get(name, self.title)()

    def entry(self) -> Entry:
        rng = self.rng
        kind = rng.choice([*FIELDS, 'article', 'article', 'book'])
        chosen = [name for name in FIELDS[kind] if rng.random() < .5]
        out = {'': kind, **{name: self.value(name) for name in ('author', 'title', 'date', *chosen)}}
        if 'eprint' in out:
            out['eprinttype'] = 'arxiv'
        if rng.random() < .06:
            del out[rng.choice(('author', 'date'))]
        return out

    def other(self, entry: Entry) -> Entry:
        """The entry with one to four of its fields changed as an author changes them."""
        rng, out = self.rng, dict(entry)
        for _ in range(rng.randint(1, 4)):
            name = rng.choice([x for x in out if x not in ('', 'eprinttype')])
            text, act = out[name], rng.random()
            if name in ('author', 'editor') and act < .8:
                people = text.split(' and ')
                k = rng.randrange(len(people))
                one = people[k]
                if act < .2:
                    people.insert(k, self.name())
                elif act < .4 and len(people) > 1:
                    del people[k]
                elif act < .5 and '{' not in one:
                    people[k] = f'{{{" ".join(reversed(one.split(", ")))}}}'  # a name that becomes an organisation
                elif act < .6 and ', ' in one:
                    people[k] = one[:one.rindex(', ') + 3] + '.'
                else:
                    people[k] = self.name()
                out[name] = ' and '.join(dict.fromkeys(people))
            elif act < .1 and name not in ('author', 'title', 'date'):
                del out[name]
            elif act < .2:
                extra = rng.choice([x for x in FIELDS[entry['']] if x != 'eprint'])
                out[extra] = self.value(extra)
            elif ' ' in text and name not in ('publisher', 'location', 'translator', 'author', 'editor', 'pages') and act < .85 and not text.startswith('{'):
                parts = re.findall(r'(?:[^ {}]|\{(?:[^{}]|\{[^{}]*\})*\})+', text)  # a group is not taken apart
                k = rng.randrange(len(parts))
                plain = re.sub(r'[{}]', '', parts[k]) if '\\' not in parts[k] and '$' not in parts[k] else parts[k]
                parts[k:k + 1] = rng.choice(([rng.choice(PLAIN)], [rng.choice(FORMS)], [], [parts[k], rng.choice(PLAIN)], [plain], [plain.capitalize()]))
                out[name] = ' '.join(parts) or self.title()
            else:
                out[name] = self.value(name)
        return out

    def pages(self) -> list[str]:
        style = self.style + f',{self.options}' * bool(self.options)
        return [PAGE % (style, self.hook, ''.join(f'@{x[""]}{{{key},\n' + ''.join(f'  {n} = {{{v}}},\n' for n, v in x.items() if n) + '}\n' for key, x in version.items())) for version in (self.old, self.new)]


def words(glyphs: list[pdf.Glyph]) -> list[str]:
    """What stands between two blanks or in two lines, without the signs around it and the label of an entry. A number is a
    word of its own, since some styles set the label close to the first name."""
    out, last = [''], None
    for g in glyphs:
        if last and (abs(g.y - last.y) > 4 or g.x - last.x - last.width > .12 * g.size or g.x < last.x - 1):
            out.append('')
        out[-1] += g.text
        last = g
    return [x for w in out if not re.fullmatch(r'\[\w+\+?\w*\]', w) for x in re.findall(r'\d+|[^\W\d_]+', w)]


def check(seed: int, style: str | None = None, keep: Path | None = None) -> tuple[list[str], list[str]]:
    """The rules that a document breaks, with what shows it, and what amendiff itself says about the pages."""
    library = Library(seed, style)
    with tempfile.TemporaryDirectory() as t:
        d = keep or Path(t)
        d.mkdir(parents=True, exist_ok=True)
        for name, text in zip(('old.tex', 'new.tex'), library.pages()):
            (d / name).write_text(text, encoding='utf-8')
        r = pipeline.mark(d / 'old.tex', d / 'new.tex', d / 'work', with_list=False)
        listed = (d / 'work' / 'changes.md').read_text(encoding='utf-8').replace('{\\O}', 'Ø')
        listed = re.sub(r'''\{?\\(["'])(\w)\}?''', lambda m: unicodedata.normalize('NFC', m[2] + {'"': '\u0308', "'": '\u0301'}[m[1]]), listed)  # as it prints
        old, new, marked = ([g for p in pdf.read(f)[1:] for g in p.glyphs if g.text.strip() and g.x > MARGIN] for f in (r.tex.d / BEFORE / f'{BEFORE}.pdf', r.tex.d / f'{CLEAN}.pdf', r.tex.d / 'marked.pdf'))
    out = [f'marks: {e}' for e in r.errors[:2]] + [f'marks: {e.entry} has none' for e in r.marks if e.entry and not e.shown]
    if not old or not new:
        raise ValueError('one of the versions prints no list by itself')  # what was made up here is no .bib file
    kept = [g for g in marked if not in_colour(g, DELETED)]
    for rule, (one, two) in (('new', (words(kept), words(new))), ('signs', (''.join(g.text for g in x) for x in (kept, new)))):
        if ''.join(one) != ''.join(two) and not (rule == 'signs' and out and out[-1].startswith('new')):
            at, size, blank = next((k for k, (a, b) in enumerate(zip(one, two)) if a != b), min(len(one), len(two))), *((4, ' ') if rule == 'new' else (25, ''))
            out.append(f'{rule}: "{blank.join(one[max(0, at - size):at + size])}" for "{blank.join(two[max(0, at - size):at + size])}"')
    before, gone = Counter(words(old)), Counter(words([g for g in marked if in_colour(g, DELETED)]))
    stays, told = Counter(words([g for g in marked if not in_colour(g, DELETED, ADDED)])), set(re.findall(r'\d+|[^\W\d_]+', listed.lower())) | {str(k) for k in range(1, 12)} | BY_STYLE  # the numbers can be labels
    for rule, found in (('foreign', set(gone) - set(before)), ('lost', {w for w in before - stays - gone if w.lower() not in told}), ('silent', {w for w in stays - before if w.lower() not in told})):
        if found:
            out.append(f'{rule}: {", ".join(sorted(found))}')
    return out, r.pages


def untold(broken: list[str], said: list[str]) -> list[str]:
    """The broken rules that no message is about: none quotes a word of what shows it, or, for a sign, quotes anything."""
    quoted = ' '.join(x for message in said for x in re.findall(r'"([^"]*)"', message)).lower()
    return [x for x in broken if not (quoted if x.startswith('signs') else {*re.findall(r'\w+', quoted)} & {*re.findall(r'\w+', x.partition(':')[2].lower())})]


if __name__ == '__main__':
    count, first = (int(sys.argv[k]) if len(sys.argv) > k else default for k, default in ((1, 13), (2, random.SystemRandom().randrange(10 ** 6))))
    wanted = sys.argv[3] if len(sys.argv) > 3 else None

    def tell(seed: int) -> bool:
        try:
            found, said = check(seed, wanted)
        except Exception as e:  # noqa: BLE001 - whatever ends a comparison is a finding, and the others go on
            found, said = [f'marks: {type(e).__name__}: {e}'[:300]], []
        print('\n'.join([f'seed {seed} {wanted or STYLES[seed % len(STYLES)]}: {"holds" if not found else ""}', *(f'  {x}' for x in found), *(f'  amendiff says: {x}' for x in said)]), flush=True)
        return not found

    with ThreadPoolExecutor(2) as pool:
        held = list(pool.map(tell, range(first, first + count)))
    print(f'{sum(held)} of {count} documents hold all rules')

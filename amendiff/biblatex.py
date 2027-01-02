"""The references of biblatex. biber writes their fields into the .bbl file, and the style of the document makes the text of them
each time that TeX runs, so there is no text to mark. The marks are put into the fields where the list is printed, and the style
sets them with the rest.

An entry that went stays an entry, under another key, in the .bbl file of the marked document. So the style prints it as it
printed it before, and a deleted citation finds what it cites, with its old number, its old authors and its old year, whatever
command it is made with. The new entries keep their numbers: an old one brings its own.

A field with words, or a number that the style only prints, is marked word by word, and a list of names name by name. A date, an
edition and all else that the style computes with is printed twice by the style itself, with the old value and with the new
one. Of an address only the new form has a colour. The checks of biblatex for numbers do not see the marks.
"""
from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Sequence
from difflib import SequenceMatcher
from itertools import pairwise
from typing import NamedTuple

from . import engine
from .engine import Edit, Piece
from .reader import (
    COMMENT,
    begin_document,
    end_document,
    group_end,
    past,
    without_comments,
)

LIST = re.compile(r'(?s)(\\datalist\[entry\]\{([^{}]*)\}\n)(.*?)(?=[ \t]*\\enddatalist)')
ENTRY = re.compile(r'(?s)[ \t]*\\entry\{([^{}]*)\}\{([^{}]*)\}\{([^{}]*)\}\{([^{}]*)\}\n(.*?)\\endentry\n')
FIELD = re.compile(r'(?m)^[ \t]*\\(field|verb|list|name)\{([^{}]*)\}(?=\{|\n)')
# What biber counts or writes for itself, and what few styles print. A change in any other field is told.
INTERNAL = re.compile(r'(?:sort|extra|langid|crossref|xref|execute).*|label.+|.*(?:hash|hashraw|raw|source|dateera|julian|uncertain|unspecified|approximate|unknown)|related|abstract|annotation|file|gender|options')
WORDS = re.compile(r'(?:main|book|journal|issue|event)?(?:sub)?title(?:addon)?|series|volumes?|number|issue|pages|chapter|part|note|addendum|howpublished|venue|version|eid|pagetotal')
DATE = re.compile(r'(url|orig|event|)(end)?(year|yeardivision|month|day|hour|minute|second|timezone)')
PART = re.compile(r'(\w+)=(\{|\w+)')  # of a name
AUTHORS = re.compile(r'\\strng\{fullhash\}\{([^{}]*)\}')
LABEL = re.compile(r'\\field\{(labelalpha|extra\w+)\}\{([^{}]*)\}')
BIBLIOGRAPHY = re.compile(r'\\printbibliography(?![A-Za-z@])')
OLD, BOTH = 'TCold:', 'TCboth:'  # the keys of the old entry, and of one that has the old and the new names
HIDDEN = 'skipbib=true,skipbiblist=true'  # it can be cited, and the list does not print it

# \TC@counted and \TC@one set each name of a list of both versions with its place, the number of names and the end of its own
# version, so that the style puts the signs between them as it does there. Those of the old version are red. \TC@nobibitem tells where the
# text goes on behind the list. \TCgone begins an entry of the old version and \TCagain one whose authors were those of the entry before
# it, for which a style can print a dash. Of the inner commands of biblatex that the marks change, one that it no longer has is told.
MARKS = r'''\makeatletter
\AtEveryBibitem{}\@for\TC@x:=blx@hook@bibitem,blx@mkbibfootnote,blx@namesetup,blx@listsetup\do{\ifcsname\TC@x\endcsname\else\immediate\write\m@ne{TCMISSING \TC@x}\fi}
\protected\def\TCbib#1{\csgdef{TCbib@\detokenize{#1}}}
\def\TC@bibitem{\immediate\write\m@ne{TCENTRY \thefield{entrykey}}\ifdefined\TC@lasthash\global\let\bbx@lasthash\TC@lasthash\global\let\TC@lasthash\@undefined\fi\csuse{TCalso@\thefield{entrykey}}\csuse{TCbib@\thefield{entrykey}}}
\def\TC@nobibitem{\immediate\write\m@ne{TCENTRY}\ifdefined\AddToHookNext\AddToHookNext{para/begin}{\TCat{-1}}\fi}
\def\TC@numcheck{\let\TCdel\@gobble\let\TCdelbox\@gobble\let\TCadd\@firstofone\let\TCaddbox\@firstofone}
\AtBeginDocument{\csletcs{TC@hook}{blx@hook@bibitem}\gpreto\blx@hook@bibitem{\TC@bibitem}\AtBeginBibliography{\TC@label{labelnumberwidth}\TC@label{labelalphawidth}\aftergroup\TC@nobibitem}\NumCheckSetup{\TC@numcheck}}
\protected\long\def\TCfield#1#2{\def\TC@value{#2}\restorefield{#1}{\TC@value}}
\protected\def\TCplain#1{\color{tc#1}\let\color\TC@nocolor}
\protected\def\TCwhole#1{\TCplain{#1}\TC@names{#1}}
\def\TC@names#1{\letcs\TC@name{TC#1}\@for\TC@x:=family,given,prefix,suffix\do{\edef\TC@now{\noexpand\TC@inname{\TC@x}}\TC@now}}
\def\TC@inname#1{\csletcs{TC@name@#1}{mkbibname#1}\csdef{mkbibname#1}##1{\TC@name{\ifstrequal{#1}{prefix}{\mbox}{}{\csuse{TC@name@#1}{##1}}}}}
\protected\def\TCgone{\ifundef\bbx@lasthash{\gdef\TC@lasthash{}}{\global\let\TC@lasthash\bbx@lasthash\global\undef\bbx@lasthash}\def\TC@numcheck{\let\TCdel\@firstofone\let\TCdelbox\@firstofone}}
\protected\def\TCagain{\TCgone\savefield{fullhash}{\TC@x}\global\let\bbx@lasthash\TC@x}
\protected\def\TCanchor#1{\ifdefined\hypertarget\raisebox{\baselineskip}[\z@][\z@]{\hypertarget{cite.\the\c@refsection @#1}{}}\fi}
\def\TC@format#1#2{\csedef{TC@type@#1}{\thefield{entrytype}}\iffieldformatundef[\csuse{TC@type@#1}]{#1}{\csdef{TC@type@#1}{*}\iffieldformatundef{#1}{\DeclareFieldFormat{#1}{##1}}{}}{}%
\savefieldformat[\csuse{TC@type@#1}]{#1}\edef\TC@now{\noexpand\DeclareFieldFormat[\csuse{TC@type@#1}]{#1}}\TC@now{{\restorefieldformat[\csuse{TC@type@#1}]{#1}#2}}}
\def\TC@inbox#1{\hbox{#1\xdef\TC@spacing{\the\spacefactor}}\spacefactor\TC@spacing\relax}
\protected\def\TCtwice#1#2#3{\TC@format{#1}{\TCdel{\TC@inbox{\entrydata*{#2}{\TC@hold\csuse{TC@hook}\TC@counts#3}}} \TCadd{\TC@inbox{\printtext[#1]{##1}}}}}
\def\TC@label#1{\iffieldformatundef{#1}{}{\savefieldformat{#1}\DeclareFieldFormat{#1}{{\ifcsname TCsign@\thefield{entrykey}\endcsname\color{tc\csname TCsign@\thefield{entrykey}\endcsname}\fi\restorefieldformat{#1}\printtext[#1]{##1}}}}}
\protected\def\TConce#1{\TC@format{#1}{\color{tcadd}\let\color\TC@nocolor\printtext[#1]{##1}}}
\protected\def\TCbothname{\TC@both\savename\restorename}
\protected\def\TCbothlist{\TC@both\savelist\restorelist}
\def\TC@both#1#2#3#4#5#6{\entrydata*{#4}{#1{#3}{\TC@value}}#2{#3}{\TC@value}\csdef{TC@places@#3@\thefield{entrykey}}{\def\TC@which{\ifcase\c@listcount#5\fi}\def\TC@before{#6}}}
\let\TC@namesetup\blx@namesetup
\def\blx@namesetup#1#2#3{\TC@namesetup{#1}{#2}{#3}\TC@counted{#2}{#3}\c@maxnames\c@minnames{name:delim}}
\let\TC@listsetup\blx@listsetup
\def\blx@listsetup#1#2#3{\TC@listsetup{#1}{#2}{#3}\TC@counted{#2}{#3}\c@maxitems\c@minitems{list:delim}}
\def\TC@counted#1#2#3#4#5{\ifcsname TC@places@#2@\thefield{entrykey}\endcsname
\csuse{TC@places@#2@\thefield{entrykey}}\gdef\TC@last{}\edef\TC@stop{\the\c@liststop}%
\edef\TC@before{\c@listtotal\TC@before\c@liststop\ifnum\TC@before>0\ifblank{#1}{\the#3}{#1} \ifblank{#1}{\the#4}{#1}\else\TC@before\fi\relax}%
\c@liststop\maxdimen\let\TC@item\blx@theformat\def\blx@theformat##1{\TC@one{##1}{#5}}\fi}
\def\TC@one#1#2{\begingroup\edef\TC@now{\TC@which}\ifnum\TC@now<\z@
\TC@before\c@listcount-\TC@now\relax\ifnum\c@listcount>\c@liststop\else\xdef\TC@last{\the\c@listcount}\color{tcdel}\relax\TC@item{#1}\fi
\else\c@liststop\TC@stop\c@listcount\TC@now\relax\ifnum\c@listcount>\c@liststop\else
\ifnum\c@listcount=\c@liststart\ifx\TC@last\@empty\else{\TC@before\c@listcount\TC@last\advance\c@listcount\@ne\color{tcdel}\relax\ifnum\c@listcount>\c@liststop\addspace\else\usebibmacro{#2}{}\fi}\fi\fi
\TC@item{#1}\fi\fi\endgroup}
\makeatother
'''


class Field(NamedTuple):
    how: str  # field, verb, list or name
    value: str
    options: str = ''


NONE = Field('', '')


class Item(NamedTuple):
    """One entry of a .bbl file."""
    key: str
    kind: str  # article, book ...
    head: str  # its options
    body: str

    def fields(self) -> dict[str, Field]:
        out = {}
        for m in FIELD.finditer(self.body):
            if INTERNAL.fullmatch(m[2]):
                continue
            args, at = [''], m.end()
            if m[1] == 'verb':
                found = re.match(r'\n[ \t]*\\verb ([^\n]*)', self.body[at:])
                args = [found[1] if found else '']
            while self.body.startswith('{', at) and (end := group_end(self.body, at)) > 0:
                args.append(without_comments(self.body[at + 1:end - 1], join=True).strip())
                at = end
            out[m[2]] = Field(m[1], args[-1], args[-2] if m[1] == 'name' else '')
        return out


def items(bbl: str) -> dict[str, list[Item]] | None:
    """The entries of a file of biber, by the name of the sorted list that they are in. None when it cannot be read, or has sections
    with lists of their own."""
    if '\\datalist[entry]' not in bbl or bbl.count('\\refsection{') > 1:
        return None
    out = {m[2]: [Item(x[1], x[2], x[3], x[5]) for x in ENTRY.finditer(m[3])] for m in LIST.finditer(bbl)}
    return out if sum(map(len, out.values())) == bbl.count('\\entry{') else None


Steps = list[tuple[str, str]]  # what went, and what came for it


def in_words(old: str, new: str, deletions: bool) -> tuple[str, Steps]:
    """A text with its marks, and the changes in it."""
    if not re.search(r'[\\${]', f'{old}{new}'.replace('\\bibrangedash ', '')) and '' in (old, new):
        return f'\\TCadd{{{new}}}' if new else f'\\TCdel{{{old}}}' * deletions, [(old, new)]
    # The words around it keep the two together, however few they share.
    n = len(old.split()) + len(new.split()) + 3
    around = [' '.join(f'{x}{k}' for k in range(n)) for x in ('before', 'behind')]
    one, two = (f'\\documentclass{{article}}\n\\begin{{document}}\n{around[0]} {x} {around[1]}\n\\end{{document}}\n' for x in (old, new))
    marks, missing, _ = engine.compare(one, two, deletions=deletions)
    if any(re.match(r'\\(?:begin|end|par)(?![A-Za-z])', x.text) for x in missing) or any(e.kind in ('split', 'join') or word in f'{e.gone} {e.come}' for e in marks for word in ('before0', 'behind0')):
        return new, [(old, new)]  # as when a list of items came: it is told whole, and has no mark
    text = engine.render(two, marks)
    steps: Steps = []
    for e in marks:
        if e.come and steps and not steps[-1][1] and not e.gone:
            steps[-1] = steps[-1][0], e.come
        else:
            steps.append((e.gone, e.come))
    return text[text.index(around[0]) + len(around[0]):text.rindex(around[1])].strip(), steps


def in_mark(text: str) -> str:
    """The words of a mark for such a style: braces that keep a capital do so only outside of a command. Of the first word the
    whole is kept, since the style makes the first letter that it finds behind them a capital."""
    out, at = '', 0
    while '$' not in text and (start := text.find('{', at)) >= 0 and (end := group_end(text, start)) > 0:
        if start == 0:
            end = past(r'\w*', text, end)
            out = f'\\NoCaseChange{{{text[:end]}}}'
        else:
            out += text[at:start] + '\\NoCaseChange' * (not re.search(r'\\(?:[A-Za-z]+|.)$', text[:start])) + text[start:end]
        at = end
    return out + text[at:]


def in_title(marked: str) -> str:
    """The marks of a title for a style that prints it in lower case. It leaves a word in braces as it is, unless a command stands
    before it or in it; and the first word that stays keeps its capital, although deleted ones stand before it."""
    marked = re.sub(r'^((?:\\TCdel(?:box)?\{[^{}]*\}\s*)+(?:\\TCadd\{)?)(\w+)', r'\1\\NoCaseChange{\2}', marked)
    out, at = '', 0
    while (start := marked.find('{', at)) >= 0 and (end := group_end(marked, start)) > 0:
        out, inside = out + marked[at:start], marked[start + 1:end - 1]
        if m := re.search(r'\\(\w+)$', out):
            inside = in_mark(inside) if m[1] in ('TCadd', 'TCdel') else inside
            out += f'{{\\empty{" " if inside[0] != " " else "{}"}{inside}}}' if m[1] in ('TCadd', 'TCdel') and re.match(r' ?\w', inside) else f'{{{inside}}}'
        else:
            out += '\\NoCaseChange' * ('\\TC' in inside) + f'{{{inside}}}'
        at = end
    return out + marked[at:]


def groups(value: str) -> list[str]:
    """What stands in braces, one after the other."""
    out, at = [], value.find('{')
    while at >= 0 and (end := group_end(value, at)) > 0:
        out.append(value[at + 1:end - 1])
        at = value.find('{', end)
    return out


Name = dict[str, str]  # its parts, such as family and giveni; '' has what biber says of the whole


def names(value: str) -> list[Name]:
    out = []
    for one in groups(value):
        head, body = groups(one)
        name, at = {'': head}, 0
        while m := PART.search(body, at):
            at = group_end(body, m.start(2)) if m[2] == '{' else m.end()
            name[m[1]] = body[m.end():at - 1] if m[2] == '{' else m[2]
        out.append(name)
    return out


def full_name(name: Name) -> str:
    return ' '.join(name[x] for x in ('given', 'prefix', 'family', 'suffix') if x in name)


def as_read(text: str) -> str:
    """For the list: without the blanks that biber writes as commands, and without braces that only keep a capital."""
    text = re.sub(r'\\bibnamedelim[a-di]\s*', ' ', text)
    return text if re.search(r'[\\$]', text) else re.sub('[{}]', '', text)


def authors(fields: dict[str, Field]) -> str:
    """The family names of the first list of names."""
    found = [as_read(n.get('family', '')) for n in names(next((v.value for v in fields.values() if v.how == 'name'), ''))]
    return ', '.join(found) if len(found) < 4 else f'{found[0]} et al.'


def labels(bbl: str) -> dict[str, str]:
    """What the list calls the entries in a style without numbers: their authors and their year."""
    entries = {x.key: x.fields() for found in (items(bbl) or {}).values() for x in found}
    return {key: called for key, x in entries.items() if (called := ' '.join(filter(None, [authors(x), x.get('year', NONE).value])))}


def places(signs: str) -> str:
    """For TeX, what place each has in its own version, below 0 for the old one. = stands in both, + came and - went."""
    return ''.join(f'\\or{"-" * (sign == "-")}{n + 1 - signs[:n].count("+" if sign == "-" else "-")}' for n, sign in enumerate(signs))


def both_names(old: str, new: str, deletions: bool) -> tuple[list[str], str, Steps]:
    """The new names with the old ones among them, the version of each, as for places(), and the changes. Of a name that both have
    in part only the other parts are marked."""
    first, second = names(old), names(new)
    out: list[Name] = []
    signs = ''
    steps: Steps = []

    def one(a: Name, b: Name) -> None:
        name = {}
        for x in dict.fromkeys([*b, *a]):
            if a.get(x) == b.get(x) or not x or x.endswith('un'):  # the last says how much of a part tells the name from others
                name[x] = b.get(x) or a.get(x, '')
            elif marked := ' '.join([f'\\TCdel{{{s}}}' for s in [a.get(x)] if s and deletions] + [f'\\TCadd{{{s}}}' for s in [b.get(x)] if s]):
                name[x] = marked
        out.append(name)
        steps.append((as_read(full_name(a)), as_read(full_name(b))))

    for how, i, j, p, q in SequenceMatcher(None, [full_name(x) for x in first], [full_name(x) for x in second], autojunk=False).get_opcodes():
        if how == 'equal':
            out += second[p:q]
            signs += '=' * (q - p)
        elif j - i == q - p and all(a.get('family') == b.get('family') or a.get('given') == b.get('given') for a, b in zip(first[i:j], second[p:q])):
            for a, b in zip(first[i:j], second[p:q]):
                one(a, b)
            signs += '=' * (q - p)
        else:
            for a in first[i:j] if deletions else []:
                one(a, {})
                signs += '-'
            for b in second[p:q]:
                one({}, b)
                signs += '+'
    written = [f'{{{{{x[""]}}}{{%\n' + ',\n'.join(f'           {k}={{{v}}}' for k, v in x.items() if k) + '}}' for x in out]
    return written, signs, steps


def both_lists(old: str, new: str, deletions: bool) -> tuple[list[str], str, Steps]:
    """The same for a list of publishers, or of places."""
    first, second = groups(old), groups(new)
    pairs = [*zip(first, second), *((x, '') for x in first[len(second):] if deletions), *(('', x) for x in second[len(first):])]
    marked = [(b, []) if a == b else in_words(a, b, deletions) for a, b in pairs]
    return [f'{{{text}}}' for text, _ in marked], ''.join('-' if n >= len(second) else '+' if n >= len(first) else '=' for n in range(len(pairs))), [step for _, steps in marked for step in steps]


def as_field(name: str, marked: str) -> str:
    return f'\\TCfield{{{name}}}{{{in_title(marked) if "title" in name else marked}}}'


class Marks(NamedTuple):
    """How an entry is marked: in its parts, and in simpler ways."""
    full: str
    simple: tuple[str, ...]
    steps: Steps


def repeated(entries: Iterable[Item]) -> set[str]:
    """The keys of the entries that have the authors of the one before them."""
    by = [(x.key, m[1] if (m := AUTHORS.search(x.body)) else '') for x in entries]
    return {key for (_, a), (key, b) in pairwise(by) if a and a == b}


def whole(x: Item, sign: str, again: Collection[str] = ()) -> Marks:
    """An entry that came or went. again: repeated() of the old entries."""
    fields = x.fields()

    def in_mark_of(value: str) -> str:
        text = in_words('', value, True)[0]
        if sign == 'add':
            return text
        if set(re.findall(r'\\TC[A-Za-z]+', text)) <= {'\\TCadd', '\\TCaddbox'}:  # what is quoted as deleted loses its braces, and with them a capital
            return text.replace('\\TCadd', '\\TCdel')
        return in_words(value, '', True)[0]

    marked = ''.join(as_field(name, text) for name, v in fields.items() if v.how == 'field' and WORDS.fullmatch(name)
                     and (text := in_mark_of(v.value)))  # with no text, \TCgone colours it as it is
    said = ', '.join(filter(None, [authors(fields), *(as_read(fields[n].value) for n in ('title', 'year') if n in fields)]))
    begin = ('\\TCagain' if x.key in again else '\\TCgone') * (sign == 'del')
    simple = f'{begin}\\TCwhole{{{sign}}}'  # by its colour, with a line at the names, or by the colour alone
    return Marks(simple + marked, (simple, f'{begin}\\TCplain{{{sign}}}'), [(said, '') if sign == 'del' else ('', said)])


def changed(x: Item, y: Item, deletions: bool) -> tuple[Marks, str]:
    """An entry that both versions have, and the body of the one with the old and the new names."""
    first, second = x.fields(), y.fields()
    full, simple, body, steps, dates = '', '', '', list[tuple[str, str]](), set[str]()

    def again(name: str, printed: str, before: bool) -> None:
        nonlocal full, simple
        full += f'\\TCtwice{{{name}}}{{{OLD + x.key}}}{{{printed}}}' if before and deletions else f'\\TConce{{{name}}}'
        simple += f'\\TConce{{{name}}}'

    for name in dict.fromkeys([*second, *first]):
        a, b = first.get(name, NONE), second.get(name, NONE)
        how, marks = b.how or a.how, (full, simple, body)
        if (a.how, a.value) == (b.how, b.value):  # the end of an open date is there, and empty
            continue
        if date := DATE.fullmatch(name):
            dates.add(date[1])
        elif name in ('language', 'origlanguage'):  # the style has words of its own for it
            steps.append((', '.join(groups(a.value)), ', '.join(groups(b.value))))
        elif how in ('name', 'list'):
            each, signs, found = (both_names if how == 'name' else both_lists)(a.value, b.value, deletions)
            body += f'      \\{how}{{{name}}}{{{len(each)}}}{f"{{{b.options}}}" * (how == "name")}{{%\n' + ''.join(f'        {one}%\n' for one in each) + '      }\n'
            full += f'\\TCboth{how}{{{name}}}{{{BOTH + x.key}}}{{{places(signs)}}}{{{len(groups(a.value))}}}'
            steps += found
        elif how == 'field' and WORDS.fullmatch(name):
            text, found = in_words(a.value, b.value, deletions)
            full += as_field(name, text) if text else ''
            simple += f'\\TCfield{{{name}}}{{{{\\color{{tcadd}}{b.value}}}}}' if b.value else ''
            steps += found
        else:
            steps.append((a.value, b.value) if how == 'field' else (f'\\url{{{a.value}}}' * bool(a.value), f'\\url{{{b.value}}}' * bool(b.value)))
            if b.value:
                again(name, f'\\printfield{{{name}}}', how == 'field' and bool(a.value))
        if not b.how and x.kind != y.kind:  # for another type of entry the style may do without a field that is there
            full, simple, body = marks
    for which in sorted(dates):
        a_date, b_date = ('-'.join(z[n].value and z[n].value.zfill(2) for end in ('', 'end') for part in ('year', 'yeardivision', 'month', 'day') if (n := f'{which}{end}{part}') in z) for z in (first, second))
        steps.append((a_date, b_date))
        if b_date:
            for name in (f'{which}date', *(['labeldate'] if not which else [])):
                again(name, f'\\print{name}', bool(a_date))
    if x.kind != y.kind and not steps:
        steps.append((x.kind, y.kind))
    return Marks(full, (simple,), steps if deletions else [('', b) for _, b in steps if b]), body


class References(NamedTuple):
    marks: list[Edit]
    moved: set[str]  # the keys whose old entry a deleted citation needs, since the new one is gone or prints another label
    old: dict[str, list[Item]]
    new: dict[str, list[Item]]
    both: list[Item]  # with the names of both versions
    numbers: dict[str, str]  # that the old entries had

    def written(self, bbl: str, cited: Collection[str]) -> str:
        """The .bbl file of the marked document: that of the new version with the old entries that it needs."""
        gone = {key for e in self.marks if e.entry and e.shown for key in re.findall(rf'\\TCbib\{{({OLD}[^{{}}]+)\}}', e.pieces[0].levels[e.level])}
        needed = gone | {OLD + key for key in cited} | {key for e in self.marks for key in re.findall(rf'\{{({OLD}[^{{}}]+)\}}', e.pieces[0].levels[0])}

        def entry(x: Item, key: str, options: str = '', body: str = '') -> str:
            return f'    \\entry{{{key}}}{{{x.kind}}}{{{",".join(filter(None, [x.head, options]))}}}{{}}\n{x.body}{body}    \\endentry\n'

        def with_old(m: re.Match[str]) -> str:
            out, waiting, here = m[3], '', {x.key for x in self.new.get(m[2], [])}
            for x in self.old.get(m[2]) or next(iter(self.old.values())):
                if (key := OLD + x.key) in needed:
                    hidden = HIDDEN * (key not in gone)
                    waiting += entry(x, key, f'skiplab=true,{hidden}'.rstrip(','), f'      \\field{{labelnumber}}{{{self.numbers[x.key]}}}\n') if x.key in self.numbers else entry(x, key, hidden)
                if x.key in here:
                    at = out.index(f'\\entry{{{x.key}}}{{')
                    at = out.rfind('\n', 0, at) + 1
                    out, waiting = out[:at] + waiting + out[at:], ''
            return m[1] + out + waiting + ''.join(entry(x, BOTH + x.key, f'skiplab=true,{HIDDEN}') for x in self.both)

        first = bbl.index('\\datalist[entry]')
        here = {x.key for x in next(iter(self.new.values()))}
        again = repeated(next(iter(self.old.values())))
        head = ''.join(f'\\csgdef{{TCbib@{key}}}{{\\TC{"again" if key.removeprefix(OLD) in again else "gone"}\\TCplain{{del}}}}\\csgdef{{TCsign@{key}}}{{del}}\n' for key in sorted(gone))
        beside = {key.removeprefix(OLD) for key in gone}  # the old entry stands before the new one
        head += ''.join(f'\\csgdef{{TCsign@{key}}}{{add}}\n' for key in sorted(here - {x.key for x in next(iter(self.old.values()))} | here & beside))
        head += ''.join(f'\\csgdef{{TCalso@{key}}}{{\\TCanchor{{{OLD}{key}}}}}\n' for key in sorted(here & set(cited)))
        return LIST.sub(with_old, f'{bbl[:first]}{head}{bbl[first:]}')


def lists_at(text: str) -> list[int]:
    """Where the text prints a list of references."""
    found = (m.start() for m in BIBLIOGRAPHY.finditer(text, begin_document(text).end(), end_document(text)))
    return [at for at in found if not re.search(COMMENT, text[text.rfind('\n', 0, at) + 1:at])]


def compare(old_bbl: str, new_bbl: str, text: str, before_now: tuple[dict[str, str], dict[str, str]] = ({}, {}), deletions: bool = True) -> References | None:
    """The changes in the references. text: the new version, which prints them. before_now: the numbers of the old entries and of the
    new ones, when the style counts them. None when one of the two files is not from biber, or has several sections."""
    old, new = items(old_bbl), items(new_bbl)
    if not old or not new:
        return None
    at = next(iter(lists_at(text)), begin_document(text).end())  # a macro can print it, but not before the text begins
    before, after = ({x.key: x for x in next(iter(lists.values()))} for lists in (old, new))
    out: list[Edit] = []
    both: list[Item] = []

    def edit(key: str, marks: Marks, other: Sequence[dict[str, str]] = ()) -> None:
        """other: the simpler ways, if not by the colour alone, each as what is done to an entry of this key."""
        ways = [{key: marks.full}, *(other or [{key: x} for x in marks.simple])]
        come, gone = (' '.join(step[k] for step in marks.steps if step[k]) for k in (1, 0))
        pieces = [Piece(at, tuple(''.join(f'\\TCbib{{{k}}}{{{x}}}%\n' for k, x in way.items()) for way in ways))]
        out.append(Edit('entry', pieces, len(f'{come} {gone}'.split()), come=come, gone=gone, steps=marks.steps, entry=key))

    waiting = [x for x in before.values() if x.key not in after] if deletions else []
    order, again = list(before), repeated(before.values())
    for y in after.values():
        if not (x := before.get(y.key)):
            edit(y.key, whole(y, 'add'))
            continue
        while waiting and order.index(waiting[0].key) < order.index(y.key):
            edit(OLD + waiting[0].key, whole(waiting.pop(0), 'del', again))
        marks, body = changed(x, y, deletions)
        if marks.steps:  # in the simpler ways the old entry stands before the new one
            went, came = whole(x, 'del', again), whole(y, 'add')
            edit(y.key, marks, [{OLD + x.key: a, y.key: b} for a, b in zip((went.full, *went.simple), (came.full, *came.simple))] if deletions else ())
        if body:
            both.append(y._replace(body=body))
    for x in waiting:
        edit(OLD + x.key, whole(x, 'del', again))
    # What a citation prints is the place in the list, or what the entry has: its label, its names, its date.
    first, second = ({k: (numbers.get(k), LABEL.findall(x.body)) for k, x in entries.items()} for entries, numbers in zip((before, after), before_now))
    moved = {k for k in before if first[k] != second.get(k)} | {e.entry for e in out} & before.keys()
    return References(out, moved, old, new, both, before_now[0])

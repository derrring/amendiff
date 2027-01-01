"""Put the files that a document reads in their places, and say from which file and line each place came.

Which file is read where is not guessed from the source: TeX says it, in a run of the document that begins with WATCH.
"""
from __future__ import annotations

import os
import re
from bisect import bisect_right
from collections import deque
from collections.abc import Collection, Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

from .reader import BODY, COMMENT, end_document, group_end, past

# Before the first line of a source: each file that is read writes a line into the log when it begins and when it ends.
# \input without braces is the primitive, of which only the place can be told. At the end biblatex tells whether it numbers
# the references.
# How far from the top of a page its text begins and ends, without the head and the foot.
TELL_LIMITS = (r'\immediate\write-1{TCTEXT \number\dimexpr1in+\voffset+\topmargin+\headheight+\headsep\relax\space'
               r'\number\dimexpr1in+\voffset+\topmargin+\headheight+\headsep+\textheight\relax}')
LIMITS = re.compile(r'(?m)^TCTEXT (-?\d+) (-?\d+)$')
WATCH = (r'\ifdefined\AddToHook\makeatletter'
         r'\AddToHook{file/before}{\immediate\write-1{TCREADS \the\inputlineno\space\ifx\CurrentFilePath\@empty\else\CurrentFilePath/\fi\CurrentFile}}'
         r'\AddToHook{file/after}{\immediate\write-1{TCREADS}}'
         r'\def\input{\@ifnextchar\bgroup\@iinput{\immediate\write-1{TCREADS \the\inputlineno\space}\@@input}}'
         r'\AddToHook{shipout/before}{' + TELL_LIMITS + '}'
         r'\AddToHook{enddocument}{\ifcsname etb@tgl@blx@labelnumber\endcsname\csname etb@tgl@blx@labelnumber\endcsname{\immediate\write-1{TCNUMBERS}}{}\fi}\makeatother\fi ')
NUMBERS = '\nTCNUMBERS\n'
WATCHED = re.compile(r'(?m)^TCREADS(?: (\d+) (.*?))? *$')
COMMAND = re.compile(COMMENT + r'|\\input\s*(?:"([^"\n]+)"|(?<=\s)([^\s{}\\%"]+) ?)|\\([A-Za-z@]+)\*?((?:\s*(?:\[[^\]\n]*\]|\{[^{}\n]*\}))*)')
INPUT = re.compile(COMMENT + r'|\\(?:input|include)\s*(?:\{([^{}\n]*)\}|(?<=\s)([^\s{}\\%"]+))')
# The names of commands that read a file, but not as code. A label often has the name of a file, and is no such command.
READS = re.compile(r'(?!.*(?:listing|verb|minted|code)).*(?:input|include|import|file)', re.IGNORECASE)
PAGES = re.compile(r'(?:sub)?(?:file)?include(?:from)?')  # and of those that begin a page before it and after it
ARGUMENT = re.compile(COMMENT + r'|\\[A-Za-z@]+\*?\s*(?:\[[^\]]*\]\s*)*\{\s*([^{}]*?)\s*\}')
WORD = re.compile(r'(?<!\\)(?:\\\\)*\\[A-Za-z@]+$')  # a command, which the first letter of a file would lengthen
LATEX = ('input', 'include', 'InputIfFileExists', 'bibliography')
# A macro of the document whose definition reads a file: its name, how many arguments it has, and where its text begins.
MACRO = re.compile(COMMENT + r'|\\(?:(?:re|provide)?newcommand|providecommand)\*?\s*\{?\\([A-Za-z@]+)\}?\s*(?:\[(\d)\])?\s*(?=\{)|\\def\s*\\([A-Za-z@]+)((?:#\d)*)(?=\{)')
BLANK = r'(?:\s|%[^\n]*\n)*'
ALONE = re.compile(BLANK + r'\\(?:documentclass|begin\s*\{document\})')
# What ends the reading of a file at the end of its line, but not in a test, such as one that lets a file be read only once.
END = re.compile(r'(?m)^((?:[^%\\\n]|\\.)*?)\\endinput(?=[\s%]|\Z)(?!' + BLANK + r'\\(?:fi|else|or)(?![A-Za-z@]))(.*)\n?')
# Around a file that a command of a package reads: a group, and where TeX and \includegraphics look for what it names.
FOLDER = (r'\begingroup\expandafter\def\csname input@path\endcsname{{%s/}}\expandafter\let\csname Ginput@path\expandafter\endcsname\csname input@path\endcsname' + '\n', '\\endgroup ')


class Read(NamedTuple):
    """A file that TeX read: the line of the command, the name of the file, and what that one read. Without a name it is
    \\input without braces, and what that file read comes after it."""
    line: int
    name: str
    inner: list[Read]


class Piece(NamedTuple):
    text: str
    file: Path
    line: int


class Flat(NamedTuple):
    """A source with the files it reads in their places."""
    text: str
    origins: list[tuple[int, Path, int]]  # where a piece begins, and the file and the line of that place
    folder: Path

    def place(self, at: int) -> str:
        """The file and the line of a place, as in ch/two.tex:12, but none in the .bbl file, which a program writes."""
        start, file, line = self.origins[max(bisect_right(self.origins, at, key=lambda o: o[0]) - 1, 0)]
        return '' if file.suffix == '.bbl' else f'{Path(os.path.relpath(file, self.folder)).as_posix()}:{line + self.text.count(chr(10), start, at)}'

    @property
    def files(self) -> set[Path]:
        return {file for _, file, _ in self.origins}

    @property
    def several(self) -> bool:
        return sum(x.suffix != '.bbl' for x in self.files) > 1


def source(file: Path) -> str:
    return file.read_text(errors='surrogateescape', encoding='utf-8').removeprefix('\ufeff')


def guess(file: Path, folders: Sequence[Path], above: frozenset[Path] = frozenset()) -> tuple[list[Read], set[Path]]:
    """What a source reads as far as \\input and \\include in it tell, for what has to be known before TeX runs, and for a
    document at which TeX stops."""
    seen: list[Read] = []
    files: set[Path] = set()
    text, above = source(file), above | {file.resolve()}
    for m in INPUT.finditer(text):
        name = (m[1] or m[2] or '').strip('" ')
        found = next((x.resolve() for y in folders for x in (y / f'{name}.tex', y / name) if name and os.path.isfile(x)), None)
        if found and found not in above:
            inner, more = guess(found, folders, above)
            line = text.count('\n', 0, m.end()) + 1
            seen += [Read(line, name, inner)] if m[1] else [Read(line, '', []), *inner]
            files |= {found} | more
    return seen, files


def rough(main: Path) -> str:
    return flatten(main, *guess(main, [main.parent])).text


def reads(log: str) -> list[Read]:
    """The files that a run read which began with WATCH, from its log."""
    top: list[Read] = []
    open_files = [top]
    for m in WATCHED.finditer(log):
        if m[1]:
            open_files[-1].append(read := Read(int(m[1]), m[2], []))
            if m[2]:
                open_files.append(read.inner)
        elif len(open_files) > 1:
            open_files.pop()
    return top


def flatten(main: Path, seen: list[Read], files: Collection[Path], every: bool = True, own: bool = False) -> Flat:
    """A source with those of `files` in their places that TeX was seen to read and that a command in the text names.
    every: the commands of packages too, such as \\subfile, and not only those of LaTeX. own: a file that one of these reads
    stands in a group, and what it names is looked for in its folder."""
    main = main.resolve()
    out, origins, at = [], [], 0
    for piece in Join(main.parent, files, every, own).pieces(source(main), main, 1, deque(seen)):
        if piece.text:
            origins.append((at, piece.file, piece.line))
            out.append(piece.text)
            at += len(piece.text)
    return Flat(''.join(out), origins, main.parent)


class Call(NamedTuple):
    """A command that reads a file. text: what stands in its place before the file, or instead of it for a macro."""
    start: int
    end: int
    name: str
    text: str
    file: Path | None


class Join:
    def __init__(self, home: Path, files: Collection[Path], every: bool, own: bool) -> None:
        self.home, self.known, self.every, self.own = home, files, every, own
        self.macros: dict[str, tuple[int, str]] = {}

    def pieces(self, text: str, file: Path, line: int, seen: deque[Read], shared: bool = False, exact: bool = True, ends_line: bool = True) -> Iterator[Piece]:
        """The pieces of a text that begins at a line of a file. seen: what TeX read from there on; when it is shared, the
        rest from the first one that the text does not name belongs to the text around this one. Not exact: the text of a
        macro, all of which is read at the line of the call, and whose end is the end of a line only with ends_line."""
        for m in MACRO.finditer(text):
            name, inside = m[1] or m[3], text[m.end() + 1:group_end(text, m.end()) - 1]
            if name and '\\' in inside and re.search('input|include|import|file', inside) and not re.search(rf'\\{name}(?![A-Za-z@])', inside):
                self.macros[name] = int(m[2] or 0) if m[1] else len(m[4]) // 2, inside
        lines = [0, *(m.end() for m in re.finditer('\n', text)), len(text) + 1]
        at = 0
        while seen:
            read = seen[0]
            if read.name and not find(read.name, self.known, self.home):
                seen.popleft()
                continue
            k = min(max(read.line - line, 0), len(lines) - 2)
            call = self.call(text, at, read, (lines[k], lines[k + 1]) if exact else (0, len(text) + 1))
            if not call:
                if shared:
                    break
                seen.popleft()
                continue
            passed = text[at:call.start]
            yield Piece(passed + ' ' * bool(WORD.search(passed)), file, line + text.count('\n', 0, at))
            here, at = line + text.count('\n', 0, call.start), call.end
            closes = ends_line and not text[at:].strip(' \t') or bool(re.match(r'[ \t]*\n', text[at:]))
            if not call.file:
                yield from self.pieces(call.text, file, here, seen, shared=True, exact=False, ends_line=closes)
                if WORD.search(call.text) and text[at:at + 1].isspace():  # the blank would only end the name of the command
                    yield Piece('{}', file, here)
                continue
            seen.popleft()
            inside, first = body(call.file)
            before, after = ('\\clearpage{}\n', '\n\\clearpage{}') if PAGES.fullmatch(call.name) else ('', '')
            if self.own and call.name not in LATEX:
                before += FOLDER[0] % Path(os.path.relpath(call.file.parent, self.home)).as_posix()
                after = FOLDER[1] + after
            elif closes:  # the end of a file ends a line, and so does what follows the command
                inside = inside.removesuffix('\n')
            yield Piece(call.text + before, file, here)
            yield from self.pieces(inside, call.file, first, deque(read.inner) if read.name else seen, shared=not read.name)
            yield Piece(after, file, here)
        yield Piece(text[at:], file, line + text.count('\n', 0, at))

    def call(self, text: str, at: int, read: Read, line: tuple[int, int]) -> Call | None:
        """The command after a place that read a file: one at the line that TeX named; else one before it, since what a
        package takes as a whole, such as the rows of a tabularx, is read at its end."""
        file, earlier = find(read.name, self.known, self.home), None
        for m in COMMAND.finditer(text, at, line[1]):
            if name := m[1] or m[2]:
                if not read.name and m.end() > line[0] and (found := find(name, self.known, self.home)):
                    return Call(m.start(), m.end(), 'input', '', found)
                continue
            if not m[3]:
                continue
            args = re.findall(r'\{\s*([^{}\n]*?)\s*\}', m[4])
            if m[3] in self.macros:
                count, inside = self.macros[m[3]]
                if len(args) >= count and m.end() > line[0]:
                    for k, arg in enumerate(args[:count], 1):
                        inside = inside.replace(f'#{k}', arg)
                    if self.call(inside, 0, read, (0, len(inside) + 1)):
                        return Call(m.start(), m.end() - len(m[4]) + ends(m[4], count), m[3], inside, None)
                continue
            if not file or m[3] == 'bibliography' and file.suffix != '.bbl' or m[3] not in LATEX and not (self.every and file.suffix == '.tex' and READS.match(m[3])):
                continue
            count = min(len(args), 1) if m[3] == 'bibliography' else next((n for n in range(1, len(args) + 1) if names(args[n - 1], file) or names(''.join(args[:n]), file)), 0)
            if not count:
                continue
            before, end = '', m.end() - len(m[4]) + ends(m[4], count)
            if m[3] == 'InputIfFileExists':
                for k in range(2):
                    start = past(BLANK, text, end)
                    end = group_end(text, start) if text.startswith('{', start) else end
                    before = text[start + 1:end - 1] if k == 0 else before
            if end > line[0]:
                return Call(m.start(), end, m[3], before, file)
            earlier = earlier or Call(m.start(), end, m[3], before, file)
        return earlier

def find(name: str, files: Collection[Path], home: Path) -> Path | None:
    """The one of the files that TeX names so; it may have been found in another folder than that of the main file."""
    for x in (home / name, home / f'{name}.tex'):
        if (x := x.resolve()) in files:
            return x
    found = [x for x in files if names(name, x)] if name else []
    return found[0] if len(found) == 1 else None


def every_file(seen: Collection[Read], files: Collection[Path], home: Path) -> set[Path]:
    """Those of the files that TeX read by a name."""
    here = {x for read in seen if (x := find(read.name, files, home))}
    return here.union(*(every_file(read.inner, files, home) for read in seen))


def ends(args: str, count: int) -> int:
    """Where the arguments in braces end of which there are so many."""
    return [0, *(m.end() for m in re.finditer(r'\{[^{}]*\}', args))][count]


def names(arg: str, file: Path) -> bool:
    """Whether an argument can be the name of a file, with or without its ending and its folder, which a macro may give."""
    name = re.sub(r'^(?:\\[A-Za-z@]+)?(?:\.{0,2}/)+', '', arg.replace('\\space ', ' ').strip('" '))
    return bool(name) and f'/{file.as_posix()}'.endswith((f'/{name}', f'/{name}{file.suffix}'))


def shown(text: str, file: Path) -> int:
    """Where the body of a source names the file of a picture first; -1 when it does not, since a macro or a class does."""
    begin = m.end() if (m := BODY.search(text)) else 0
    return next((m.start() for m in ARGUMENT.finditer(text, begin) if m[1] and names(m[1], file)), -1)


def body(file: Path) -> tuple[str, int]:
    """What a file gives to the document that reads it, and the line where that begins: of one that can also stand alone,
    only its body."""
    text, first = source(file), 1
    if m := END.search(text):
        text = text[:m.start()] + m[1] + m[2]
    if ALONE.match(text) and '\\end{document}' in text and (begin := BODY.search(text)):
        start = past(r'(?:[ \t]*\n)?', text, begin.end())
        first += text.count('\n', 0, start)
        text = text[start:end_document(text)]
    return text if text.endswith('\n') or not text else text + '\n', first

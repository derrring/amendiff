"""Make the marked file compile, with the labelled numbers of the clean new version, by lowering edits.

Lowering an edit takes a mark away or makes it simpler, and never touches the new source. A round compiles the file. What
is wrong with it is a Fault: an error, or a label with another number than in the clean version. A round takes one of
these steps:

1. For an error, the file is run to its end, and every edit that stands around an error goes one level down, together
   with the edit at the first error. Many edits can fail at once, be it for one cause or for several.
2. For a wrong number, the last deletion before the label goes out.
3. For a fault that stays at its place, and for an error in another file, such as the table of contents, the edits are
   sifted: those next before the place go out, more and more of them until the fault is gone, and come back by
   halves. One that brings the fault comes back at the first level that does not.
4. A displayed formula that its marked parts make wider than the line is marked as a whole.
5. When all of this is in order, the pages are read, and the marks where they differ from those of the two versions go down (pages.py).

When the rounds are used up, all edits are sifted against any fault. With every edit out the file is the new source and
the definitions of the marks, so what Repair leaves compiles whenever those definitions do. Those that the old version made go out
when they do not.
"""
from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from .biblatex import OLD
from .engine import FULL, WHOLE, Edit, Piece, definitions, render, without_macros
from .pages import Pages, Step, halve
from .proof import Proof
from .reader import begin_document, end_document
from .tex import CLEAN, MARKED, Error, Numbers, Tex, labels, overfull, steady

ROUNDS = 60
BOX = '\\TCaddbox{'


def blame(marks: list[Edit], error: Error, text: str = '', near: bool = True) -> Edit | None:
    """The edit at an error in the marked source `text`.

    Where the place of the error is known: the smallest edit around it, else the last one that ends before it. Where it is
    not: the last edit that begins at or before the line. Without near: only an edit around the place.
    """
    _, line, _, before = error
    live = [e for e in marks if e.shown and e.lines and e.lines[0][0] <= line]
    rows = text.split('\n')
    tail = before[-30:]
    if tail and 0 < line <= len(rows) and rows[line - 1].count(tail) == 1:
        place = sum(len(x) + 1 for x in rows[:line - 1]) + rows[line - 1].index(tail) + len(tail)
        around = [e for e in live if e.spans[0][0] < place <= e.spans[-1][1]]
        if around:
            return min(around, key=lambda e: e.spans[-1][1] - e.spans[0][0])
        if near and (earlier := [e for e in live if e.spans[-1][1] < place]):
            return max(earlier, key=lambda e: e.spans[-1][1])
    return max(live, key=lambda e: e.lines[0][0], default=None) if near else None


def too_wide(d: Path, new: str, marks: list[Edit]) -> list[Edit]:
    """The displayed formulas that the parts put into them make wider than the line, when they are not so without marks."""
    clean, marked = overfull(d / f'{CLEAN}.log'), overfull(d / f'{MARKED}.log')

    def most(table: list[tuple[int, int, float]], a: int, b: int) -> float:
        return max((x for p, q, x in table if p <= b and q >= a), default=0)

    out = []
    for e in marks:
        if e.kind == 'change' and e.level == FULL and not e.before.startswith(('\\(',)) and (e.before[0] != '$' or e.before.startswith('$$')):
            a, b = (new.count('\n', 0, e.pieces[k].at) + 1 for k in (0, -1))
            if most(marked, e.lines[0][0], e.lines[-1][1]) > most(clean, a, b) + 3:
                out.append(e)
    return out


class Fault(NamedTuple):
    """What is wrong with a marked file: its first error, or else the first label with a wrong number."""
    error: Error | None
    text: str           # the message, or the label
    line: int           # of the marked file for an error, of the new source for a label
    place: int | None   # the end of that line in the new source, when it has one there
    early: bool         # the first of the two runs shows it


class Repair:
    """The repair of one marked file in the folder of `tex`. run() leaves marked.tex as the levels of the edits say."""

    def __init__(self, tex: Tex, new: str, marks: list[Edit], extra: str, numbers: Numbers, tell: Callable[[str], None] = lambda what: None, more: bool = False,
                 proof: Proof | None = None, references: Callable[[], str] | None = None) -> None:
        self.tex, self.d, self.new, self.marks, self.extra, self.numbers = tex, tex.d, new, marks, extra, numbers
        self.rounds = 0
        self.tell = tell
        self.more = more  # a list will follow on a page of its own, so the text ends here as it will then
        self.log: list[Step] = []
        self.written = ''  # the marked source of the last trial
        self.levels: list[int] = []  # and the levels of the marks in it
        self.last: Fault | None = None
        self.in_list = 0  # how often an error was among the references
        self.pages = Pages(proof, self.d, marks, self.log) if proof else None
        self.references = references  # what the marked file reads as its .bbl file, with the levels as they are
        self.runs = 0  # of the last trial, when it had no fault and left its PDF, with the places of the lines

    def run(self) -> None:
        for n in range(1, ROUNDS + 1):
            self.rounds = n
            if n > 1:
                self.tell(f'compiling it again, with {len(self.live())} marks')
            fault = self.fault(last=True)
            if self.unbox() or n == 1 and fault and fault.error and self.spares_macros(fault):
                continue
            if fault and self.live():
                self.act(fault)
            elif not fault and (wide := too_wide(self.d, self.new, self.marks)):
                self.log.append(('width', len(wide), 'formulas marked as a whole'))
                for e in wide:
                    e.level = WHOLE
            elif not fault and self.pages and (self.pages.lower(lambda: not self.fault(last=True)) or self.levels != [e.level for e in self.marks]):
                pass  # the file is not that of the levels when the pages changed them, or tried others last
            else:
                self.runs = 0 if fault else self.runs
                return
        if self.fault():
            self.sift()
        if self.fault(last=True):
            self.runs = 0  # there is no PDF
        elif self.pages:
            self.pages.read()

    def spares_macros(self, fault: Fault) -> bool:
        """Takes the macros of the old version out when TeX has an error in them alone. The marks that need them go down then. An
        error in the text is not theirs, since each of them that fails does so before it."""
        begin = begin_document(self.new).end()
        in_text = fault.error and fault.error[0].endswith('.bbl') or fault.place is not None and fault.place > self.new.find('\n', begin) >= 0
        if in_text or (without := without_macros(self.extra)) == self.extra:
            return False
        written, before = self.written, [(e.level, e.lines, e.spans) for e in self.marks]
        for e in self.marks:
            e.drop()
        if broken := self.fault(begin):
            self.extra = without
            self.log.append(('macros', broken.line, broken.text[:90]))
        self.written = written  # with the places of the marks, by which the fault before this trial is told
        for e, (level, lines, spans) in zip(self.marks, before):
            e.level, e.lines, e.spans = level, lines, spans
        return broken is not None

    def unbox(self) -> bool:
        """Takes the box from each added command that printed nothing, as a setting, whose effect ended with the box."""
        def plain(source: str) -> str:
            return re.sub(r'[\s#]', '', source)

        empty = {plain(x) for x in re.findall(r'(?m)^TCEMPTY (.*)$', (self.d / f'{MARKED}.log').read_text(errors='replace', encoding='utf-8'))}
        found = 0
        for e in self.marks if empty else ():
            for k in range(len(e.pieces) - 1):
                begin, end = e.pieces[k:k + 2]
                if e.level == FULL and begin.levels[FULL].endswith(BOX) and end.levels[FULL][:1] == '}' and plain(self.new[begin.at:end.at]) in empty:
                    e.pieces[k] = begin._replace(levels=(begin.levels[FULL].removesuffix(BOX), *begin.levels[1:]))
                    e.pieces[k + 1] = end._replace(levels=(end.levels[FULL][1:], *end.levels[1:]))
                    found += 1
                    if not any(p.levels[FULL] for p in e.pieces):  # its other levels have a group, in which the effect ends as well
                        e.drop()
        if found:
            self.log.append(('empty', found, 'commands without a box'))
        return found > 0

    def fault(self, cut: int | None = None, last: bool = False) -> Fault | None:
        """Writes the marked file and compiles it, from the auxiliary files of the clean version, and once more when it wrote
        other contents than these, as with a mark in a heading. With a position in the new source: compiles it once and up to
        there, and looks for errors only. last: when it has no fault, no other trial follows, so it writes the PDF."""
        if self.references and self.tex.bbl:
            self.tex.bbl[MARKED] = self.references()
        self.tex.start(MARKED)
        end = [] if cut is None else [Edit('end', [Piece(cut, ('\n\\csname @@end\\endcsname\n',))], 0)]
        last_page = [Edit('end', [Piece(end_document(self.new), ('\\TClist\n',))], 0)] if self.more and not end else []
        self.levels = [e.level for e in self.marks]
        self.written = render(self.new, [*self.marks, *end, *last_page], self.extra, places=True)
        (self.d / f'{MARKED}.tex').write_text(self.written, errors='surrogateescape', encoding='utf-8')
        for run in (1, 2)[:2 - len(end)]:
            if found := self.tex.run(MARKED, draft=not last, halt=True, synctex=last):
                f, line, message, _ = found[0]
                return Fault(found[0], message, line, self.place(line) if line and f.endswith(f'{MARKED}.tex') else None, run == 1)
            self.runs = run
            if not end and steady(self.tex.carried(CLEAN), self.tex.carried(MARKED), marked=True):
                break
        bad = [] if end else [(self.new.find(f'\\label{{{k}}}'), k) for k in self.numbers.wrong(labels(self.d / f'{MARKED}.aux'))]
        if not bad:
            return None
        spot, label = min(bad)
        return Fault(None, label, self.new.count('\n', 0, spot) + 1 if spot >= 0 else 0, spot if spot >= 0 else None, False)

    def place(self, line: int) -> int:
        """The end of a line of the last trial as a position in the new source."""
        here = sum(len(x) + 1 for x in self.written.split('\n')[:line - 1])
        put = len(definitions(self.extra)) + sum(b - a for e in self.marks for a, b in e.spans if a < here)
        end = self.new.find('\n', max(0, here - put))
        return end if end >= 0 else len(self.new)

    def act(self, fault: Fault) -> None:
        """Steps 1 to 3."""
        self.log.append((fault.error[0] if fault.error else 'numbers', fault.line, fault.text[:90]))
        if fault.error and self.tex.bbl and (self.printing() or fault.error[0].endswith('.bbl')):
            self.lower_references()
            return
        last, self.last = self.last, fault
        stays = last and None not in (last.place, fault.place) and (last.error is None) == (fault.error is None) and abs(fault.line - last.line) < 4
        before = [e for e in self.live() if fault.place is not None and e.at <= fault.place and e.gone and e.kind != 'picture']
        if fault.error and fault.place is not None and not stays and (first := blame(self.marks, fault.error, self.written)):
            for e in [first, *(e for e in self.at_errors() if e is not first)]:
                e.lower()
        elif not fault.error and not stays and before:
            before[-1].drop()
        else:
            self.sift(fault)

    def lower_references(self) -> None:
        """Lowers the entry that was printed last. When that does not help, or too many fail, all go down, and at last the
        list is that of the new version."""
        self.in_list += 1
        mine = [e for e in self.live() if e.entry]
        for e in [e for e in mine if self.in_list < 5 and self.printing() in (e.entry, OLD + e.entry)] or mine:
            e.lower()
        if not mine:
            self.tex.bbl.clear()

    def printing(self) -> str:
        """The entry of biblatex that the last run was printing when it stopped."""
        seen: list[str] = re.findall(r'(?m)^TCENTRY ?(.*)$', (self.d / f'{MARKED}.log').read_text(errors='replace', encoding='utf-8'))
        return seen[-1] if seen else ''

    def at_errors(self) -> list[Edit]:
        """The edits around the errors of a run to the end of the file that fault() wrote."""
        self.tex.start(MARKED)
        errors = [x for x in self.tex.run(MARKED, draft=True) if x[0].endswith(f'{MARKED}.tex')]
        return list({id(e): e for x in errors if (e := blame(self.marks, x, self.written, near=False))}.values())

    def live(self) -> list[Edit]:
        return sorted((e for e in self.marks if e.shown), key=lambda e: e.at)

    def locate(self) -> int | None:
        """The end of the first paragraph of the new source up to which the file fails, for an error of which TeX tells no place,
        such as a file that ends inside an argument."""
        ends = [m.start() for m in re.finditer(r'\n[ \t]*\n', self.new) if m.start() > self.live()[0].at]
        if not ends or not self.fault(ends[-1]):
            return None
        return ends[bisect_left(ends[:-1], True, key=lambda x: self.fault(x) is not None)]

    def sift(self, fault: Fault | None = None) -> None:
        """Lowers the edits that bring a fault, without one any fault, and leaves the others as they are. The edits next
        before its place go out, four times as many each time, until the fault is gone. They come back by halves: a half
        that brings the fault is halved again, and a single edit comes back at the first level that does not. A fault
        further down is another one. Where the file can be cut at the end of the paragraph, each trial ends there."""
        if fault and fault.early and fault.place is None:
            fault = fault._replace(place=self.locate())
        place = fault.place if fault else None
        group = [e for e in self.live() if place is None or e.at <= place]
        level = {id(e): e.level for e in group}
        cuts: list[int | None] = [None]
        if fault and fault.early and place is not None and (at := self.new.find('\n\n', place)) >= 0:
            cuts = [at, None]

        def put(edits: list[Edit], back: bool) -> None:
            for e in edits:
                e.level = level[id(e)] if back else e.out

        def fails() -> bool:
            now = self.fault(cut)
            if now is None or fault and fault.error and not now.error:
                return False
            return place is None or now.place is None or now.place <= place

        for cut in cuts:
            put(group, True)
            if cut is not None and not fails():
                continue
            for size in (4 ** k for k in range(20)):
                put(group[-size:], False)
                if not fails():
                    halve(group[-size:], level, fails)
                    self.log.append(('sifted', sum(e.level != level[id(e)] for e in group), 'edits lowered'))
                    return
                if size >= len(group):
                    break
        if place is not None:  # what brings it stands further down
            put(group, True)
            self.sift()

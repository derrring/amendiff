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
5. When all of this is in order, the pages are read against those of the two versions, as proof.py tells. The marks at a
   difference go down a level in each round until it is gone, and at last out. When that does not help, those around it are
   sifted. When this does not help either, all come back: the difference is not theirs, and the messages tell it.

When the rounds are used up, all edits are sifted against any fault. With every edit out the file is the new source and
the definitions of the marks, so what Repair leaves compiles whenever those definitions do. Those that the old version made go out
when they do not.
"""
from __future__ import annotations

import re
import sys
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from .biblatex import OLD
from .engine import FULL, WHOLE, Edit, Piece, definitions, render, without_macros
from .proof import Proof, Spot, mark_at
from .reader import begin_document, end_document
from .tex import CLEAN, MARKED, Error, Numbers, Tex, labels, overfull, steady

ROUNDS = 60
BOX = '\\TCaddbox{'
READINGS = 12  # after so many, a difference that is still there is left
SOUGHT = 24  # so many trials of the marks around differences; then no other is looked for, and the marks that were being tried come back
NEAR = (4, 32)  # so many marks at each side are tried when those at the difference are not the cause
SILENT = 8  # marks without a number of their own between two that have one
Step = tuple[str, int, str]  # of the log: the file or the kind of step, a line or a count, and a message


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


@dataclass
class Trial:
    """A difference on the pages, the marks that are tried for it, and the levels that these had."""
    spot: Spot
    mark: int
    levels: dict[int, int]
    given_up: bool = False

    def meets(self, spot: Spot, mark: int) -> bool:
        """Whether it is the same difference, of which another mark can have left a part."""
        mine, other = ((s.place, s.place + len(s.other)) for s in (self.spot, spot))
        return self.spot.rule == spot.rule and (self.mark == mark if spot.place < 0 else mine[0] <= other[1] + 5 and other[0] <= mine[1] + 5)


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
        self.proof = proof
        self.references = references  # what the marked file reads as its .bbl file, with the levels as they are
        self.trials: list[Trial] = []
        self.sought = 0
        self.back: set[int] = set()  # the marks that came back since they were not the cause
        self.differ: dict[int, list[int]] = {}  # of a reference: how many differences it had at each level
        self.again: set[int] = set()  # the references whose level was counted again
        self.readings = 0
        self.left: list[Spot] = []  # the differences of the last reading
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
            elif not fault and self.proof and self.reads():
                pass
            else:
                self.runs = 0 if fault else self.runs
                return
        if self.fault():
            self.sift()
        if self.fault(last=True):
            self.runs = 0  # there is no PDF
        elif self.proof:
            self.left, _ = self.read()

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

    def read(self) -> tuple[list[Spot], list[tuple[tuple[int, int], int]]]:
        assert self.proof

        def listed(text: str) -> set[str]:
            return set(re.findall(r'[^\W\d_]+|\d+', text.lower()))

        told = {n: (listed(e.gone), listed(e.come)) for n, e in enumerate(self.marks) if e.entry}
        return self.proof.read(self.d / f'{MARKED}.pdf', told, (self.d / f'{MARKED}.log').read_text(errors='replace', encoding='utf-8'))

    def reads(self) -> bool:
        """Step 5. Whether another round has to follow: the levels are not those of this reading, or not those of the file, in
        which the trials of seek() can have left others."""
        assert self.proof
        self.left, starts = self.read()
        if not self.live():
            return False
        self.readings += 1
        before = [e.level for e in self.marks]
        named = [n for n in self.proof.named() if n < len(self.marks) and self.marks[n].shown]
        for n in named:  # its other levels would be printed by their names too
            self.marks[n].drop()
        if not named and self.readings <= READINGS:
            self.references_read(self.left, starts)
            stuck, seen = [], []
            for spot in self.left:
                mark = mark_at(starts, spot.at)
                if mark >= 0 and self.marks[mark].entry:
                    continue
                if not (trial := next((t for t in self.trials if t.meets(spot, mark)), None)):
                    trial = Trial(spot, mark, {n: self.marks[n].level for n in self.at_spot(spot, starts, mark)})
                    self.trials.append(trial)
                seen.append(trial)
                if trial.given_up:
                    continue
                if live := [n for n in trial.levels if self.marks[n].shown]:
                    for n in live:
                        if self.marks[n].level == before[n]:  # once in a reading, however many differences are at a mark
                            self.marks[n].lower()
                else:
                    stuck.append(trial)
            while stuck and before == [e.level for e in self.marks]:
                self.seek(stuck[0], seen)
                stuck = [t for t in stuck if not t.given_up]
        if changed := sum(a != e.level for a, e in zip(before, self.marks)):
            self.log.append(('pages', len(self.left), f'differences, {changed} marks changed: ' + '; '.join(map(str, self.left[:4]))))
        return not before == self.levels == [e.level for e in self.marks]

    def seek(self, trial: Trial, seen: list[Trial]) -> None:
        """Looks for the cause of a difference among the marks around it, since those at it are out and were not. When it is
        none of these either, the difference is left, with all that differ in the same way, and their own marks come back. seen: all
        that the pages have now."""
        order = [e for e in self.live() if not e.entry]
        here = min((self.marks[n].at for n in [*trial.levels, *[trial.mark] * (trial.mark >= 0)]), default=0)
        k = bisect_left(order, here, key=lambda e: e.at)
        level = {id(e): e.level for e in order}

        def fails() -> bool:
            self.sought += 1
            if self.sought > SOUGHT or self.fault(last=True):
                return True
            spots, starts = self.read()
            return any(trial.meets(s, mark_at(starts, s.at)) for s in spots)

        for near in NEAR if order and self.sought < SOUGHT else ():  # many: the text that they add can push other text off the page
            group = order[max(k - near, 0):k + near]
            for e in group:
                e.drop()
            if not fails():
                self.halve(group, level, fails)
                if self.sought <= SOUGHT and not self.fault(last=True):  # or not every mark was tried, and those that are out can be right
                    spots, starts = self.read()
                    for t in seen:
                        if not any(t.meets(s, mark_at(starts, s.at)) for s in spots):  # others can have the same cause
                            self.bring_back(t)
                    return
            for e in group:
                e.level = level[id(e)]
            if len(group) == len(order):
                break
        for t in self.trials:
            if t is trial or t.spot.kind == trial.spot.kind and not any(self.marks[n].shown for n in t.levels):
                t.given_up = True
                self.bring_back(t)

    def bring_back(self, trial: Trial) -> None:
        """The marks at a difference that were not its cause; once only, since they can be out for another one as well."""
        for n in trial.levels.keys() - self.back:
            self.marks[n].level = trial.levels[n]
            self.back.add(n)

    def references_read(self, spots: list[Spot], starts: list[tuple[tuple[int, int], int]]) -> None:
        """A reference stays marked: it is tried at each level but the last one, and gets the first with the fewest differences.
        What is missing between two of them can be of either, and is taken for one of the second when the first has its level.
        So a level can look better than it is, and is counted once more when all have theirs."""
        def settled(n: int) -> bool:
            return len(self.differ.get(n, ())) > self.marks[n].out - 1

        found, beside = Counter[int](), Counter[int]()
        for spot in spots:
            beside.update({n for at in (spot.at, spot.last) if (n := mark_at(starts, at)) >= 0 and self.marks[n].entry})
            near = [n for at in (spot.at, spot.at if spot.marked else spot.last) if (n := mark_at(starts, at)) >= 0 and self.marks[n].entry]
            found.update([n for n in near if not settled(n)][:1])
        for n, e in enumerate(self.marks):
            if not e.entry or not e.shown or settled(n) or not found[n] and n not in self.differ:
                continue
            counts = self.differ.setdefault(n, [])
            counts += [sys.maxsize] * (e.level - len(counts))  # these did not compile
            if len(counts) == e.level:
                counts.append(found[n])
            if not found[n]:
                counts += [sys.maxsize] * (e.out - len(counts))
            elif e.level < e.out - 1:
                e.lower()
            else:
                e.level = counts.index(min(counts))
        if all(settled(n) for n in self.differ):
            for n in self.differ.keys() - self.again:
                e, counts = self.marks[n], self.differ[n]
                if e.shown and e.level and beside[n] > counts[e.level]:
                    self.again.add(n)
                    counts[e.level] = beside[n]
                    e.level = counts.index(min(counts))

    def at_spot(self, spot: Spot, starts: list[tuple[tuple[int, int], int]], before: int) -> list[int]:
        """The marks at a difference: those that begin in it, the one that goes on there, and those next to them in the source
        that have no number of their own."""
        assert self.proof
        inside = [n for at, n in starts if n >= 0 and spot.first < at <= spot.last]
        after = next((n for at, n in starts if n >= 0 and at > spot.last), -1)
        ends = [self.marks[n].at for n in (before, after) if n >= 0]
        known = {n for _, n in starts}
        silent = [n for n, e in enumerate(self.marks) if e.shown and n not in known and len(ends) == 2 and ends[0] <= e.at <= ends[1]]
        goes_on = before >= 0 and (not inside or self.marks[before].kind not in ('add', 'del') or self.proof.is_new(spot.first))
        return [n for n in dict.fromkeys([*[before] * goes_on, *inside, *(silent if len(silent) <= SILENT else [])]) if self.marks[n].shown and not self.marks[n].entry]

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

    def halve(self, edits: list[Edit], level: dict[int, int], fails: Callable[[], bool]) -> None:
        """Brings back the edits that are not the cause of a fault. They are out, and it fails when all have their level."""
        def put(some: list[Edit], back: bool) -> None:
            for e in some:
                e.level = level[id(e)] if back else e.out

        if len(edits) < 2:
            put(edits, True)
            for e in edits:
                e.lower()
                while e.shown and fails():
                    e.lower()
            return
        a, b = edits[:len(edits) // 2], edits[len(edits) // 2:]
        put(a, True)
        if fails():
            put(a, False)
            self.halve(a, level, fails)
            put(b, True)
            if not fails():
                return
            put(b, False)
        self.halve(b, level, fails)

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
                    self.halve(group[-size:], level, fails)
                    self.log.append(('sifted', sum(e.level != level[id(e)] for e in group), 'edits lowered'))
                    return
                if size >= len(group):
                    break
        if place is not None:  # what brings it stands further down
            put(group, True)
            self.sift()

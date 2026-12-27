"""Make the marked file compile, with the labelled numbers of the clean new version, by lowering edits.

Lowering an edit takes a mark away or makes it simpler, and never touches the new source. A round compiles the file. What
is wrong with it is a Fault: an error, or a label with another number than in the clean version. A round takes one of
these steps:

1. For an error, the file is run to its end, and every edit that stands around an error goes one level down, together
   with the edit at the first error. Many edits can fail at once, be it for one cause or for several.
2. For a wrong number, the last deletion before the label goes out.
3. A fault that stays at its place is traced by bisection over the edits, and the first edit that brings it goes out. Each
   time that it stays, four times as many go out, the next ones up to the place. So is an error in another file, such as
   the table of contents, but its edit goes one level down at a time.
4. A displayed formula that its marked parts make wider than the line is marked as a whole.

When the rounds are used up, or a step finds no edit to act on, settle() takes out the stretches of edits that still
fail, at the worst every edit. With every edit out the file is the new source and the definitions of the marks, so what
Repair leaves compiles whenever those definitions do.
"""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from .engine import FULL, WHOLE, Edit, Piece, definitions, render
from .tex import Error, Tex, labels, overfull, wrong_labels

JOB = 'marked'
ROUNDS = 60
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
    clean, marked = overfull(d / 'clean.log'), overfull(d / 'marked.log')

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

    def __init__(self, tex: Tex, new: str, marks: list[Edit], extra: str) -> None:
        self.tex, self.d, self.new, self.marks, self.extra = tex, tex.d, new, marks, extra
        self.good = labels(self.d / 'clean.aux')
        self.rounds = 0
        self.log: list[Step] = []
        self.written = ''  # the marked source of the last trial
        self.last: Fault | None = None
        self.again = 0  # how often in a row a fault stayed at its place

    def run(self) -> None:
        for n in range(1, ROUNDS + 1):
            self.rounds = n
            if fault := self.fault():
                moved = self.act(fault)
            elif wide := too_wide(self.d, self.new, self.marks):
                moved = self.mark_whole(wide)
            else:
                return
            if not moved:
                break
        self.settle()

    def fault(self, cut: int | None = None) -> Fault | None:
        """Writes the marked file and compiles it twice, from the auxiliary files of the clean version. With a position in
        the new source: compiles it once and up to there, and looks for errors only."""
        self.tex.start(JOB)
        end = [] if cut is None else [Edit('end', [Piece(cut, ('\n\\csname @@end\\endcsname\n',))], 0)]
        self.written = render(self.new, [*self.marks, *end], self.extra)
        (self.d / f'{JOB}.tex').write_text(self.written, errors='surrogateescape')
        for run in (1, 2)[:2 - len(end)]:
            if found := self.tex.run(JOB, draft=True, halt=True):
                f, line, message, _ = found[0]
                return Fault(found[0], message, line, self.place(line) if line and f.endswith(f'{JOB}.tex') else None, run == 1)
        bad = [] if end else [(self.new.find(f'\\label{{{k}}}'), k) for k in wrong_labels(self.good, labels(self.d / f'{JOB}.aux'))]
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

    def act(self, fault: Fault) -> bool:
        """Steps 1 to 3. False when no edit can be blamed."""
        self.log.append((fault.error[0] if fault.error else 'numbers', fault.line, fault.text[:90]))
        last, self.last = self.last, fault
        near = last and None not in (last.place, fault.place) and (last.error is None) == (fault.error is None) and abs(fault.line - last.line) < 4
        self.again = self.again + 1 if near or last and last[1:] == fault[1:] else 0
        if fault.error and fault.place is None:
            if found := self.culprit(fault):
                found.lower()
            return found is not None
        if fault.error and self.again < 2 and (first := blame(self.marks, fault.error, self.written)):
            for e in [first, *(e for e in self.at_errors() if e is not first)]:
                e.lower()
            return True
        if not fault.error and not self.again and (before := [e for e in self.live() if e.gone and fault.place is not None and e.at <= fault.place]):
            before[-1].drop()
            return True
        return self.take_out(fault, 4 ** max(0, self.again - 2))

    def at_errors(self) -> list[Edit]:
        """The edits around the errors of a run to the end of the file that fault() wrote."""
        self.tex.start(JOB)
        errors = [x for x in self.tex.run(JOB, draft=True) if x[0].endswith(f'{JOB}.tex')]
        return list({id(e): e for x in errors if (e := blame(self.marks, x, self.written, near=False))}.values())

    def live(self) -> list[Edit]:
        return sorted((e for e in self.marks if e.shown), key=lambda e: e.at)

    def take_out(self, fault: Fault, size: int) -> bool:
        """Takes out the first edit that brings the fault, and with it the next ones up to its place, `size` in all. The
        edits before it are not the cause. False when there is no edit left."""
        if not (found := self.culprit(fault)):
            return False
        live = self.live()
        first = next(k for k, e in enumerate(live) if e is found)
        out = [found, *(e for e in live[first + 1:first + size] if fault.place is None or e.at < fault.place)]
        self.log.append(('stretch', len(out), 'edits taken out'))
        for e in out:
            e.drop()
        return True

    def culprit(self, fault: Fault) -> Edit | None:
        """The first edit that brings the fault: the last of the shortest run of edits from the beginning that does. A fault
        further down is another one. Where the file without edits can be cut at the end of the paragraph, each trial
        ends there."""
        live = self.live()
        level = [e.level for e in live]
        cut: int | None = None

        def fails(count: int) -> bool:
            for x, e in enumerate(live):
                e.level = level[x] if x < count else e.out
            now = self.fault(cut)
            if now is None or fault.error and not now.error:
                return False
            return fault.place is None or now.place is None or now.place <= fault.place

        if fault.early and fault.place is not None and (at := self.new.find('\n\n', fault.place)) >= 0:
            cut = at
            if fails(0) or not fails(len(live)):
                cut = None
        low, high = 0, len(live)
        while high - low > 1:
            mid = (low + high) // 2
            low, high = (low, mid) if fails(mid) else (mid, high)
        for x, e in enumerate(live):
            e.level = level[x]
        return live[high - 1] if live else None

    def mark_whole(self, wide: list[Edit]) -> bool:
        """Step 4."""
        self.log.append(('width', len(wide), 'formulas marked as a whole'))
        for e in wide:
            e.level = WHOLE
        return True

    def settle(self) -> None:
        """Takes out what still fails, each time four times as many edits, and at the end every edit."""
        size = 1
        while fault := self.fault():
            if size > 4 * len(self.marks) or not self.take_out(fault, size):
                for e in self.marks:
                    e.drop()
                self.fault()
                return
            size *= 4

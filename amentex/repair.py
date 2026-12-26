"""Make the marked file compile, with the labelled numbers of the clean new version, by lowering edits.

Lowering an edit takes a mark away or makes it simpler, and never touches the new source. A round compiles the file
and takes one of these steps:

1. The edit at the place of the first error goes one level down.
2. An error that comes a third time is looked for through the whole file, in one run to its end, and every edit at one of
   its places goes one level down. One cause, such as a package that the new version no longer loads, can sit in a
   hundred edits.
3. An error in another file, such as the table of contents, or at a place where no edit stands, is traced by bisection
   over the edits. So is one that stays at its place, and then the edit goes out at once.
4. A labelled number that differs from the clean version takes out the last deletion before it.
5. A displayed formula that its marked parts make wider than the line is marked as a whole.

When the rounds are used up, or a step finds no edit to act on, settle() takes out in bulk what still fails, at the worst
every edit. With every edit out the file is the new source and the definitions of the marks, so what Repair leaves
compiles whenever those definitions do.
"""
from __future__ import annotations

import shutil
from collections import Counter
from pathlib import Path

from .engine import FULL, WHOLE, Edit, render
from .tex import Error, labels, latex, overfull

JOB = 'marked'
ROUNDS = 60
Step = tuple[str, int, str]  # of the log: the file or the kind of step, a line or a count, and a message


def blame(marks: list[Edit], error: Error, text: str = '') -> Edit | None:
    """The edit at an error in the marked source `text`.

    Where the place of the error is known: the smallest edit around it, else the last one that ends before it. Where it is
    not: the last edit that begins at or before the line.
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
        if earlier := [e for e in live if e.spans[-1][1] < place]:
            return max(earlier, key=lambda e: e.spans[-1][1])
    return max(live, key=lambda e: e.lines[0][0], default=None)


def too_wide(d: Path, new: str, marks: list[Edit]) -> list[Edit]:
    """The displayed formulas that the parts put into them make wider than the line, when they are not so without marks."""
    clean, marked = overfull(d / 'clean.log'), overfull(d / 'marked.log')
    most = lambda table, a, b: max((x for p, q, x in table if p <= b and q >= a), default=0)
    out = []
    for e in marks:
        if e.kind == 'change' and e.level == FULL and not e.before.startswith(('\\(',)) and (e.before[0] != '$' or e.before.startswith('$$')):
            a, b = (new.count('\n', 0, e.pieces[k][0]) + 1 for k in (0, -1))
            if most(marked, e.lines[0][0], e.lines[-1][1]) > most(clean, a, b) + 3:
                out.append(e)
    return out


class Repair:
    """The repair of one marked file in the folder d. run() leaves marked.tex as the levels of the edits say."""

    def __init__(self, d: Path, new: str, marks: list[Edit], extra: str, bbl: Path | None) -> None:
        self.d, self.new, self.marks, self.extra = d, new, marks, extra
        self.good = labels(d / 'clean.aux')
        self.rounds = 0
        self.log: list[Step] = []
        self.written = ''  # the marked source of the last attempt
        self.times: Counter[str] = Counter()  # how often each error came
        self.again, self.last = 0, -9  # how often in a row an error came at the line `last`
        if bbl:
            shutil.copy(bbl, d / f'{JOB}.bbl')

    def run(self) -> None:
        for n in range(1, ROUNDS + 1):
            self.rounds = n
            if found := self.attempt():
                moved = self.lower_at(found[0])
            elif bad := self.wrong():
                moved = self.drop_before(bad)
            elif wide := too_wide(self.d, self.new, self.marks):
                moved = self.mark_whole(wide)
            else:
                return
            if not moved:
                break
        self.settle()

    def attempt(self) -> list[Error]:
        """Writes the marked file and compiles it twice, from the clean .aux; the errors of the first run that has any."""
        for e in ('toc', 'out', 'lof', 'lot'):
            (self.d / f'{JOB}.{e}').unlink(missing_ok=True)
        shutil.copy(self.d / 'clean.aux', self.d / f'{JOB}.aux')
        self.written = render(self.new, self.marks, self.extra)
        (self.d / f'{JOB}.tex').write_text(self.written, errors='surrogateescape')
        return latex(self.d, JOB, halt=True) or latex(self.d, JOB, halt=True)

    def wrong(self) -> list[str]:
        """The labels whose number is not the one of the clean version."""
        now = labels(self.d / f'{JOB}.aux')
        return [k for k, v in self.good.items() if now.get(k) != v]

    def lower_at(self, error: Error) -> bool:
        """Steps 1 to 3. False when no edit can be blamed."""
        f, line, message, _ = error
        self.log.append((f, line, message[:90]))
        self.times[message[:40]] += 1
        if self.times[message[:40]] >= 3 and (hit := self.at_errors(message[:40])):
            for e in hit:
                e.lower()
            return True
        here = f.endswith(f'{JOB}.tex')
        self.again = self.again + 1 if here and abs(line - self.last) < 4 else 0
        self.last = line
        e = (blame(self.marks, error, self.written) if here and self.again < 3 else None) or self.culprit()
        if not e:
            return False
        if self.again < 3:
            e.lower()
        else:
            e.drop()
        return True

    def at_errors(self, message: str = '') -> list[Edit]:
        """The edits at the errors of a run to the end of the file that attempt() wrote; with a message, at those errors."""
        shutil.copy(self.d / 'clean.aux', self.d / f'{JOB}.aux')
        errors = [x for x in latex(self.d, JOB, '-draftmode') if x[0].endswith(f'{JOB}.tex') and x[2].startswith(message)]
        return list({id(e): e for x in errors if (e := blame(self.marks, x, self.written))}.values())

    def culprit(self) -> Edit | None:
        """The edit that breaks the file: the last of the shortest run of edits from the beginning that fails."""
        live = sorted((e for e in self.marks if e.shown), key=lambda e: e.pieces[0][0])
        level = [e.level for e in live]
        low, high = 0, len(live)
        while high - low > 1:
            mid = (low + high) // 2
            for x, e in enumerate(live):
                e.level = level[x] if x < mid else e.out
            low, high = (low, mid) if self.attempt() else (mid, high)
        for x, e in enumerate(live):
            e.level = level[x]
        return live[high - 1] if live else None

    def drop_before(self, bad: list[str]) -> bool:
        """Step 4. False when no deletion stands before the first wrong number."""
        spot = min((self.new.find(f'\\label{{{k}}}') for k in bad), default=-1)
        self.log.append(('numbers', spot, bad[0]))
        hit = [e for e in self.marks if e.shown and e.gone and e.pieces[0][0] <= spot][-1:]
        for e in hit:
            e.drop()
        return bool(hit)

    def mark_whole(self, wide: list[Edit]) -> bool:
        """Step 5."""
        self.log.append(('width', len(wide), 'formulas marked as a whole'))
        for e in wide:
            e.level = WHOLE
        return True

    def settle(self) -> None:
        """Takes out in bulk what still fails: the edits at errors, the deletions before a wrong number, then every edit."""
        found = self.attempt()
        for _ in range(4):
            hit = self.at_errors() if found else []
            if not hit:
                break
            self.take_out(hit, 'edits at errors taken out')
            found = self.attempt()
        if not found and (bad := self.wrong()):
            spot = max(self.new.find(f'\\label{{{k}}}') for k in bad)
            self.take_out([e for e in self.marks if e.shown and e.gone and e.pieces[0][0] <= spot], 'deletions before a wrong number taken out')
            found = self.attempt()
        if found or self.wrong():
            self.take_out([e for e in self.marks if e.shown], 'every edit taken out')
            self.attempt()

    def take_out(self, edits: list[Edit], why: str) -> None:
        self.log.append(('bulk', len(edits), why))
        for e in edits:
            e.drop()

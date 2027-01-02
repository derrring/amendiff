"""Lower the marks where the pages of the marked file differ from those of the two versions, as proof.py tells.

repair.py comes here when the file compiles with the right numbers. The marks at a difference go down a level in each round until it
is gone, and at last out. When that does not help, those around it are sifted. When this does not help either, all come back: the
difference is not theirs, and the messages tell it.
"""
from __future__ import annotations

import re
import sys
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .engine import Edit
from .proof import Proof, Spot, mark_at
from .tex import MARKED

READINGS = 12  # after so many, a difference that is still there is left
SOUGHT = 24  # so many trials of the marks around differences; then no other is looked for, and the marks that were being tried come back
NEAR = (4, 32)  # so many marks at each side are tried when those at the difference are not the cause
SILENT = 8  # marks without a number of their own between two that have one
Step = tuple[str, int, str]  # of the log: the file or the kind of step, a line or a count, and a message


def halve(edits: list[Edit], level: dict[int, int], fails: Callable[[], bool]) -> None:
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
        halve(a, level, fails)
        put(b, True)
        if not fails():
            return
        put(b, False)
    halve(b, level, fails)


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


class Pages:
    """The marks at the differences of the pages, and what was tried for them in all rounds."""

    def __init__(self, proof: Proof, d: Path, marks: list[Edit], log: list[Step]) -> None:
        self.proof, self.d, self.marks, self.log = proof, d, marks, log
        self.trials: list[Trial] = []
        self.sought = 0
        self.back: set[int] = set()  # the marks that came back since they were not the cause
        self.differ: dict[int, list[int]] = {}  # of a reference: how many differences it had at each level
        self.again: set[int] = set()  # the references whose level was counted again
        self.readings = 0
        self.left: list[Spot] = []  # the differences of the last reading

    def read(self) -> tuple[list[Spot], list[tuple[tuple[int, int], int]]]:
        """The differences, and where each numbered mark begins, as page and glyph."""
        def listed(text: str) -> set[str]:
            return set(re.findall(r'[^\W\d_]+|\d+', text.lower()))

        told = {n: (listed(e.gone), listed(e.come)) for n, e in enumerate(self.marks) if e.entry}
        self.left, starts = self.proof.read(self.d / f'{MARKED}.pdf', told, (self.d / f'{MARKED}.log').read_text(errors='replace', encoding='utf-8'))
        return self.left, starts

    def lower(self, compiles: Callable[[], bool]) -> bool:
        """Lowers the marks at the differences of the file as it is, and returns whether any has another level now.
        compiles() writes the file with the levels as they are and runs it, for the trials of seek()."""
        spots, starts = self.read()
        if not any(e.shown for e in self.marks):
            return False
        self.readings += 1
        before = [e.level for e in self.marks]
        named = [n for n in self.proof.named() if n < len(self.marks) and self.marks[n].shown]
        for n in named:  # its other levels would be printed by their names too
            self.marks[n].drop()
        if not named and self.readings <= READINGS:
            self.lower_references(spots, starts)
            stuck, seen = [], []
            for spot in spots:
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
                self.seek(stuck[0], seen, compiles)
                stuck = [t for t in stuck if not t.given_up]
        if changed := sum(a != e.level for a, e in zip(before, self.marks)):
            self.log.append(('pages', len(spots), f'differences, {changed} marks changed: ' + '; '.join(map(str, spots[:4]))))
        return changed > 0

    def seek(self, trial: Trial, seen: list[Trial], compiles: Callable[[], bool]) -> None:
        """Looks for the cause of a difference among the marks around it, since those at it are out and were not. When it is
        none of these either, the difference is left, with all that differ in the same way, and their own marks come back. seen: all
        that the pages have now."""
        order = sorted((e for e in self.marks if e.shown and not e.entry), key=lambda e: e.at)
        here = min((self.marks[n].at for n in [*trial.levels, *[trial.mark] * (trial.mark >= 0)]), default=0)
        k = bisect_left(order, here, key=lambda e: e.at)
        level = {id(e): e.level for e in order}

        def fails() -> bool:
            self.sought += 1
            if self.sought > SOUGHT or not compiles():
                return True
            spots, starts = self.read()
            return any(trial.meets(s, mark_at(starts, s.at)) for s in spots)

        for near in NEAR if order and self.sought < SOUGHT else ():  # many: the text that they add can push other text off the page
            group = order[max(k - near, 0):k + near]
            for e in group:
                e.drop()
            if not fails():
                halve(group, level, fails)
                if self.sought <= SOUGHT and compiles():  # or not every mark was tried, and those that are out can be right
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

    def lower_references(self, spots: list[Spot], starts: list[tuple[tuple[int, int], int]]) -> None:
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
        inside = [n for at, n in starts if n >= 0 and spot.first < at <= spot.last]
        after = next((n for at, n in starts if n >= 0 and at > spot.last), -1)
        ends = [self.marks[n].at for n in (before, after) if n >= 0]
        known = {n for _, n in starts}
        silent = [n for n, e in enumerate(self.marks) if e.shown and n not in known and len(ends) == 2 and ends[0] <= e.at <= ends[1]]
        goes_on = before >= 0 and (not inside or self.marks[before].kind not in ('add', 'del') or self.proof.is_new(spot.first))
        return [n for n in dict.fromkeys([*[before] * goes_on, *inside, *(silent if len(silent) <= SILENT else [])]) if self.marks[n].shown and not self.marks[n].entry]

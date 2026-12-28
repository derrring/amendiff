"""From two versions of a document to the marked PDF. The command line, the evaluation and the tests all go this way.

prepare() fills a work folder and compares the versions. build() compiles the marked file, repairs it and adds the list
of changes. mark() is the two together, and run() is mark() in a temporary folder with the results copied out.
"""
from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict, Unpack

from . import engine
from .check import said, unexplained
from .reader import BODY, Failure
from .repair import Repair, Step
from .report import finish
from .tex import LIMIT, Error, Tex, engine_of, fixed_labels, flatten, old_aux, undefined

RESULTS = ('marked.pdf', 'marked.tex', 'changes.md')
CLEAN_LIMIT = 900  # seconds for one run of the new version by itself
SLACK = 3  # a later run is given this many times what the new version took by itself, and tex.LIMIT at least


class DoesNotCompile(Failure):
    """The new version has an error by itself, so an error of the marked file could not be laid on a mark."""


class How(TypedDict, total=False):
    style: str  # a name of marks.STYLES
    deletions: bool  # False: what was deleted is left out, and only what is new is marked
    bbl: Path | None  # the bibliography of the new version, when it is not the .bbl file beside its main file
    old_bbl: Path | None
    source_changes: bool  # True: the list in the PDF has what the text does not mark as well, as LaTeX source
    engine: str | None  # a name of tex.ENGINES for both versions; without it each version tells (tex.engine_of)


@dataclass
class Result:
    """The marks of one document and what became of them."""
    tex: Tex  # its folder is the work folder
    old: str
    new: str
    marks: list[engine.Edit]
    missing: list[engine.Missing]
    extra: str
    fixed: dict[str, str]  # the labels whose number the marked file has to keep
    compare_sec: float
    source_changes: bool = False  # as in How
    rounds: int = 0
    log: list[Step] = field(default_factory=list)
    errors: list[Error] = field(default_factory=list)  # of the marked file as build() left it
    deletions: bool = True  # as in How
    faults: list[str] = field(default_factory=list)  # changes that no mark and no entry of the list tells, in words
    pages: list[str] = field(default_factory=list)  # what is wrong on the pages of the marked PDF, in words

    @property
    def unmarked(self) -> int:
        """How many changes the PDF does not mark."""
        return len(self.missing) + sum(not e.shown for e in self.marks)


def beside(main: Path) -> Path | None:
    """The .bbl file that BibTeX or biber wrote for a main file."""
    bbl = main.with_suffix('.bbl')
    return bbl if bbl.exists() else None


def prepare(old: Path, new: Path, d: Path, **how: Unpack[How]) -> Result:
    """Fills the folder d, which has to be new or empty, and compares the versions. No edit has been compiled yet.

    Each version becomes one file there, old.tex and new.tex, with its inputs in place. What else a version reads, such as
    pictures and classes, TeX finds from the folder of its main file, where it runs, and then in that of the other
    version. Nothing is written outside d.
    """
    for p in (old, new):
        if not p.is_file():
            raise Failure(f'{p}: no such file')
    if d.exists() and any(d.iterdir()):
        raise Failure(f'{d}: the work folder is not empty')
    d.mkdir(parents=True, exist_ok=True)
    text = {}
    for name, p in (('old', old), ('new', new)):
        (d / f'{name}.tex').write_bytes(flatten(p.resolve()))
        text[name] = (d / f'{name}.tex').read_text(errors='surrogateescape')
        if not BODY.search(text[name]):
            raise Failure(f'{p}: no \\begin{{document}}')
    d = d.resolve()
    here, there = new.resolve().parent, old.resolve().parent
    tex = Tex(d, here, [there], how.get('engine') or engine_of(text['new'], new))
    old_tex = Tex(d, there, [here], how.get('engine') or engine_of(text['old'], old, tex.engine))

    shutil.copy(d / 'new.tex', d / 'clean.tex')
    if bbl := how.get('bbl') or beside(new):
        shutil.copy(bbl, d / 'clean.bbl')
    tex.limit, slowest = CLEAN_LIMIT, 0.0
    left = 2
    while left:
        if found := tex.run('clean'):
            file, line, message, _ = found[0]
            where = f', at line {line} of the source with its inputs in place' if file.endswith('clean.tex') else f', in {file}' if line else ''
            raise DoesNotCompile(f'{new}: the new version does not compile by itself with {tex.engine}: {message}{where}')
        slowest = max(slowest, tex.took)
        left -= not tex.bibliography('clean')  # a new bibliography needs one run more
    tex.limit = old_tex.limit = max(LIMIT, SLACK * slowest)

    fixed = fixed_labels(tex, text['new'])
    aux = old_aux(old_tex, how.get('old_bbl') or beside(old))
    names = undefined(tex, text['old'], text['new'])
    started = time.monotonic()
    marks, missing, extra = engine.compare(text['old'], text['new'], how.get('style', 'line'), aux, how.get('deletions', True), names)
    r = Result(tex, text['old'], text['new'], marks, missing, extra, fixed, round(time.monotonic() - started, 1), how.get('source_changes', False), deletions=how.get('deletions', True))
    gone, come = unexplained(r.old, r.new, marks, missing)
    r.faults += [f'words of the {which} version that changed and are neither marked nor listed: {said(words)}'
                 for which, words in (('old', gone if r.deletions else None), ('new', come)) if words]
    return r


def build(r: Result) -> None:
    """Compiles the marked file, lowers the edits that do not compile, adds the list of changes, and checks the pages."""
    fix = Repair(r.tex, r.new, r.marks, r.extra, r.fixed)
    fix.run()
    r.rounds, r.log = fix.rounds, fix.log
    r.errors, faults, r.pages = finish(r.tex, r.old, r.new, r.marks, r.missing, r.fixed, r.source_changes, r.deletions)
    r.faults += faults
    if (r.faults or r.pages) and (changes := r.tex.d / 'changes.md').exists():
        with changes.open('a') as f:
            f.write('\n## To check by eye\n\n' + ''.join(f'- {x}\n' for x in r.faults + r.pages))


def mark(old: Path, new: Path, d: Path, **how: Unpack[How]) -> Result:
    """The whole way, in the folder d: marked.pdf, marked.tex and changes.md are left there."""
    r = prepare(old, new, d, **how)
    build(r)
    return r


def run(old: Path, new: Path, out: Path, **how: Unpack[How]) -> Result:
    """mark() in a temporary folder, with the results copied to the folder `out`. The work folder is gone afterwards."""
    with tempfile.TemporaryDirectory() as t:
        r = mark(old, new, Path(t) / 'work', **how)
        out.mkdir(parents=True, exist_ok=True)
        for f in RESULTS:
            if (r.tex.d / f).exists():
                shutil.copy(r.tex.d / f, out / f)
    return r

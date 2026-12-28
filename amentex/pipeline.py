"""From two versions of a document to the marked PDF. The command line, the evaluation and the tests all go this way.

prepare() fills a work folder and compares the versions. build() compiles the marked file, repairs it and adds the list
of changes. mark() is the two together, and run() is mark() in a temporary folder with the results copied out.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple, TypedDict, Unpack

from . import engine, pdf
from .check import said, unexplained
from .files import (
    WATCH,
    Flat,
    Read,
    every_file,
    find,
    flatten,
    guess,
    reads,
    rough,
    source,
)
from .reader import BODY, Failure
from .repair import Repair, Step
from .report import finish
from .tex import LIMIT, Error, Tex, engine_of, fixed_labels, old_aux, undefined

RESULTS = ('marked.pdf', 'marked.tex', 'changes.md')
CLEAN_LIMIT = 900  # seconds for one run of the new version by itself
PICTURES = ('.pdf', '.png', '.jpg', '.jpeg', '.eps', '.mps')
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
    flat: Flat | None = None  # the new source with the files that its places came from
    pages: list[str] = field(default_factory=list)  # what is wrong on the pages of the marked PDF, in words

    @property
    def unmarked(self) -> int:
        """How many changes the PDF does not mark."""
        return len(self.missing) + sum(not e.shown for e in self.marks)


def beside(main: Path) -> Path | None:
    """The .bbl file that BibTeX or biber wrote for a main file."""
    bbl = main.with_suffix('.bbl')
    return bbl if bbl.exists() else None


class Version(NamedTuple):
    tex: Tex
    job: str
    main: Path
    bbl: Path | None
    spare: Path | None = None  # a folder to find files in when TeX stops without them

    def name(self, file: Path) -> str:
        """The name of a file as the main file can write it."""
        home = next((x for x in (self.tex.home, *self.tex.also) if file.is_relative_to(x)), self.tex.home)
        return Path(os.path.relpath(file, home)).as_posix()


class Look(NamedTuple):
    """What the first run of a source did."""
    seen: list[Read]
    read: set[Path]  # the files of the document that these name
    files: set[Path]  # all that it opened, if only to see whether they are there
    errors: int
    ended: bool  # not stopped by an error
    pages: list[list[tuple[str, float, tuple[float, ...]]]]  # the letters, sizes and colours


def look(v: Version, text: str) -> Look:
    tex, pdf_file = v.tex, v.tex.d / f'{v.job}.pdf'
    for left in tex.d.glob(f'{v.job}.*'):  # a document can read what any package wrote in the run before
        left.unlink()
    if v.bbl:
        shutil.copy(v.bbl, tex.d / f'{v.job}.bbl')
    (tex.d / f'{v.job}.tex').write_text(WATCH + text, errors='surrogateescape')
    errors, files = len(tex.run(v.job)), tex.inputs(v.job) - {v.main.resolve()}
    log = (tex.d / f'{v.job}.log').read_text(errors='surrogateescape')
    seen, ended = reads(log), pdf_file.exists() and 'Output written' in log and 'Fatal error occurred' not in log and 'Emergency stop' not in log
    return Look(seen, every_file(seen, files, tex.home), files, errors, ended, [[(g.text, g.size, g.colour) for g in page.glyphs] for page in pdf.read(pdf_file)] if ended else [])


def gather(versions: Sequence[Version]) -> tuple[list[Flat], set[str]]:
    """Runs the job of each version once, and gives the sources with the files that they read in their places, and the names
    of those that stay out and differ. Files go in only when both versions then do what they did before, and one that stays out
    of one version stays out of the other, where it would be deleted text or new text otherwise. Where TeX stops at an error,
    it does not say what comes after it, and the files are known from the text alone."""
    first = []
    for v in versions:
        x = look(v, source(v.main))
        if not x.ended and v.spare and not v.tex.also:
            v.tex.also = [v.spare]
            if (again := look(v, source(v.main))).ended:
                x = again
            else:
                v.tex.also = []
        if not x.ended:
            seen, files = guess(v.main, [v.tex.home, *v.tex.also])
            x = x._replace(seen=seen, files=x.files | files)
        first.append(x)

    def left(k: int, flat: Flat) -> dict[str, bytes]:
        """The files that TeX opened and that are not in the source, but for the chapters that \\includeonly leaves out."""
        files = first[k].files
        chapters = {find(x.strip(), files, versions[k].tex.home) for x in re.findall(r'\\include\s*\{([^{}]*)\}', flat.text)}
        return {versions[k].name(x): x.read_bytes() for x in files - flat.files - (chapters - first[k].read) if x.suffix == '.tex'}

    last: dict[int, tuple[str, Look]] = {}  # what each job ran after that
    for every, own in ((True, False), (True, True), (False, False)):
        out: set[str] = set()
        while True:
            flat = [flatten(v.main, x.seen, {y for y in x.files if v.name(y) not in out}, every, own) for v, x in zip(versions, first)]
            if out == (out := out.union(*(left(k, x) for k, x in enumerate(flat)))):
                break
        joined = [k for k, x in enumerate(flat) if len(x.files) > 1 and first[k].ended]
        for k in joined:
            if k not in last or last[k][0] != flat[k].text:
                last[k] = flat[k].text, look(versions[k], flat[k].text)
        if all(same(last[k][1], first[k], flat[k]) for k in joined):
            break
    else:
        flat = [flatten(v.main, [], ()) for v in versions]
    for k, v in enumerate(versions):
        if k in last and last[k][0] != flat[k].text:
            look(v, flat[k].text)  # the next run reads what this one leaves
        (v.tex.d / f'{v.job}.tex').write_text(flat[k].text, errors='surrogateescape')
    a, b = (left(k, x) for k, x in enumerate(flat))
    return flat, {x for x, _ in a.items() ^ b.items()}


def same(now: Look, first: Look, flat: Flat) -> bool:
    """Whether a source with files in their places does what it did without: the same letters in the same colours and sizes, no
    more errors, and the other files read.
    A size changes by up to 3% where microtype fills a line, and by a few where a small picture that lost a blank is scaled
    to a width. Two sizes of LaTeX are 8.7% apart at least."""
    return (now.errors <= first.errors and now.read == first.read - flat.files
            and {x for x in now.files if x.suffix != '.tex'} == {x for x in first.files - flat.files if x.suffix != '.tex'}
            and len(now.pages) == len(first.pages) and all(
                len(p) == len(q) and all(x[0] == y[0] and x[2] == y[2] and abs(x[1] - y[1]) <= .08 * y[1] for x, y in zip(p, q))
                for p, q in zip(now.pages, first.pages)))


def prepare(old: Path, new: Path, d: Path, **how: Unpack[How]) -> Result:
    """Fills the folder d, which has to be new or empty, and compares the versions. No edit has been compiled yet.

    Each version becomes one file there, old.tex and new.tex, with its inputs in place. What else a version reads, such as
    pictures and classes, TeX finds from the folder of its main file, where it runs. Nothing is written outside d.
    """
    for p in (old, new):
        if not p.is_file():
            raise Failure(f'{p}: no such file')
    if d.exists() and any(d.iterdir()):
        raise Failure(f'{d}: the work folder is not empty')
    d.mkdir(parents=True, exist_ok=True)
    d = d.resolve()
    text = {p: rough(p) for p in (old, new)}
    for p in (old, new):
        if not BODY.search(text[p]):
            raise Failure(f'{p}: no \\begin{{document}}')
    here, there = new.resolve().parent, old.resolve().parent
    tex = Tex(d, here, engine=how.get('engine') or engine_of(text[new], new))
    # Each version has a folder for what its runs write, which may be a file that the document writes and reads. The old one
    # looks into the folder of the new one only when it has no chapters beside it, or when TeX stops without that: a main file
    # that was put away alone, or a revision in git without the files that git does not follow.
    (d / 'before').mkdir()
    old_tex = Tex(d / 'before', there, () if guess(old, [there])[1] else [here], how.get('engine') or engine_of(text[old], old, tex.engine))
    tex.limit = old_tex.limit = CLEAN_LIMIT
    versions = Version(old_tex, 'before', old, how.get('old_bbl') or beside(old), here), Version(tex, 'clean', new, how.get('bbl') or beside(new))
    (before, flat), out = gather(versions)
    for version, p, x in (('old', old, before), ('new', new, flat)):
        if not BODY.search(x.text):
            raise Failure(f'{p}: \\begin{{document}} is in a file that amentex cannot put in its place')
        (d / f'{version}.tex').write_text(x.text, errors='surrogateescape')
    faults = [f'{", ".join(sorted(out))}: changed, and not compared, since the document reads it in a way that amentex does not follow'] if out else []
    if old_tex.also and (taken := sorted(versions[0].name(x) for x in before.files | old_tex.inputs('before') if x.is_relative_to(here) and not x.is_relative_to(there) and x.suffix.lower() not in PICTURES)):
        faults.append(f'{", ".join(taken)}: not found beside the old version, and taken from the new one')

    slowest = 0.0
    for _ in range(1 + tex.bibliography('clean')):  # a new bibliography needs one run more
        if found := tex.run('clean'):
            file, line, message, _ = found[0]
            where = f', at line {line} of the source with its inputs in place' if file.endswith('clean.tex') else f', in {file}' if line else ''
            raise DoesNotCompile(f'{new}: the new version does not compile by itself with {tex.engine}: {message}{where}')
        slowest = max(slowest, tex.took)
    tex.limit = old_tex.limit = max(LIMIT, SLACK * slowest)
    aux = old_aux(old_tex)
    # An old table that is printed again can have a picture that the new version does not have, or one that was converted. One
    # that the new version has with another ending is not taken, since TeX could find it in place of the new one.
    for left in [*old_tex.d.glob('before.*'), *old_tex.d.glob('*.pdf')]:
        if not (d / left.name).exists():
            shutil.copy(left, d)
    drawn = {Path(versions[1].name(x)).with_suffix('') for x in tex.inputs('clean')}
    for picture in old_tex.inputs('before'):
        name = versions[0].name(picture)
        if picture.suffix.lower() in PICTURES and not name.startswith('..') and Path(name).with_suffix('') not in drawn and not (here / name).exists():
            (to := d / 'gone' / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(picture, to)
            tex.also = [d / 'gone']
    fixed = fixed_labels(tex, flat.text)
    names = undefined(tex, before.text, flat.text)
    started = time.monotonic()
    marks, missing, extra = engine.compare(before.text, flat.text, how.get('style', 'line'), aux, how.get('deletions', True), names)
    r = Result(tex, before.text, flat.text, marks, missing, extra, fixed, round(time.monotonic() - started, 1), how.get('source_changes', False), deletions=how.get('deletions', True), faults=faults, flat=flat)
    gone, come = unexplained(r.old, r.new, marks, missing)
    r.faults += [f'words of the {which} version that changed and are neither marked nor listed: {said(words)}'
                 for which, words in (('old', gone if r.deletions else None), ('new', come)) if words]
    return r


def build(r: Result) -> None:
    """Compiles the marked file, lowers the edits that do not compile, adds the list of changes, and checks the pages."""
    fix = Repair(r.tex, r.new, r.marks, r.extra, r.fixed)
    fix.run()
    r.rounds, r.log = fix.rounds, fix.log
    r.errors, faults, r.pages = finish(r.tex, r.old, r.new, r.marks, r.missing, r.fixed, r.source_changes, r.deletions, r.flat)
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

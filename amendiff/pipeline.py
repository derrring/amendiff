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
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from functools import partial
from itertools import product
from pathlib import Path
from typing import NamedTuple, TypedDict, Unpack

from . import biblatex, engine, pdf, pictures
from .check import cited, said, unexplained
from .files import (
    ARGUMENT,
    NUMBERS,
    WATCH,
    Flat,
    Read,
    every_file,
    find,
    flatten,
    guess,
    names,
    reads,
    rough,
    shown,
    source,
)
from .marks import ADDED, DELETED, Colour, recoloured
from .pages import Step
from .proof import Proof
from .reader import BODY, Failure, without_comments
from .repair import Repair
from .report import entries, finish, in_preamble, number
from .tex import (
    BEFORE,
    CLEAN,
    LIMIT,
    MARKED,
    RERUN,
    Error,
    Numbers,
    Tex,
    Undefined,
    beside,
    engine_of,
    steady,
)

RESULTS = ('marked.pdf', 'marked.tex', 'changes.md', 'pictures-old.pdf', 'pictures-new.pdf')  # marked.tex reads the last two
CLEAN_LIMIT = 900  # seconds for one run of the new version by itself
PICTURES = ('.pdf', '.png', '.jpg', '.jpeg', '.eps', '.mps')
REFERENCES = 'references'  # the name of the .bbl file, which has the name of the job
SLACK = 3  # a later run is given this many times what the new version took by itself, and tex.LIMIT at least


class DoesNotCompile(Failure):
    """The new version has an error by itself, so an error of the marked file could not be laid on a mark."""


class How(TypedDict, total=False):
    style: str  # a name of marks.STYLES
    deletions: bool  # False: what was deleted is left out, and only what is new is marked
    bbl: Path | None  # the bibliography of the new version, when it is not the .bbl file beside its main file
    old_bbl: Path | None
    source_changes: bool  # True: the list in the PDF has what the text does not mark as well, as LaTeX source
    with_list: bool  # False: nothing stands behind the last page of the document, and only changes.md has the list
    colours: tuple[Colour, Colour] | None  # of what is new and of what was deleted; without them those of marks.MARKS
    engine: str | None  # a name of tex.ENGINES for both versions; without it each version tells (tex.engine_of)
    tell: Callable[[str], None]  # is called with what begins now, in a few words


@dataclass
class Result:
    """The marks of one document and what became of them."""
    tex: Tex  # its folder is the work folder
    old_tex: Tex
    old: str
    new: str
    marks: list[engine.Edit]
    missing: list[engine.Missing]
    extra: str
    numbers: Numbers  # of the labels, which the marked file has to keep
    old_again: bool  # the old version has to run once more to print its contents as they are
    compare_sec: float
    source_changes: bool = False  # as in How
    with_list: bool = True  # as in How
    rounds: int = 0
    log: list[Step] = field(default_factory=list)
    errors: list[Error] = field(default_factory=list)  # of the marked file as build() left it
    deletions: bool = True  # as in How
    faults: list[str] = field(default_factory=list)  # changes that no mark and no entry of the list tells, in words
    flat: Flat | None = None  # the new source with the files that its places came from
    colours: tuple[Colour, Colour] = (ADDED, DELETED)
    references: Callable[[], str] | None = None  # what the marked file reads as its .bbl file, by the levels of the marks
    pages: list[str] = field(default_factory=list)  # what is wrong on the pages of the marked PDF, in words
    tell: Callable[[str], None] = lambda what: None  # as in How

    @property
    def unmarked(self) -> int:
        """How many changes the PDF does not mark. In the preamble each line is one."""
        return len(in_preamble(self.old, self.new, self.deletions)) + sum(x.kind != 'note' for x in self.missing) + sum(not e.told for e in self.marks)


def left_beside(main: Path) -> dict[str, bytes]:
    """What the author's last run left for the next one, but for the bibliography, which bbl_of() finds."""
    return {e: content for e, content in beside(main).items() if e != 'bbl'}


def bbl_of(main: Path) -> Path | None:
    """The .bbl file that BibTeX or biber wrote for a main file."""
    bbl = main.with_suffix('.bbl')
    return bbl if bbl.exists() else None


class Version(NamedTuple):
    tex: Tex
    job: str
    main: Path
    bbl: Path | None
    start: Mapping[str, bytes]  # what a run left for the next one: that of the author, and then our own
    more: int  # how many runs may follow the first one until nothing changes
    spare: Path | None = None  # a folder to find files in when TeX stops without them

    def name(self, file: Path) -> str:
        """The name of a file as the main file can write it, but for a bibliography."""
        return REFERENCES if file.suffix == '.bbl' else self.path(file)

    def path(self, file: Path) -> str:
        home = next((x for x in (self.tex.home, *self.tex.also) if file.is_relative_to(x)), self.tex.home)
        return Path(os.path.relpath(file, home)).as_posix()


class Look(NamedTuple):
    """What a run of a source did."""
    seen: list[Read]
    read: set[Path]  # the files of the document that these name
    files: set[Path]  # all that it opened, if only to see whether they are there
    errors: int
    ended: bool  # not stopped by an error
    settled: bool  # another run would print the same, but for numbers of pages
    pages: list[list[tuple[str, float, tuple[float, ...]]]]  # the letters, sizes and colours, when they were asked for


def look(v: Version, text: str, letters: bool = False) -> Look:
    """Runs a source once, from the files that v.start keeps of an earlier run, and from no others of its job, since a
    document can read what any package wrote."""
    tex, pdf_file = v.tex, v.tex.d / f'{v.job}.pdf'
    for left in tex.d.glob(f'{v.job}.*'):
        left.unlink()
    tex.give(v.job, v.start)
    if v.bbl:
        shutil.copy(v.bbl, tex.d / f'{v.job}.bbl')
    (tex.d / f'{v.job}.tex').write_text(WATCH + text, errors='surrogateescape', encoding='utf-8')
    errors, files = len(tex.run(v.job)), tex.inputs(v.job) - {v.main.resolve()}
    log = (tex.d / f'{v.job}.log').read_text(errors='surrogateescape', encoding='utf-8')
    if (bbl := tex.d / f'{v.job}.bbl').exists() and bbl.name in log:
        files |= {bbl}
    seen, ended = reads(log), pdf_file.exists() and 'Output written' in log and 'Fatal error occurred' not in log and 'Emergency stop' not in log
    # A chapter of \include has an .aux file of its own, of which only LaTeX says whether it changed.
    settled = steady(v.start, tex.carried(v.job)) and not (tex.shares(v.job) and RERUN.search(log))
    return Look(seen, every_file(seen, files, tex.home), files, errors, ended, settled, printed(v) if ended and letters else [])


def printed(v: Version) -> list[list[tuple[str, float, tuple[float, ...]]]]:
    try:
        return [[(g.text, g.size, g.colour) for g in page.glyphs] for page in pdf.read(v.tex.d / f'{v.job}.pdf')]
    except pdf.Unreadable:  # finish() tells it
        return []


def begin(v: Version) -> tuple[Version, Look]:
    """The runs of a version as its author wrote it, until its numbers and its contents stay, and what the last of them began
    with. The first one begins with what the last run of the author left, if that is there: one run is enough then. It finds
    the bibliography that is missing, too, and a folder to look into."""
    x = look(v, source(v.main))
    if v.start and x.errors:  # what the author's run left can be cut off, or be of another engine
        v = v._replace(start={})
        x = look(v, source(v.main))
    if not x.ended and v.spare and not v.tex.also:
        v.tex.also = [v.spare]
        if (again := look(v, source(v.main))).ended:
            x = again
        else:
            v.tex.also = []
    if not v.bbl and v.tex.bibliography(v.job):  # which the next run reads
        v = v._replace(bbl=Path(shutil.copy(v.tex.d / f'{v.job}.bbl', v.tex.d / f'{REFERENCES}.bbl')), start=v.tex.carried(v.job), more=v.more - 1)
        x = look(v, source(v.main))
    while v.more > 0 and x.ended and not x.settled:
        v = v._replace(start=v.tex.carried(v.job), more=v.more - 1)
        x = look(v, source(v.main))
    if not x.ended:
        seen, files = guess(v.main, [v.tex.home, *v.tex.also])
        x = x._replace(seen=seen, files=x.files | files)
    return v, x._replace(pages=printed(v) if x.ended and x.files else [])


def gather(versions: Sequence[Version], ask: Callable[[str, str], object] = lambda old, new: None) -> tuple[list[Flat], set[str], list[Look]]:
    """Runs the job of each version, and gives the sources with the files that they read in their places, the names of those
    that stay out and differ, whatever they are, and the last run of each job, which was one of this source. Files go in only when
    both versions then do what they did before, and one that stays out of one version stays out of the other, where it would be
    deleted text or new text otherwise. Where TeX stops at an error, it does not say what comes after it, and the files are known from
    the text alone. ask: is told the two sources as soon as they are known."""
    with ThreadPoolExecutor() as pool:
        versions, first = zip(*pool.map(begin, versions))

    def left(k: int, flat: Flat) -> dict[str, bytes]:
        """The files that TeX opened and that are not in the source, but for the chapters that \\includeonly leaves out."""
        files = first[k].files
        chapters = {find(x.strip(), files, versions[k].tex.home) for x in re.findall(r'\\include\s*\{([^{}]*)\}', flat.text)}
        return {versions[k].name(x): x.read_bytes() for x in files - flat.files - (chapters - first[k].read) if x.suffix in ('.tex', '.bbl')}

    tried: dict[tuple[int, str], Look] = {}
    last = {k: (source(v.main), x) for k, (v, x) in enumerate(zip(versions, first))}  # what each job ran last
    for apart, (every, own) in product(((), (REFERENCES,)), ((True, False), (True, True), (False, False))):
        out = set(apart)
        while True:
            flat = [flatten(v.main, x.seen, {y for y in x.files if v.name(y) not in out}, every, own) for v, x in zip(versions, first)]
            if out == (out := out.union(*(left(k, x) for k, x in enumerate(flat)))):
                break
        ask(flat[0].text, flat[1].text)
        joined = [k for k, x in enumerate(flat) if len(x.files) > 1 and first[k].ended]
        todo = [k for k in joined if (k, flat[k].text) not in tried]
        with ThreadPoolExecutor() as pool:
            for k, x in zip(todo, pool.map(look, [versions[k] for k in todo], [flat[k].text for k in todo], [True] * len(todo))):
                last[k] = flat[k].text, x
                tried[k, flat[k].text] = x
        if all(same(tried[k, flat[k].text], first[k], flat[k]) for k in joined):
            break
    else:
        flat = [flatten(v.main, [], ()) for v in versions]
    for k, v in enumerate(versions):
        if last[k][0] != flat[k].text:
            last[k] = flat[k].text, look(v, flat[k].text)  # the next run reads what this one leaves
        (v.tex.d / f'{v.job}.tex').write_text(WATCH + flat[k].text, errors='surrogateescape', encoding='utf-8')
    a, b = (left(k, x) for k, x in enumerate(flat))
    # And what is no text, as a table of data, or a package of the author: one that both versions read under the same name.
    other = [{v.path(x): x for x in v.tex.inputs(v.job) - flat[k].files if x.suffix.lower() not in ('.tex', *PICTURES)} for k, v in enumerate(versions)]
    changed = {x for x in other[0].keys() & other[1].keys() if other[0][x].read_bytes() != other[1][x].read_bytes()}
    return flat, {x for x, _ in a.items() ^ b.items()} - {REFERENCES} | changed, [last[k][1]._replace(settled=x.settled) for k, x in enumerate(first)]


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


def references(d: Path, new: str, deletions: bool) -> biblatex.References | None:
    """The changes in the references of biblatex, from what the runs of both versions left in the folder."""
    if not all((d / f'{job}.bbl').exists() for job in (BEFORE, CLEAN)):
        return None
    numbers = cited(d, BEFORE, new), cited(d, CLEAN, new)
    if NUMBERS in (d / f'{CLEAN}.log').read_text(errors='replace', encoding='utf-8') and not all(numbers):
        return None  # each list has numbers of its own
    old_bbl, new_bbl = ((d / f'{job}.bbl').read_text(errors='surrogateescape', encoding='utf-8') for job in (BEFORE, CLEAN))
    return biblatex.compare(old_bbl, new_bbl, new, numbers, deletions)


def prepare(old: Path, new: Path, d: Path, **how: Unpack[How]) -> Result:
    """Fills the folder d, which has to be new or empty, and compares the versions. No edit has been compiled yet.

    Each version becomes one file there, TCold.tex and TCnew.tex, with its inputs in place. What else a version reads, such as
    pictures and classes, TeX finds from the folder of its main file, where it runs. Nothing is written outside d.
    """
    for p in (old, new, *(x for x in (how.get('old_bbl'), how.get('bbl')) if x)):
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
    (d / BEFORE).mkdir()
    old_tex = Tex(d / BEFORE, there, () if guess(old, [there])[1] else [here], how.get('engine') or engine_of(text[old], old, tex.engine))
    tex.limit = old_tex.limit = CLEAN_LIMIT
    tell = how.get('tell', Result.tell)
    tell('compiling the two versions')
    # The old version is run twice at most: its numbers are right then. When its contents are not, build() runs it once more.
    versions = (Version(old_tex, BEFORE, old, how.get('old_bbl') or bbl_of(old), left_beside(old), 1, here),
                Version(tex, CLEAN, new, how.get('bbl') or bbl_of(new), left_beside(new), 3))
    (d / 'TCprobe').mkdir()
    asking = Tex(d / 'TCprobe', here, engine=tex.engine)
    asking.limit = CLEAN_LIMIT
    with ThreadPoolExecutor(1) as pool:
        new_document = Undefined(asking, pool)
        new_document.ask(text[old] + (source(versions[0].bbl) if versions[0].bbl else ''), text[new])
        (before, flat), out, (old_run, new_run) = gather(versions, new_document.ask)
        styles = engine.of_styles(source(x) for x in sorted(old_tex.inputs(BEFORE)) if x.suffix in ('.sty', '.cls'))
        unknown = new_document.ask(before.text + ''.join(engine.needed(without_comments(before.text), styles).values()), flat.text).result()
    for version, p, x in (('old', old, before), ('new', new, flat)):
        if not BODY.search(x.text):
            raise Failure(f'{p}: \\begin{{document}} is in a file that amendiff cannot put in its place')
        (d / f'TC{version}.tex').write_text(x.text, errors='surrogateescape', encoding='utf-8')
    faults = [f'{", ".join(sorted(out))}: changed, and not compared, since the document reads it in a way that amendiff does not follow'] if out else []
    if old_tex.also and (taken := sorted(versions[0].name(x) for x in before.files | old_tex.inputs(BEFORE) if x.is_relative_to(here) and not x.is_relative_to(there) and x.suffix.lower() not in PICTURES)):
        faults.append(f'{", ".join(taken)}: not found beside the old version, and taken from the new one')

    old_tex.limit = max(LIMIT, SLACK * old_tex.took)
    slowest = tex.took
    if new_run.errors or not new_run.ended:
        for _ in range(3):
            if found := tex.run(CLEAN):
                file, line, message, behind = found[0]
                if file.endswith(f'{CLEAN}.tex'):
                    start = sum(len(x) + 1 for x in flat.text.split('\n')[:line - 1])
                    where = flat.place(max(flat.text.find(behind, start), start) + len(behind))  # a line can go on in another file
                else:
                    where = f'{file}:{line}' if line else ''
                raise DoesNotCompile(f'{new}: the new version does not compile by itself with {tex.engine}: {where}{": " * bool(where)}{message.rstrip(".")}' + f', behind "{behind[-40:].strip()}"' * bool(behind.strip()))
            slowest = max(slowest, tex.took)
            if not RERUN.search((d / f'{CLEAN}.log').read_text(errors='replace', encoding='utf-8')):
                break
    # What an error leaves of the old version is used too.
    aux = (old_tex.d / f'{BEFORE}.aux').read_text(errors='replace', encoding='utf-8') if (old_tex.d / f'{BEFORE}.aux').exists() else ''
    tex.limit = max(LIMIT, SLACK * slowest)
    for left in [*old_tex.d.glob(f'{BEFORE}.*'), *old_tex.d.glob('*.pdf')]:
        if not (d / left.name).exists():
            shutil.copy(left, d)
    # An old table that is printed again can have a picture that the new version does not have, or one that was converted. One
    # that the new version has with another ending is not taken, since TeX could find it in place of the new one.
    drawn = {Path(versions[1].name(x)).with_suffix(''): x for x in tex.inputs(CLEAN) if x.suffix.lower() in PICTURES}
    redrawn: dict[Path, str] = {}  # the pictures of the new version of which the old one has another under the same name
    for picture in old_tex.inputs(BEFORE):
        if picture.suffix.lower() not in PICTURES:
            continue
        name = versions[0].name(picture)
        if now := drawn.get(Path(name).with_suffix('')):
            if picture.read_bytes() != now.read_bytes() and pdf.picture(picture) != pdf.picture(now):
                redrawn[now] = versions[1].name(now)
        elif not name.startswith('..') and not (here / name).exists():
            (to := d / 'TCgone' / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(picture, to)
            tex.also = [d / 'TCgone']
    tex.runs += old_tex.runs + asking.runs
    started = time.monotonic()
    tell('comparing them')

    def names_one(source: str, files: Collection[Path]) -> bool:
        return any(m[1] and names(m[1], x) for m in ARGUMENT.finditer(source) for x in files)

    refs = references(d, flat.text, how.get('deletions', True))
    written: Callable[[], str] | None = None
    marks, missing, extra = engine.compare(before.text, flat.text, how.get('style', 'line'), aux, how.get('deletions', True), unknown, lambda source: names_one(source, redrawn), refs.moved if refs else None, styles)
    notes = [engine.Missing('note', f'the picture {name} changed', 0, shown(flat.text, x)) for x, name in sorted(redrawn.items(), key=lambda x: x[1])
             if not any(e.kind == 'picture' and names_one(e.come, [x]) for e in marks)]
    if refs:
        cited_old = {key for e in marks for p in e.pieces for key in re.findall(r'TCold:([^{},\]]+)', ' '.join(p.levels))} & refs.moved
        if refs.marks or cited_old:
            printed_new = (d / f'{CLEAN}.bbl').read_text(errors='surrogateescape', encoding='utf-8')
            written = partial(refs.written, printed_new, cited_old)
            tex.bbl[MARKED] = written()
            marks += refs.marks
            extra += biblatex.MARKS
    colours = how.get('colours')
    r = Result(tex, old_tex, before.text, flat.text, marks, missing + notes, extra + (recoloured(*colours) if colours else ''), Numbers(tex, flat.text), old_run.ended and not old_run.settled, round(time.monotonic() - started, 1), how.get('source_changes', False), how.get('with_list', True), tell=tell, deletions=how.get('deletions', True), faults=faults, flat=flat, colours=colours or (ADDED, DELETED), references=written)
    gone, come = unexplained(r.old, r.new, [e for e in marks if e.kind != 'entry'], missing)
    r.faults += [f'words of the {which} version that changed and are neither marked nor listed: {said(words)}'
                 for which, words in (('old', gone if r.deletions else None), ('new', come)) if words]
    return r


def build(r: Result) -> None:
    """Compiles the marked file, lowers the edits that do not compile, adds the list of changes, and checks the pages."""
    r.tell(f'compiling the new version with {len(r.marks)} marks')
    try:
        proof = Proof(r.tex.d, r.colours, r.deletions)
    except pdf.Unreadable:  # finish() tells it
        proof = None
    for e in engine.keys(r.new, r.marks):
        e.drop()
    fix = Repair(r.tex, r.new, r.marks, r.extra, r.numbers, r.tell, r.with_list, proof, r.references)
    for e in r.marks:
        e.at_end = r.with_list
    drawn = [e for e in r.marks if e.kind == 'picture' and e.at_end]
    olds = {e.number: (e.old_at, e.gone) for e in drawn if e.old_at >= 0}
    news = {e.number: (e.at, e.come) for e in drawn if e.come}

    def old_version() -> dict[int, pictures.Shot]:
        """Its last runs, for what it prints: the pictures, and its own pages."""
        shots = pictures.take(r.old_tex, r.old, 'old', BEFORE, olds) if olds else {}
        if r.old_again:
            r.old_tex.run(BEFORE)
            for ending in ('pdf', 'log'):  # its pages, and where the text stands on them
                if (left := r.old_tex.d / f'{BEFORE}.{ending}').exists():
                    shutil.copy(left, whole := r.tex.d / f'{BEFORE}-again.{ending}')
                    whole.replace(r.tex.d / left.name)  # at once, since the log is read meanwhile
        return shots

    found = entries(r.new, r.marks, r.missing, r.tex.d, r.flat, {})[0] if r.with_list else []
    with ThreadPoolExecutor() as pool:
        old = pool.submit(old_version)
        if proof:
            proof.settled = old.result
        pages = pool.submit(number, r.tex, r.new, r.marks, r.extra, found)
        if alone := r.tex.shares(CLEAN):
            wait([pages])
        new = pool.submit(pictures.take, r.tex, r.new, 'new', CLEAN, news) if news else None
        if alone and new:
            wait([new])
        fix.run()
        plainly = pages.result()
        for e in drawn:
            e.old_shot, e.new_shot = (x.result().get(e.number) if x else None for x in (old, new))
        old.result()
    r.tex.runs += bool(olds) + r.old_again
    if any(e.old_shot for e in drawn):
        shutil.copy(r.old_tex.d / 'pictures-old.pdf', r.tex.d)
    r.rounds, r.log = fix.rounds, fix.log
    r.tell('reading the pages, and compiling the list of changes')
    r.errors, faults, r.pages = finish(r.tex, r.old, r.new, r.marks, r.missing, r.numbers, r.source_changes, r.with_list, r.deletions, r.flat, fix.runs, r.colours, proof, fix.pages.left if fix.pages else [], plainly)
    r.faults += faults
    if lacking := re.findall(r'(?m)^TCMISSING (\S+)$', (r.tex.d / f'{MARKED}.log').read_text(errors='replace', encoding='utf-8')):
        r.faults.append(f'biblatex has no command {", ".join(f"{chr(92)}{x}" for x in lacking)}, which the marks of the references need: they can be missing or wrong')
    if (r.faults or r.pages) and (changes := r.tex.d / 'changes.md').exists():
        with changes.open('a', encoding='utf-8') as f:
            f.write('\n## To check by eye\n\n' + ''.join(f'- {x}\n' for x in r.faults + r.pages))
    for left in [*r.tex.d.glob(f'{MARKED}.*')]:  # what the author gets has a plain name
        left.rename(left.with_name(left.name.removeprefix('TC')))


def mark(old: Path, new: Path, d: Path, **how: Unpack[How]) -> Result:
    """The whole way, in the folder d: marked.pdf, marked.tex and changes.md are left there."""
    r = prepare(old, new, d, **how)
    build(r)
    return r


def run(old: Path, new: Path, out: Path, **how: Unpack[How]) -> Result:
    """mark() in a temporary folder, with the results copied to the folder `out`. The work folder is gone afterwards."""
    there = next(x for x in (out.absolute(), *out.absolute().parents) if os.path.exists(x))
    if not there.is_dir() or not os.access(there, os.W_OK):
        raise Failure(f'{out}: the results cannot be written there, since {there} is {"a folder without write access" if there.is_dir() else "a file"}')
    with tempfile.TemporaryDirectory() as t:
        r = mark(old, new, Path(t) / 'work', **how)
        out.mkdir(parents=True, exist_ok=True)
        for f in (*RESULTS, *['marked.bbl'] * bool(r.tex.bbl)):
            if (r.tex.d / f).exists():
                shutil.copy(r.tex.d / f, out / f)
    return r

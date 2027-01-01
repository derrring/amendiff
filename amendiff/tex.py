"""Running TeX and reading what it leaves: errors, labels, pages, and which commands a document defines."""
from __future__ import annotations

import glob
import gzip
import os
import re
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import Executor, Future
from pathlib import Path

from .reader import BODY, Failure, begin_document, without_comments

# The jobs, whose files are in the work folder: the old version, the new one, that with the pages of the changes, and the marked one.
# TeX looks there before it looks beside the document, which can have a file of any plain name.
BEFORE, CLEAN, NUMBERED, MARKED = 'TCbefore', 'TCclean', 'TCnumbered', 'TCmarked'
Error = tuple[str, int, str, str]  # file, line, message, and the text of the line before the place of the error
NOT_CARRIED = {'tex', 'pdf', 'xdv', 'log', 'blg', 'fls', 'fdb_latexmk', 'synctex.gz', 'synctex', 'bcf', 'run.xml'}  # any other file of a job can be read by its next run
RERUN = re.compile(r'Rerun (?:to|LaTeX)|may have changed')  # how LaTeX and packages ask for one run more
# The lines of an .aux file that count pages, print nothing (the bookmarks of a PDF, and which .bbl file biblatex read), or are
# compared elsewhere: an entry of a list, which has a file of its own. In the marked file its citations and the places on its pages
# are others too.
PASSING = r'@writefile|relax|gdef ?\\@abspage@last|setcounter\{page\}|abx@aux@page|abx@aux@read@bbl|BKM@entry|newlabel\{[^}]*\}\{\{\\caption@xref'
IN_MARKED = r'citation|abx@aux@|pgfsyspdfmark|zref@newlabel'
GROUP = r'\{(?:[^{}]|\{[^{}]*\})*\}'
LABEL_PAGE = re.compile(rf'(?m)^(\\newlabel\{{[^}}]*\}}\{{{GROUP}){GROUP}(.*?)(?:(\{{[\w*]+)\.[^{{}}]*\}}\{{\}}\}})?$')  # and the count in the name of the place
ENTRY_PAGE = re.compile(r'\{[ivxlcdmIVXLCDM\d]+\}(?=(?:\{[^{}]*\})?%?\s*$)', re.MULTILINE)
CONTROL = 'TCnosuchcommand'  # a name that no document defines shows that the test works: without it in the answer, the answer is not used
ALONE = threading.Lock()  # held while biber runs, which unpacks itself when it starts for the first time
LIMIT = 90  # seconds for one run, unless the document is known to need more
# The programs that TeX may call, among those that TeX Live allows by default: to convert an .eps picture, to colour the
# code of minted, and to find a file or a setting. The packages that call the first two are led to the work folder.
PROGRAMS = 'repstopdf,latexminted,kpsewhich'
# Read by the package that calls repstopdf. A converted picture goes to the work folder, under a name made from its path,
# and what a document says about either is not heard.
EPS = r'''\RequirePackage{keyval,pdftexcmds}
\def\ETE@outdir{%s/}\def\ETE@suffix{-\pdf@mdfivesum{\SourceFile}}
\define@key{ETE}{outdir}{}\define@key{ETE}{suffix}{}
'''
ENGINES = {'pdflatex': 'pdfTeX', 'xelatex': 'XeTeX', 'lualatex': 'Lua(?:HB)?TeX'}  # and what each calls itself in a log
# What a preamble loads that pdfLaTeX does not have, or, with ctex, has only on some systems. XeLaTeX is taken for what
# works with both other engines.
ONLY_LUA = re.compile(r'\\directlua(?![A-Za-z])|\\documentclass\s*(?:\[[^\]]*\])?\s*\{ltj\w+\}|\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]*\])?\s*\{[^}]*\b(?:luacode|luatexja[\w-]*|lua-ul|luamplib)\b')
NOT_PDF = re.compile(r'\\documentclass\s*(?:\[[^\]]*\])?\s*\{ctex\w+\}|\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]*\])?\s*\{[^}]*\b(?:fontspec|unicode-math|polyglossia|mathspec|xeCJK|xltxtra|ctex)\b')


def engine_of(source: str, main: Path, other: str | None = None) -> str:
    """The engine that a document is written for: what its author names in a line such as % !TEX program = xelatex, else
    what wrote the .log file beside its main file, else the engine of the other version, when that is known, else what
    its packages need, else pdfLaTeX."""
    if m := re.search(r'(?im)^\s*%\s*!\s*TeX\s+(?:TS-)?program\s*=\s*(pdf|xe|lua)latex', source):
        return m[1].lower() + 'latex'
    log = main.with_suffix('.log')
    if log.exists():
        with log.open(errors='replace', encoding='utf-8') as lines:
            first = lines.readline()
        for engine, name in ENGINES.items():
            if re.match(f'This is {name}[, ]', first):
                return engine
    if other:
        return other
    body = BODY.search(source)
    head = without_comments(source[:body.start(1)] if body else source)
    return 'lualatex' if ONLY_LUA.search(head) else 'xelatex' if NOT_PDF.search(head) else 'pdflatex'


class Tex:
    """TeX for one version of a document.

    It runs in `home`, the folder of the version's main file, so that a path in the source means what it means when the
    author compiles it; a path that begins with ./ is not looked up anywhere else. The jobs are files of the work folder
    `d`, and every file that a run writes goes there. `also` are further folders to find a file in.
    """

    def __init__(self, d: Path, home: Path, also: Sequence[Path] = (), engine: str = 'pdflatex') -> None:
        self.d, self.home, self.also, self.engine = d, home, also, engine
        self.limit: float = LIMIT
        self.took = 0.0  # seconds of the last run
        self.runs = 0
        self.bbl: dict[str, str] = {}  # the .bbl file of a job that has not that of the version it is made from
        (d / 'epstopdf.cfg').write_text(EPS % d.as_posix(), encoding='utf-8')

    @property
    def env(self) -> dict[str, str]:
        # After these come the user's own search paths. An empty entry stands for the paths of the installation. The work folder
        # is first, as it is for TeX, which looks there for a full name only: not for \input{gen}, where the document writes
        # gen.tex, and XeTeX not for a picture. BibTeX reads the .bib file there that biblatex writes for it.
        folders = os.pathsep.join([str(self.d), '.', *(str(x) for x in self.also), ''])
        paths = {name: folders + os.environ.get(name, '') for name in ('TEXINPUTS', 'BIBINPUTS', 'BSTINPUTS')}
        # BibTeX writes to an absolute path only when it is below TEXMFOUTPUT.
        return dict(os.environ, **paths, max_print_line='10000', openout_any='p', TEXMFOUTPUT=str(self.d), shell_escape_commands=PROGRAMS)

    def run(self, job: str, draft: bool = False, halt: bool = False, synctex: bool = False) -> list[Error]:
        """The errors of one run; [] when it ended without any. draft: no PDF is written. halt: the run ends at the first
        error. synctex: the places of the lines are written too, for pages()."""
        how = ['-shell-restricted', '-file-line-error', '-interaction=nonstopmode', '-recorder', f'-output-directory={self.d}']
        how += ['-no-pdf' if self.engine == 'xelatex' else '-draftmode'] * draft + ['-halt-on-error'] * halt + ['-synctex=1'] * synctex
        command = [self.engine, *how, str(self.d / f'{job}.tex')]
        self.runs += 1
        left = self.carried(job)
        started = time.monotonic()
        try:
            subprocess.run(command, cwd=self.home, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self.limit, check=False)
        except subprocess.TimeoutExpired:
            return [('timeout', 0, 'timeout', '')]
        except FileNotFoundError:
            raise Failure(f'{self.engine} was not found; amendiff needs a TeX installation') from None
        self.took = time.monotonic() - started
        log = (self.d / f'{job}.log').read_text(errors='replace', encoding='utf-8')
        if (m := re.search(r"I can't write on file `\"?(.+)/[^/]*'", log)) and '..' not in m[1] and not (self.d / m[1]).exists():
            (self.d / m[1]).mkdir(parents=True)  # TeX makes no folder, and \\include writes beside the name of its file
            self.give(job, left)  # this run emptied the contents before it stopped
            return self.run(job, draft, halt, synctex)
        lines = log.split('\n')
        found: list[Error] = []
        for k, text in enumerate(lines):
            if m := re.match(r'((?:[A-Za-z]:(?=[\\/]))?\S[^\n:]*?):(\d+): (.*)$', text):  # on Windows a path has a colon behind its drive
                # TeX prints the line up to the place of the error some lines further down, after "l." and the line number.
                mark = f'l.{m[2]} '
                before = next((x[len(mark):] for x in lines[k + 1:k + 40] if x.startswith(mark)), '')
                found.append((m[1], int(m[2]), m[3], before.removeprefix('...')))
        found = found or [('?', 0, x, '') for x in re.findall(r'^! (.*)', log, re.MULTILINE)]
        if found or draft:
            return found
        # \pdfoutput=0 gives a DVI file, \nofiles no .aux file, which has the numbers of the labels.
        needed = {'no PDF': 'Output written' in log and (self.d / f'{job}.pdf').exists(), 'no .aux file': (self.d / f'{job}.aux').exists()}
        return [('?', 0, x, '') for x, there in needed.items() if not there][:1]

    def inputs(self, job: str) -> set[Path]:
        """The files of the document that a run read, without those that it writes itself, as the .aux file of a chapter, which the
        author's last run left. What TeX found in the installation has a full path in its record."""
        record = self.d / f'{job}.fls'
        lines = record.read_text(errors='surrogateescape', encoding='utf-8') if record.exists() else ''
        written = {self.home / Path(x).relative_to(self.d) for x in re.findall(r'(?m)^OUTPUT (.+)$', lines) if Path(x).is_relative_to(self.d)}
        return {f for x in set(re.findall(r'(?m)^INPUT (.+)$', lines)) if not (f := (self.home / x).resolve()).is_relative_to(self.d) and f not in written and f.is_file()  # and no program
                and (not Path(x).is_absolute() or any(f.is_relative_to(y) for y in (self.home, *self.also)))}

    def shares(self, job: str) -> bool:
        """Whether a run wrote a file that has not the name of its job, as \\include and the package comment do. Another run of
        the document in this folder writes it too, so the two cannot go at the same time."""
        record = self.d / f'{job}.fls'
        written = re.findall(r'(?m)^OUTPUT (.+)$', record.read_text(errors='surrogateescape', encoding='utf-8')) if record.exists() else []
        return any(Path(x).is_relative_to(self.d) and not Path(x).name.startswith(job) for x in written)

    def bibliography(self, job: str) -> bool:
        """Runs biber or BibTeX when the first run of a job asked for one and the job has no .bbl file. Whether there is
        a new .bbl file, which the next run reads."""
        aux, bbl = self.d / f'{job}.aux', self.d / f'{job}.bbl'
        if bbl.exists():
            return False
        if (self.d / f'{job}.bcf').exists():
            command = ['biber', '--quiet', f'--output-directory={self.d}', str(self.d / job)]
        elif aux.exists() and '\\bibdata{' in aux.read_text(errors='replace', encoding='utf-8'):
            command = ['bibtex', '-terse', str(self.d / job)]
        else:
            return False
        try:
            with ALONE:
                subprocess.run(command, cwd=self.home, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self.limit, check=False)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
        return bbl.exists()

    def carried(self, job: str) -> dict[str, bytes]:
        """What the last run of a job left for the next one, by the ending."""
        return beside(self.d / f'{job}.tex')

    def give(self, job: str, files: Mapping[str, bytes]) -> None:
        """Puts these files in the place of what an earlier run of the job left for the next one."""
        for e in self.carried(job):
            (self.d / f'{job}.{e}').unlink()
        for e, content in files.items():
            (self.d / f'{job}.{e}').write_bytes(content)

    def start(self, job: str, like: str = CLEAN) -> None:
        """Gives a job the auxiliary files of another one, so that its first run sets the contents, the references and the
        bibliography as that one did, whatever an earlier run of the job left. The job has its own .bbl file if `bbl` says so."""
        self.give(job, self.carried(like))
        if job in self.bbl:
            (self.d / f'{job}.bbl').write_text(self.bbl[job], errors='surrogateescape', encoding='utf-8')


def steady(read: Mapping[str, bytes], left: Mapping[str, bytes], marked: bool = False) -> bool:
    """Whether the next run of a job would print what this one printed, but for numbers of pages: whether it would read the same
    files. marked: this one read what the clean version left."""
    passing = re.compile(rf'(?m)^\\(?:{PASSING}{"|" + IN_MARKED if marked else ""}).*\n?')

    def clear(e: str, s: str) -> object:
        # A float moves among the lines of an .aux file with its page.
        return sorted(filter(None, LABEL_PAGE.sub(r'\1\2\3', passing.sub('', s)).split('\n'))) if e == 'aux' else ENTRY_PAGE.sub('', s)

    # The bookmarks of hyperref print nothing, and no run writes a .bbl file.
    return all(clear(e, read.get(e, b'').decode(errors='replace').replace('\r\n', '\n')) == clear(e, left.get(e, b'').decode(errors='replace').replace('\r\n', '\n')) for e in (read.keys() | left.keys()) - {'out', 'bbl'})


def beside(main: Path) -> dict[str, bytes]:
    """The files beside a source that a run of it left there for the next one, by the ending, but no large ones."""
    found = ((f.name[len(main.stem) + 1:], f) for f in main.parent.glob(f'{glob.escape(main.stem)}.*'))
    return {e: f.read_bytes() for e, f in found if e not in NOT_CARRIED and f.is_file() and f.stat().st_size < 1 << 22}


def count(log: Path) -> int:
    """How many pages a run wrote."""
    m = re.search(r'Output written on .*? \((\d+) page', log.read_text(errors='replace', encoding='utf-8'), re.DOTALL)
    return int(m[1]) if m else 0


def labels(aux: Path) -> dict[str, str]:
    """The number of each label, without the entries that change with the line or repeat another one."""
    found = re.findall(r'\\newlabel\{([^}]+)\}\{\{((?:[^{}]|\{[^{}]*\})*)\}', aux.read_text(errors='replace', encoding='utf-8')) if aux.exists() else []
    return {k: v for k, v in found if 'caption@xref' not in v and not k.endswith('@cref')}


def fixed_labels(tex: Tex, new: str) -> dict[str, str]:
    """The labels of the clean version whose number the marked file has to keep. A number that is two more with two pages
    before the document counts pages, as that of `totpages` does, and marks add pages. Two keep left and right pages."""
    good, body = labels(tex.d / f'{CLEAN}.aux'), begin_document(new)
    tex.start('TCpaged')
    (tex.d / 'TCpaged.tex').write_text(f'{new[:body.end(1)]}\\null\\clearpage\\null\\clearpage {new[body.end(1):]}', errors='surrogateescape', encoding='utf-8')
    tex.run('TCpaged', draft=True)
    paged = labels(tex.d / 'TCpaged.aux')
    return {k: v for k, v in good.items() if not v.isdecimal() or paged.get(k) != str(int(v) + 2)}


class Numbers:
    """The labels of the clean version, whose numbers the marked file has to keep. Whether one counts pages is asked of TeX when
    a number is another one, and not before, since it takes a run."""

    def __init__(self, tex: Tex, new: str) -> None:
        self.tex, self.new, self.kept, self.asked = tex, new, labels(tex.d / f'{CLEAN}.aux'), False

    def wrong(self, now: dict[str, str], right: dict[str, str] | None = None) -> list[str]:
        """The labels that have another number now than they had in the clean version, or in `right`."""
        right = self.kept if right is None else right
        bad = [k for k in self.kept if now.get(k) != right.get(k)]
        if not self.asked and any(self.kept[k].isdecimal() for k in bad):
            self.asked, self.kept = True, fixed_labels(self.tex, self.new)
            bad = [k for k in bad if k in self.kept]
        return bad


def question(old: str, new: str) -> str:
    """The preamble of the new document, which tells the commands of the old version that it does not define; '' when there is
    nothing to ask."""
    was, now = (set(re.findall(r'\\([A-Za-z]+)', without_comments(x))) for x in (old, new))
    names = was - now
    body = BODY.search(new)
    if not names or not body:
        return ''
    # \@ifundefined would say it of \relax, and of each command that means the same.
    tests = ''.join(f'\\ifcsname {x}\\endcsname\\else\\typeout{{TCUNDEFINED {x}}}\\fi%\n' for x in sorted(names | {CONTROL}))
    # The package algorithmic defines its commands in its environment only.
    inside = f'\\begin{{algorithmic}}\\item[]\n{tests}\\end{{algorithmic}}\n' if '\\begin{algorithmic}' in new else ''
    return f'{new[:body.end(1)]}\n\\makeatletter\n{tests}\\typeout{{TCINSIDE}}\n{inside}\\makeatother\n\\end{{document}}\n'


def undefined(tex: Tex, asked: str) -> frozenset[str]:
    """The answer to question(), in one run."""
    if not asked:
        return frozenset()
    (tex.d / 'TCprobe.tex').write_text(asked, errors='surrogateescape', encoding='utf-8')
    tex.run('TCprobe', draft=True)
    first, _, second = (tex.d / 'TCprobe.log').read_text(errors='replace', encoding='utf-8').partition('TCINSIDE')
    found, there = (set(re.findall(r'(?m)^TCUNDEFINED (\S+)$', part)) for part in (first, second))
    found &= there if CONTROL in there else found
    return frozenset(found - {CONTROL}) if CONTROL in found else frozenset()


class Undefined:
    """Which commands of the old version the new document does not define. TeX is asked beside other runs, as soon as the texts are
    known, and again only for what no earlier question had."""

    def __init__(self, tex: Tex, pool: Executor) -> None:
        self.tex, self.pool = tex, pool
        self.asked: list[tuple[set[str], Future[frozenset[str]]]] = []

    def ask(self, old: str, new: str) -> Future[frozenset[str]]:
        lines = set((asked := question(old, new)).split('\n'))
        for before, answer in self.asked:
            if lines <= before:
                return answer
        self.asked.append((lines, answer := self.pool.submit(undefined, self.tex, asked)))
        return answer


def overfull(log: Path) -> list[tuple[int, int, float]]:
    """The boxes that are too wide: first line, last line, and by how many points."""
    found = re.findall(r'Overfull \\hbox \(([\d.]+)pt too wide\) (?:detected at line (\d+)|in \w+ at lines (\d+)--(\d+))', log.read_text(errors='replace', encoding='utf-8')) if log.exists() else []
    return [(int(a or b), int(a or c), float(x)) for x, a, b, c in found]


def pages(d: Path, job: str) -> dict[int, int]:
    """The first page on which each line of the source shows.

    TeX puts the head and the foot around a page while it reads on, and SyncTeX gives them the line that is read then, which
    can be of the next page. All boxes that are made at that moment have this line, and LuaTeX gives it to the kerns of older
    boxes too. So this line counts only in a horizontal box that has it as well, inside of a vertical one that holds something
    of another line, as the text of the page does."""
    f = d / f'{job}.synctex.gz'
    if not f.exists():
        return {}
    out: dict[int, int] = {}
    around: dict[int, int] = {}  # the lines that only a head or a foot has
    page, tag = 0, ''
    outer = ''  # the file and the line of the box that is the page
    boxes: list[tuple[bool, set[int], str]] = []  # each open box: does it hold another line, its lines that do not count yet, its kind
    with gzip.open(f, 'rt', errors='replace', encoding='utf-8') as lines:
        for line in lines:
            if line.startswith('Input:'):
                _, number, name = line.rstrip('\n').split(':', 2)
                tag = number if name.endswith(f'{job}.tex') else tag
            elif line[0] == '{':
                page, outer, boxes = int(line[1:]), '', [(False, set(), '')]
            elif line[0] in '])' and len(boxes) > 1:
                holds, waiting, _ = boxes.pop()
                if holds:
                    out |= {x: page for x in waiting if x not in out}
                else:
                    boxes[-1][1].update(waiting)
            elif line[0] == '}' and boxes:
                around |= {x: page for x in boxes[0][1] if x not in around}
            elif m := re.match(r'[xkg$hvr\[(](\d+),(\d+):', line):
                here = f'{m[1]},{m[2]}'
                outer = outer or here
                if boxes and here != outer and boxes[-1][2] != '(':
                    boxes[-1] = (True, *boxes[-1][1:])
                if line[0] in '[(':
                    boxes.append((False, set(), line[0] if here == outer else ''))
                elif line[0] != 'r' and m[1] == tag:
                    if here != outer:
                        out.setdefault(int(m[2]), page)
                    elif boxes and boxes[-1][2] == '(':
                        boxes[-1][1].add(int(m[2]))
    return around | out

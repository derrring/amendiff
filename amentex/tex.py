"""Running TeX and reading what it leaves: errors, labels, pages, and which commands a document defines."""
from __future__ import annotations

import gzip
import os
import re
import shutil
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path

from .reader import BODY, Failure, begin_document, without_comments

Error = tuple[str, int, str, str]  # file, line, message, and the text of the line before the place of the error
CARRIED = ('aux', 'toc', 'lof', 'lot', 'loa', 'lol', 'out', 'bbl')  # what a run reads back of the run before it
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
        with log.open(errors='replace') as lines:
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
        (d / 'epstopdf.cfg').write_text(EPS % d.as_posix())

    @property
    def env(self) -> dict[str, str]:
        # After these come the user's own search paths. An empty entry stands for the paths of the installation. BibTeX
        # reads the .bib file that biblatex writes for it into the work folder.
        folders = os.pathsep.join(['.', *(str(x) for x in self.also), ''])
        paths = {name: first + os.environ.get(name, '') for name, first in (('TEXINPUTS', folders), ('BIBINPUTS', f'{self.d}{os.pathsep}{folders}'), ('BSTINPUTS', folders))}
        # BibTeX writes to an absolute path only when it is below TEXMFOUTPUT.
        return dict(os.environ, **paths, max_print_line='10000', openout_any='p', TEXMFOUTPUT=str(self.d), shell_escape_commands=PROGRAMS)

    def run(self, job: str, draft: bool = False, halt: bool = False, synctex: bool = False) -> list[Error]:
        """The errors of one run; [] when it ended without any. draft: no PDF is written. halt: the run ends at the first
        error. synctex: the places of the lines are written too, for pages()."""
        how = ['-shell-restricted', '-file-line-error', '-interaction=nonstopmode', '-recorder', f'-output-directory={self.d}']
        how += ['-no-pdf' if self.engine == 'xelatex' else '-draftmode'] * draft + ['-halt-on-error'] * halt + ['-synctex=1'] * synctex
        command = [self.engine, *how, str(self.d / f'{job}.tex')]
        self.runs += 1
        started = time.monotonic()
        try:
            subprocess.run(command, cwd=self.home, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self.limit, check=False)
        except subprocess.TimeoutExpired:
            return [('timeout', 0, 'timeout', '')]
        except FileNotFoundError:
            raise Failure(f'{self.engine} was not found; amentex needs a TeX installation') from None
        self.took = time.monotonic() - started
        log = (self.d / f'{job}.log').read_text(errors='replace')
        if (m := re.search(r"I can't write on file `\"?(.+)/[^/]*'", log)) and '..' not in m[1] and not (self.d / m[1]).exists():
            (self.d / m[1]).mkdir(parents=True)  # TeX makes no folder, and \\include writes beside the name of its file
            return self.run(job, draft, halt, synctex)
        lines = log.split('\n')
        found: list[Error] = []
        for k, text in enumerate(lines):
            if m := re.match(r'(\S[^\n:]*?):(\d+): (.*)$', text):
                # TeX prints the line up to the place of the error some lines further down, after "l." and the line number.
                mark = f'l.{m[2]} '
                before = next((x[len(mark):] for x in lines[k + 1:k + 40] if x.startswith(mark)), '')
                found.append((m[1], int(m[2]), m[3], before.removeprefix('...')))
        found = found or [('?', 0, x, '') for x in re.findall(r'^! (.*)', log, re.MULTILINE)]
        return found or ([] if draft or 'Output written' in log else [('?', 0, 'no PDF', '')])

    def inputs(self, job: str) -> set[Path]:
        """The files of the document that a run read. What TeX found in the installation has a full path in its record."""
        record = self.d / f'{job}.fls'
        names = re.findall(r'(?m)^INPUT (.+)$', record.read_text(errors='surrogateescape')) if record.exists() else []
        return {f for x in set(names) if not (f := (self.home / x).resolve()).is_relative_to(self.d)
                and (not Path(x).is_absolute() or any(f.is_relative_to(y) for y in (self.home, *self.also)))}

    def shares(self, job: str) -> bool:
        """Whether a run wrote a file that has not the name of its job, as \\include and the package comment do. Another run of
        the document in this folder writes it too, so the two cannot go at the same time."""
        record = self.d / f'{job}.fls'
        written = re.findall(r'(?m)^OUTPUT (.+)$', record.read_text(errors='surrogateescape')) if record.exists() else []
        return any(Path(x).is_relative_to(self.d) and not Path(x).name.startswith(job) for x in written)

    def bibliography(self, job: str) -> bool:
        """Runs biber or BibTeX when the first run of a job asked for one and the job has no .bbl file. Whether there is
        a new .bbl file, which the next run reads."""
        aux, bbl = self.d / f'{job}.aux', self.d / f'{job}.bbl'
        if bbl.exists():
            return False
        if (self.d / f'{job}.bcf').exists():
            command = ['biber', '--quiet', f'--output-directory={self.d}', str(self.d / job)]
        elif aux.exists() and '\\bibdata{' in aux.read_text(errors='replace'):
            command = ['bibtex', '-terse', str(self.d / job)]
        else:
            return False
        try:
            subprocess.run(command, cwd=self.home, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self.limit, check=False)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
        return bbl.exists()

    def start(self, job: str, like: str = 'clean') -> None:
        """Gives a job the auxiliary files of another one, so that its first run sets the contents, the references and the
        bibliography as that one did, whatever an earlier run of the job left."""
        for e in CARRIED:
            source, to = self.d / f'{like}.{e}', self.d / f'{job}.{e}'
            if source.exists():
                shutil.copy(source, to)
            else:
                to.unlink(missing_ok=True)


def count(log: Path) -> int:
    """How many pages a run wrote."""
    m = re.search(r'Output written on .*? \((\d+) page', log.read_text(errors='replace'), re.DOTALL)
    return int(m[1]) if m else 0


def labels(aux: Path) -> dict[str, str]:
    """The number of each label, without the entries that change with the line or repeat another one."""
    found = re.findall(r'\\newlabel\{([^}]+)\}\{\{((?:[^{}]|\{[^{}]*\})*)\}', aux.read_text(errors='replace')) if aux.exists() else []
    return {k: v for k, v in found if 'caption@xref' not in v and not k.endswith('@cref')}


def fixed_labels(tex: Tex, new: str) -> dict[str, str]:
    """The labels of the clean version whose number the marked file has to keep. A number that is two more with two pages
    before the document counts pages, as that of `totpages` does, and marks add pages. Two keep left and right pages."""
    good, body = labels(tex.d / 'clean.aux'), begin_document(new)
    tex.start('paged')
    (tex.d / 'paged.tex').write_text(f'{new[:body.end(1)]}\\null\\clearpage\\null\\clearpage {new[body.end(1):]}', errors='surrogateescape')
    tex.run('paged', draft=True)
    paged = labels(tex.d / 'paged.aux')
    return {k: v for k, v in good.items() if not v.isdecimal() or paged.get(k) != str(int(v) + 2)}


def old_aux(tex: Tex) -> str:
    """The .aux file of the old version, of which before.tex was run once; what an error leaves of it is used too. The last
    run leaves its pages in before.pdf."""
    d = tex.d
    if tex.bibliography('before'):
        tex.run('before', draft=True)
    tex.run('before')
    return (d / 'before.aux').read_text(errors='replace') if (d / 'before.aux').exists() else ''


def undefined(tex: Tex, old: str, new: str) -> frozenset[str]:
    """The commands of the old version that the new document does not define. TeX is asked, in one run of the preamble."""
    names = set(re.findall(r'\\([A-Za-z]+)', old)) - set(re.findall(r'\\([A-Za-z]+)', new))
    body = BODY.search(new)
    if not names or not body:
        return frozenset()
    # A name that no document defines shows that the test works: without it in the answer, the answer is not used.
    control = 'TCnosuchcommand'
    tests = ''.join(f'\\@ifundefined{{{x}}}{{\\typeout{{TCUNDEFINED {x}}}}}{{}}%\n' for x in sorted(names | {control}))
    d = tex.d
    # The package algorithmic defines its commands in its environment only.
    inside = f'\\begin{{algorithmic}}\\item[]\n{tests}\\end{{algorithmic}}\n' if '\\begin{algorithmic}' in new else ''
    (d / 'probe.tex').write_text(f'{new[:body.end(1)]}\n\\makeatletter\n{tests}\\typeout{{TCINSIDE}}\n{inside}\\makeatother\n\\end{{document}}\n', errors='surrogateescape')
    tex.run('probe', draft=True)
    first, _, second = (d / 'probe.log').read_text(errors='replace').partition('TCINSIDE')
    found, there = (set(re.findall(r'(?m)^TCUNDEFINED (\S+)$', part)) for part in (first, second))
    found &= there if control in there else found
    return frozenset(found - {control}) if control in found else frozenset()


def overfull(log: Path) -> list[tuple[int, int, float]]:
    """The boxes that are too wide: first line, last line, and by how many points."""
    found = re.findall(r'Overfull \\hbox \(([\d.]+)pt too wide\) (?:detected at line (\d+)|in \w+ at lines (\d+)--(\d+))', log.read_text(errors='replace')) if log.exists() else []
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
    with gzip.open(f, 'rt', errors='replace') as lines:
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

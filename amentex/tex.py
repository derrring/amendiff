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

from .reader import BODY, Failure

Error = tuple[str, int, str, str]  # file, line, message, and the text of the line before the place of the error
CARRIED = ('aux', 'toc', 'lof', 'lot', 'out', 'bbl')  # what a run reads back of the run before it
LIMIT = 90  # seconds for one run, unless the document is known to need more


class Tex:
    """TeX for one version of a document.

    It runs in `home`, the folder of the version's main file, so that a path in the source means what it means when the
    author compiles it; a path that begins with ./ is not looked up anywhere else. The jobs are files of the work folder
    `d`, and every file that a run writes goes there. `also` are further folders to find a file in.
    """

    def __init__(self, d: Path, home: Path, also: Sequence[Path] = ()) -> None:
        self.d, self.home = d, home
        self.limit: float = LIMIT
        self.took = 0.0  # seconds of the last run
        folders = os.pathsep.join(['.', *(str(x) for x in also), ''])  # the empty entry stands for the paths of the installation
        self.env = dict(os.environ, max_print_line='10000', openout_any='p', TEXINPUTS=folders)

    def run(self, job: str, *options: str, halt: bool = False) -> list[Error]:
        """The errors of one run; [] when it ended without any."""
        how = ['-no-shell-escape', '-file-line-error', '-interaction=nonstopmode', f'-output-directory={self.d}', *(['-halt-on-error', '-draftmode'] if halt else [])]
        command = ['pdflatex', *how, *options, str(self.d / f'{job}.tex')]
        started = time.monotonic()
        try:
            subprocess.run(command, cwd=self.home, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self.limit, check=False)
        except subprocess.TimeoutExpired:
            return [('timeout', 0, 'timeout', '')]
        except FileNotFoundError:
            raise Failure('pdflatex was not found; amentex needs a TeX installation') from None
        self.took = time.monotonic() - started
        log = (self.d / f'{job}.log').read_text(errors='replace')
        lines = log.split('\n')
        found: list[Error] = []
        for k, text in enumerate(lines):
            if m := re.match(r'(\S[^\n:]*?):(\d+): (.*)$', text):
                # TeX prints the line up to the place of the error some lines further down, after "l." and the line number.
                mark = f'l.{m[2]} '
                before = next((x[len(mark):] for x in lines[k + 1:k + 40] if x.startswith(mark)), '')
                found.append((m[1], int(m[2]), m[3], before.removeprefix('...')))
        found = found or [('?', 0, x, '') for x in re.findall(r'^! (.*)', log, re.MULTILINE)]
        return found or ([] if halt or '-draftmode' in options or 'Output written' in log else [('?', 0, 'no PDF', '')])

    def start(self, job: str, like: str = 'clean') -> None:
        """Gives a job the auxiliary files of another one, so that its first run sets the contents, the references and the
        bibliography as that one did, whatever an earlier run of the job left."""
        for e in CARRIED:
            source, to = self.d / f'{like}.{e}', self.d / f'{job}.{e}'
            if source.exists():
                shutil.copy(source, to)
            else:
                to.unlink(missing_ok=True)


def labels(aux: Path) -> dict[str, str]:
    """The number of each label, without the entries that change with the line or repeat another one."""
    found = re.findall(r'\\newlabel\{([^}]+)\}\{\{((?:[^{}]|\{[^{}]*\})*)\}', aux.read_text(errors='replace')) if aux.exists() else []
    return {k: v for k, v in found if 'caption@xref' not in v and not k.endswith('@cref')}


def old_aux(tex: Tex, bbl: Path | None) -> str:
    """The .aux file of the old version, compiled as before.tex; what an error leaves of it is used too."""
    d = tex.d
    for e in CARRIED:
        (d / f'before.{e}').unlink(missing_ok=True)
    shutil.copy(d / 'old.tex', d / 'before.tex')
    if bbl:
        shutil.copy(bbl, d / 'before.bbl')
    for _ in range(2):
        tex.run('before', '-draftmode')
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
    (d / 'probe.tex').write_text(f'{new[:body.end(1)]}\n\\makeatletter\n{tests}\\makeatother\n\\end{{document}}\n', errors='surrogateescape')
    tex.run('probe', '-draftmode')
    found = set(re.findall(r'(?m)^TCUNDEFINED (\S+)$', (d / 'probe.log').read_text(errors='replace')))
    return frozenset(found - {control}) if control in found else frozenset()


def overfull(log: Path) -> list[tuple[int, int, float]]:
    """The boxes that are too wide: first line, last line, and by how many points."""
    found = re.findall(r'Overfull \\hbox \(([\d.]+)pt too wide\) (?:detected at line (\d+)|in \w+ at lines (\d+)--(\d+))', log.read_text(errors='replace')) if log.exists() else []
    return [(int(a or b), int(a or c), float(x)) for x, a, b, c in found]


def pages(d: Path, job: str) -> dict[int, int]:
    """The first page on which each line of the source shows."""
    f = d / f'{job}.synctex.gz'
    if not f.exists():
        return {}
    out: dict[int, int] = {}
    page, tag = 0, ''
    with gzip.open(f, 'rt', errors='replace') as lines:
        for line in lines:
            if line.startswith('Input:'):
                _, number, name = line.rstrip('\n').split(':', 2)
                tag = number if name.endswith(f'{job}.tex') else tag
            elif line[0] == '{':
                page = int(line[1:])
            elif line[0] in 'xkg$hv' and (m := re.match(r'.(\d+),(\d+):', line)) and m[1] == tag:
                out.setdefault(int(m[2]), page)
    return out


def flatten(source: Path) -> bytes:
    """A source with the files that it inputs in their places."""
    try:
        run = subprocess.run(['latexpand', '--keep-comments', source.name], cwd=source.parent, capture_output=True, timeout=60, check=False)
    except FileNotFoundError:
        raise Failure('latexpand was not found; it comes with TeX Live') from None
    except subprocess.TimeoutExpired:
        raise Failure(f'{source}: latexpand did not end') from None
    if run.returncode:
        raise Failure(f'{source}: {run.stderr.decode(errors="replace").strip().splitlines()[-1:] or "latexpand failed"}')
    return run.stdout

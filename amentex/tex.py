"""Running TeX and reading what it leaves: errors, labels, pages, and which commands a document defines."""
from __future__ import annotations

import gzip
import os
import re
import shutil
import subprocess
from pathlib import Path

from .reader import BODY

ENV = dict(os.environ, max_print_line='10000', openout_any='p')
Error = tuple[str, int, str, str]  # file, line, message, and the text of the line before the place of the error


def latex(d: Path, job: str, *options: str, halt: bool = False, inputs: Path | None = None) -> list[Error]:
    """The errors of one run; [] when it ended without any."""
    env = ENV | ({'TEXINPUTS': f'{inputs}:'} if inputs else {})
    command = ['pdflatex', '-no-shell-escape', '-file-line-error', '-interaction=nonstopmode', *(['-halt-on-error', '-draftmode'] if halt else []), *options, f'{job}.tex']
    try:
        subprocess.run(command, cwd=d, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
    except subprocess.TimeoutExpired:
        return [('timeout', 0, 'timeout', '')]
    log = (d / f'{job}.log').read_text(errors='replace')
    lines = log.split('\n')
    found: list[Error] = []
    for k, text in enumerate(lines):
        if m := re.match(r'(\S[^\n:]*?):(\d+): (.*)$', text):
            # TeX prints the line up to the place of the error some lines further down, after "l." and the line number.
            mark = f'l.{m[2]} '
            before = next((x[len(mark):] for x in lines[k + 1:k + 40] if x.startswith(mark)), '')
            found.append((m[1], int(m[2]), m[3], before.removeprefix('...')))
    found = found or [('?', 0, x, '') for x in re.findall(r'^! (.*)', log, re.M)]
    return found or ([] if halt or '-draftmode' in options or 'Output written' in log else [('?', 0, 'no PDF', '')])


def labels(aux: Path) -> dict[str, str]:
    """The number of each label, without the entries that change with the line or repeat another one."""
    found = re.findall(r'\\newlabel\{([^}]+)\}\{\{((?:[^{}]|\{[^{}]*\})*)\}', aux.read_text(errors='replace')) if aux.exists() else []
    return {k: v for k, v in found if 'caption@xref' not in v and not k.endswith('@cref')}


def old_aux(d: Path, bbl: Path | None, inputs: Path | None = None) -> str:
    """The .aux file of the old version, compiled as before.tex; what an error leaves of it is used too."""
    if not (d / 'before.aux').exists():
        shutil.copy(d / 'old.tex', d / 'before.tex')
        if bbl:
            shutil.copy(bbl, d / 'before.bbl')
        for _ in range(2):
            latex(d, 'before', '-draftmode', inputs=inputs)
    return (d / 'before.aux').read_text(errors='replace') if (d / 'before.aux').exists() else ''


def undefined(d: Path, old: str, new: str) -> frozenset[str]:
    """The commands of the old version that the new document does not define. TeX is asked, in one run of the preamble."""
    names = set(re.findall(r'\\([A-Za-z]+)', old)) - set(re.findall(r'\\([A-Za-z]+)', new))
    body = BODY.search(new)
    if not names or not body:
        return frozenset()
    # A name that no document defines shows that the test works: without it in the answer, the answer is not used.
    control = 'TCnosuchcommand'
    tests = ''.join(f'\\@ifundefined{{{x}}}{{\\typeout{{TCUNDEFINED {x}}}}}{{}}%\n' for x in sorted(names | {control}))
    (d / 'probe.tex').write_text(f'{new[:body.end(1)]}\n\\makeatletter\n{tests}\\makeatother\n\\end{{document}}\n', errors='surrogateescape')
    latex(d, 'probe', '-draftmode')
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


def flatten(source: Path, to: Path) -> None:
    to.write_bytes(subprocess.run(['latexpand', '--keep-comments', source.name], cwd=source.parent, capture_output=True, check=True).stdout)

"""Get a downloaded paper ready: both versions flattened beside the new main file, and the new one compiled clean.

prepare() raises ValueError for a paper that the rules of docs/evaluation.md leave out. The sources are other people's
files: they are unpacked with the 'data' filter of tarfile and compiled with -no-shell-escape.
"""
from __future__ import annotations

import gzip
import io
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data'
ENV = dict(os.environ, max_print_line='10000', openout_any='p')
PICTURES = ('.pdf', '.png', '.jpg', '.jpeg', '.eps', '.tikz', '.pgf')


def unpack(archive: Path, to: Path) -> None:
    """An arXiv source is a tar archive, a gzipped file or a bare file."""
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    data = archive.read_bytes()
    if data[:4] == b'%PDF':
        raise ValueError('no source, PDF only')
    try:
        tarfile.open(fileobj=io.BytesIO(data)).extractall(to, filter='data')
    except tarfile.ReadError:
        (to / 'main.tex').write_bytes(gzip.decompress(data) if data[:2] == b'\x1f\x8b' else data)


def flatten(folder: Path, out: Path) -> Path:
    """Writes the main file with its inputs in place, and returns it. Of several candidates the longest is the main file."""
    best: tuple[Path, bytes] | None = None
    for t in sorted(folder.rglob('*.tex')):
        text = re.sub(r'(?<!\\)%.*', '', t.read_text(errors='replace'))
        if re.search(r'\\documentclass', text) and re.search(r'\\begin\s*\{document\}', text):
            run = subprocess.run(['latexpand', '--keep-comments', t.name], cwd=t.parent, capture_output=True, timeout=60)
            if run.returncode == 0 and (best is None or len(run.stdout) > len(best[1])):
                best = (t, run.stdout)
    if best is None:
        raise ValueError('no main file')
    out.write_bytes(best[1])
    return best[0]


def compiles_clean(d: Path, job: str, bbl: Path | None) -> bool:
    """Two runs without an error and with a PDF."""
    if bbl:
        shutil.copy(bbl, d / f'{job}.bbl')
    for _ in range(2):
        try:
            subprocess.run(['pdflatex', '-no-shell-escape', '-interaction=nonstopmode', f'{job}.tex'], cwd=d, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=100)
        except subprocess.TimeoutExpired:
            return False
    log = (d / f'{job}.log').read_text(errors='replace') if (d / f'{job}.log').exists() else ''
    return not re.search(r'^! ', log, re.M) and 'Output written' in log


def prepare(paper: str, work: Path) -> tuple[Path, Path | None]:
    """The folder with old.tex, new.tex and the clean compile of the new version, and its .bbl file if it has one."""
    for version in ('old', 'new'):
        unpack(DATA / 'src' / f'{paper}_{version}.bin', work / version)
    flatten(work / 'old', work / 'o.tex')
    main = flatten(work / 'new', work / 'n.tex')
    d = main.parent
    shutil.move(work / 'o.tex', d / 'old.tex')
    shutil.move(work / 'n.tex', d / 'new.tex')
    bbl = next((p for p in [main.with_suffix('.bbl'), *sorted(d.glob('*.bbl'))] if p.exists()), None)

    def stripped(p: Path) -> str:
        return ' '.join(re.sub(r'(?<!\\)%.*', '', p.read_text(errors='replace')).split())

    if stripped(d / 'old.tex') == stripped(d / 'new.tex'):
        raise ValueError('source unchanged')
    # A picture that only the old version has is still needed by a deleted figure.
    for f in (work / 'old').rglob('*'):
        g = work / 'new' / f.relative_to(work / 'old')
        if f.is_file() and f.suffix.lower() in PICTURES and not g.exists():
            g.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, g)
    shutil.copy(d / 'new.tex', d / 'clean.tex')
    if not compiles_clean(d, 'clean', bbl):
        raise ValueError('new version does not compile cleanly here')
    return d, bbl

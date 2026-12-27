"""Unpack a downloaded paper and find the main file of each version.

sources() raises ValueError for a paper that the rules of docs/evaluation.md leave out. The sources are other people's
files: they are unpacked with the 'data' filter of tarfile, and TeX may call only the two programs of tex.PROGRAMS on them.
"""
from __future__ import annotations

import gzip
import io
import re
import shutil
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amentex.reader import Failure, without_comments
from amentex.tex import flatten

DATA = ROOT / 'data'


def unpack(archive: Path, to: Path) -> None:
    """An arXiv source is a tar archive, a gzipped file or a bare file."""
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    data = archive.read_bytes()
    if data[:4] == b'%PDF':
        raise ValueError('no source, PDF only')
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(to, filter='data')
    except tarfile.ReadError:
        (to / 'main.tex').write_bytes(gzip.decompress(data) if data[:2] == b'\x1f\x8b' else data)


def main_file(folder: Path) -> Path:
    """The main file of an unpacked source. Of several candidates it is the longest with its inputs in place."""
    best: tuple[int, Path] | None = None
    for t in sorted(folder.rglob('*.tex')):
        text = without_comments(t.read_text(errors='replace'))
        if re.search(r'\\documentclass', text) and re.search(r'\\begin\s*\{document\}', text):
            try:
                size = len(flatten(t))
            except Failure:
                continue
            if best is None or size > best[0]:
                best = (size, t)
    if best is None:
        raise ValueError('no main file')
    return best[1]


def bbl_of(main: Path) -> Path | None:
    """The .bbl file of a version: that of its main file, else the first in the folder of the main file."""
    return next((p for p in [main.with_suffix('.bbl'), *sorted(main.parent.glob('*.bbl'))] if p.exists()), None)


def sources(paper: str, work: Path) -> tuple[Path, Path]:
    """Unpacks both versions of a paper into work/old and work/new, and returns their main files."""
    for version in ('old', 'new'):
        unpack(DATA / 'src' / f'{paper}_{version}.bin', work / version)
    old, new = main_file(work / 'old'), main_file(work / 'new')

    def stripped(p: Path) -> str:
        return ' '.join(without_comments(flatten(p).decode(errors='replace')).split())

    if stripped(old) == stripped(new):
        raise ValueError('source unchanged')
    return old, new

"""Show what does not compile in a paper with every mark at its full level, before any repair.

    errors.py PAPER [most]

Each error is printed with the text that TeX had read on its line, and the text that follows. This is where to look for
the cause of a long repair: a cause removed in the reader or in the marks saves the rounds for every paper that has it.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from amentex import engine, tex  # noqa: E402

def main(paper: str, most: int = 12) -> None:
    d = next((HERE.parent / 'data' / 'w' / paper).rglob('new.tex')).parent
    old, new = ((d / f).read_text(errors='surrogateescape') for f in ('old.tex', 'new.tex'))
    aux = (d / 'before.aux').read_text(errors='replace') if (d / 'before.aux').exists() else ''
    marks, _, extra = engine.compare(old, new, old_aux=aux, undefined=tex.undefined(d, old, new))
    full = engine.render(new, marks, extra)
    (d / 'full.tex').write_text(full, errors='surrogateescape')
    shutil.copy(d / 'clean.aux', d / 'full.aux')
    if (d / 'clean.bbl').exists():
        shutil.copy(d / 'clean.bbl', d / 'full.bbl')
    found = tex.latex(d, 'full', '-draftmode')
    lines = full.split('\n')
    seen: set[tuple[str, int, str]] = set()
    for file, line, message, before in found:
        if (file, line, message[:30]) in seen:
            continue
        seen.add((file, line, message[:30]))
        if len(seen) > most:
            break
        print(f'--- {file}:{line}: {message[:100]}')
        if before:
            print(f'    before: ...{before[-170:]}')
        if file.endswith('full.tex') and 0 < line <= len(lines):
            rest = lines[line - 1]
            print(f'    after : {rest[rest.find(before[-20:]) + len(before[-20:]) if before[-20:] and before[-20:] in rest else 0:][:120]}')
    print(len(found), 'errors in all,', sum(not line for _, line, _, _ in found), 'of them without a place')


if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 12)

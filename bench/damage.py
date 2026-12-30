"""Damage the prepared papers and compare each damaged copy with the paper, both ways: damage.py [paper ...]

The same damage as in tests/test_laws.py, on sources that use far more of LaTeX than the made-up papers do. A failure is
an exception, or a new source that does not come back with every edit out.
"""
from __future__ import annotations

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / 'tests')]

from test_laws import damaged, survives


def one(folder: str) -> tuple[str, int, list[str]]:
    new = (Path(folder) / 'TCnew.tex').read_text(errors='surrogateescape', encoding='utf-8')
    pairs, failures = 0, []
    for k, broken in enumerate(damaged(new, random.Random(1))):
        for old, now in ((new, broken), (broken, new)):
            pairs += 1
            try:
                if not survives(old, now):
                    failures.append(f'copy {k}: the new source does not come back')
            except Exception as e:  # noqa: BLE001 -- the point of the run is to see every kind of failure
                failures.append(f'copy {k}: {type(e).__name__}: {e}')
    return folder, pairs, failures


if __name__ == '__main__':
    work = HERE.parent / 'data' / 'w'
    folders = sorted(str(p.parent) for p in work.rglob('TCnew.tex') if (p.parent / 'TCold.tex').exists() and (not sys.argv[1:] or any(x in p.parts for x in sys.argv[1:])))
    with ProcessPoolExecutor(6) as pool:
        results = list(pool.map(one, folders))
    for folder, _, failures in results:
        for failure in failures:
            print(Path(folder).relative_to(work), failure)
    print(f'{len(results)} papers, {sum(r[1] for r in results)} damaged pairs, {sum(len(r[2]) for r in results)} failures')
    raise SystemExit(any(r[2] for r in results))

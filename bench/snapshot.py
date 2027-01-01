"""Fingerprints of what the reader and the engine give on every prepared paper and on made-up papers.

    snapshot.py NAME      writes data/baseline/NAME.json
    snapshot.py A B       prints where two of them differ, and exits with 1 if they do

Take one before a rearrangement of the code and one after it: a rearrangement changes no result. The fingerprints cover
the atoms of both versions, the edits with every level, what is listed, the definitions, and the marked source with
every edit in and with every edit out, in both looks and with deletions left out. 'final' holds the files that the last
evaluation left in each folder, so it shows a change only after bench/evaluate.py has run again.

No TeX is run: the commands that TeX reported as undefined come from the probe.log that an evaluation left.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

from amendiff import engine, reader

read_atoms = reader.read


def sha(x: object) -> str:
    return hashlib.sha1(repr(x).encode('utf-8', 'surrogateescape')).hexdigest()[:16]


def fingerprint(old: str, new: str, undefined: frozenset[str]) -> dict[str, str]:
    out = {'atoms old': sha(read_atoms(old)), 'atoms new': sha(read_atoms(new))}
    for style in ('line', 'shade'):
        marks, missing, extra = engine.compare(old, new, style, undefined=undefined)
        out[f'edits {style}'] = sha([(e.kind, [(p.at, *p.levels) for p in e.pieces], e.weight, e.come, e.gone, e.before, e.steps) for e in marks])
        out[f'missing {style}'] = sha([(m.kind, m.text, m.weight, m.at) for m in missing])
        out[f'extra {style}'] = sha(extra)
        out[f'full {style}'] = sha(engine.render(new, marks, extra))
        for e in marks:
            e.level = e.out
        out[f'bare {style}'] = sha(engine.render(new, marks, extra))
    marks, missing, extra = engine.compare(old, new, deletions=False, undefined=undefined)
    out['only new'] = sha((engine.render(new, marks, extra), [(m.kind, m.text) for m in missing]))
    return out


def paper_of(d: Path) -> str:
    """The arXiv number in the path of a folder."""
    return next(x for x in reversed(d.parts) if re.fullmatch(r'\d{4}\.\d{5}', x))


def paper(folder: str) -> tuple[str, dict[str, str]]:
    d = Path(folder)
    old, new = ((d / f).read_text(errors='surrogateescape', encoding='utf-8') for f in ('TCold.tex', 'TCnew.tex'))
    log = d / 'TCprobe' / 'TCprobe.log'
    found = set(re.findall(r'(?m)^TCUNDEFINED (\S+)$', log.read_text(errors='replace', encoding='utf-8'))) if log.exists() else set()
    return paper_of(d), fingerprint(old, new, frozenset(found - {'TCnosuchcommand'}))


def made(seed: int) -> tuple[str, dict[str, str]]:
    import random

    import made as generator
    p = generator.Paper(random.Random(seed))
    old, new = p.write()
    return f'made {seed}', fingerprint(old, new, frozenset({'oldonlycommand'}))


def final() -> dict[str, dict[str, str]]:
    """The files that the last evaluation left: the marked source after the repair, and the list of changes."""
    out = {}
    for f in sorted((ROOT / 'data/w').rglob('marked.tex')):
        d = f.parent
        out[paper_of(d)] = {x: hashlib.sha1((d / x).read_bytes()).hexdigest()[:16] for x in ('marked.tex', 'changes.md') if (d / x).exists()}
    return out


if __name__ == '__main__':
    base = ROOT / 'data/baseline'
    if len(sys.argv) == 3:
        a, b = (json.loads((base / f'{x}.json').read_text(encoding='utf-8')) for x in sys.argv[1:])
        differ = 0
        for part in sorted(a.keys() | b.keys()):
            for key in sorted(a.get(part, {}).keys() | b.get(part, {}).keys()):
                x, y = a.get(part, {}).get(key), b.get(part, {}).get(key)
                bad = [k for k in sorted((x or {}).keys() | (y or {}).keys()) if (x or {}).get(k) != (y or {}).get(k)] if isinstance(x or y, dict) else ([] if x == y else ['value'])
                if bad:
                    differ += 1
                    print(part, key, 'differs in', bad[:6])
        print(f'{sum(len(v) for v in a.values())} entries in {sys.argv[1]}, {sum(len(v) for v in b.values())} in {sys.argv[2]}, {differ} differ')
        raise SystemExit(1 if differ else 0)
    folders = sorted(str(f.parent) for f in (ROOT / 'data/w').rglob('TCnew.tex') if (f.parent / 'TCold.tex').exists() and (f.parent / 'TCclean.aux').exists())
    with ProcessPoolExecutor(6) as pool:
        result = {'papers': dict(pool.map(paper, folders)), 'made': dict(pool.map(made, range(1, 41))), 'final': final()}
    (base / f'{sys.argv[1]}.json').write_text(json.dumps(result, indent=1), encoding='utf-8')
    print({k: len(v) for k, v in result.items()})

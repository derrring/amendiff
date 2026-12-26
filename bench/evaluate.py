"""Run amentex on downloaded papers and count what passes. The rules are in docs/evaluation.md.

    evaluate.py [--keep] [--save NAME] [--against NAME] [paper ...]

Without papers it takes those of bench/papers.json. --keep uses the prepared folder in data/w/ instead of unpacking and
compiling the clean version again. Each paper's result goes to data/engine/<id>.json. --save keeps the table of this run
as data/runs/NAME.json, and --against prints which papers got worse than in such a table: a paper can need three times
the repair and still pass, so the count of passes alone does not show a step back.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from amentex import engine, reader, tex  # noqa: E402
from amentex.check import as_written, source_kept, undone  # noqa: E402
from amentex.repair import Repair  # noqa: E402
from amentex.report import finish  # noqa: E402
from prepare import DATA, prepare  # noqa: E402

WORKERS = 6
CAP = 0.10  # the largest part of the change that may go unshown in a paper that passes
TRACKED = ('pass', 'errors', 'wrong', 'not shown', 'rounds', 'lowered', 'given up')
CLOSED = re.compile(r'\\begin\{(?:' + '|'.join(reader.CLOSED_ENV) + ')')


def crude(s: str) -> Counter[str]:
    """The words of a source, read without the engine: no commands, no names of environments, labels or lengths."""
    s = re.sub(r'(?<!\\)%[^\n]*', '', s)
    s = re.sub(r'\\iffalse[\s\S]*?\\fi(?![A-Za-z])|\\begin\{comment\}[\s\S]*?\\end\{comment\}|\\bibitem(?:\[[^\]]*\])?\{[^}]*\}|\\(?:hypersetup|bibliography|bibliographystyle)\{[^}]*\}', ' ', s)
    s = re.sub(r'\\(?:label|begin|end|includegraphics|vspace|hspace|color|textcolor|cmidrule|cline)\b\*?(?:\[[^\]]*\])?(?:\([^)]*\))?(?:\{[^}]*\})?|\\[A-Za-z@]+', ' ', s)
    return Counter(re.findall(r'[A-Za-z]{3,}', s))


def crude_list(s: str) -> list[str]:
    return re.findall(r'[^\W_]+', re.sub(r'(?<!\\)%[^\n]*', '', s))


def compared(s: str) -> str:
    """What the comparison covers: the title commands and the body. The title may stand before \\begin{document} in one
    version and after it in the other."""
    begin = reader.BODY.search(s)
    body = s[begin.end():]
    body = body[:body.rfind('\\end{document}')] if '\\end{document}' in body else body
    return ' '.join(s[a:b] for a, b in reader.title_commands(s, begin.start(1))) + body


def words_off(old: str, new: str, marks: list[engine.Edit], missing: list[engine.Missing]) -> tuple[int, dict[str, int]]:
    """The words of the new source, less the added, plus the deleted, against the words of the old source."""
    want, have = crude(compared(old)), crude(compared(new))
    for e in marks:
        have.subtract(crude(e.come))
        have.update(crude(as_written(e.gone)))
    for x in missing:
        (have.subtract if x.kind == 'add' else have.update)(crude(x.text))
    return sum(want.values()), {k: have[k] - want[k] for k in {*have, *want} if have[k] != want[k]}


def weigh_changed_blocks(marks: list[engine.Edit], missing: list[engine.Missing]) -> None:
    """A block such as a TikZ picture that changed counts by its changed words, on both sides."""
    added = [e for e in marks if e.kind == 'add' and CLOSED.match(e.come)]
    for x in (x for x in missing if x.kind == 'del' and CLOSED.match(x.text)):
        y = max(added, key=lambda y: SequenceMatcher(None, x.text[:400], y.come[:400]).ratio(), default=None)
        if y and SequenceMatcher(None, x.text[:400], y.come[:400]).ratio() > .5:
            a, b = crude_list(x.text), crude_list(y.come)
            ops = [q for q in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if q[0] != 'equal']
            x.weight = sum(len(''.join(a[q[1]:q[2]])) for q in ops)
            y.weight = sum(len(''.join(b[q[3]:q[4]])) for q in ops)


def folder_of(paper: str, keep: bool) -> tuple[Path, Path | None]:
    """The prepared folder of a paper and its .bbl file. Raises ValueError for a paper that the rules leave out."""
    work = DATA / 'w' / paper
    old = next(work.rglob('old.tex'), None) if keep else None
    if old and (old.parent / 'clean.log').exists() and not re.search(r'^!', (old.parent / 'clean.log').read_text(errors='replace'), re.M):
        bbl = old.parent / 'clean.bbl'
        return old.parent, bbl if bbl.exists() else None
    return prepare(paper, work)


def old_aux_of(paper: str, d: Path) -> str:
    work = DATA / 'w' / paper
    bbl = next(iter((work / 'old').rglob('*.bbl')), None)
    inputs = next((p.parent for p in sorted((work / 'old').rglob('*.tex')) if '\\documentclass' in p.read_text(errors='replace')), work / 'old')
    return tex.old_aux(d, bbl, inputs)


def one(paper: str, keep: bool) -> dict:
    started = time.time()
    try:
        d, bbl = folder_of(paper, keep)
    except ValueError as e:
        return {'id': paper, 'excluded': str(e)}
    old, new = ((d / f).read_text(errors='surrogateescape') for f in ('old.tex', 'new.tex'))
    aux = old_aux_of(paper, d)
    t = time.time()
    marks, missing, extra = engine.compare(old, new, old_aux=aux, undefined=tex.undefined(d, old, new))
    res: dict = {'id': paper, 'engine sec': round(time.time() - t, 1), 'new source kept': source_kept(new, marks, extra)}

    words, off = words_off(old, new, marks, missing)
    res |= {'words': words, 'words off': sum(map(abs, off.values())), 'off': dict(sorted(off.items(), key=lambda x: -abs(x[1]))[:12])}
    # The stricter count: a changed formula by its changed parts, not whole on both sides.
    res['by parts'] = [sum(reader.weigh(e.come) + reader.weigh(e.gone) if e.kind == 'change' else e.weight for e in marks), sum(x.weight for x in missing)]
    weigh_changed_blocks(marks, missing)
    parts = [e for e in marks if e.kind == 'change']
    wrong = [e for e in parts if not undone(e, new)]
    res |= {'formulas': len(parts), 'formulas off': len(wrong), 'formula off': [(e.before[:300], new[e.pieces[0][0]:e.pieces[-1][0]][:300]) for e in wrong[:5]]}

    fix = Repair(d, new, marks, extra, bbl)
    fix.run()
    final = finish(d, new, marks, missing, extra)
    good, now = tex.labels(d / 'clean.aux'), tex.labels(d / 'marked.aux')
    changes = d / 'changes.md'
    res['list'] = sum(x.startswith('- ') for x in changes.read_text().splitlines()) if changes.exists() else 0
    res['list in the PDF'] = 'bfseries Changes}' in (d / 'marked.tex').read_text(errors='replace')

    size = lambda items: sum(x.weight for x in items)
    total, lost = size(marks) + size(missing), size(missing) + size([e for e in marks if not e.shown])
    res |= {
        'errors': len(final), 'first': final[:1], 'wrong': sum(now.get(k) != v for k, v in good.items()),
        'rounds': fix.rounds, 'log': fix.log[:80], 'edits': len(marks),
        'lowered': sum(engine.FULL < e.level < e.out for e in marks), 'given up': sum(not e.shown for e in marks),
        'change': total, 'not shown': round(lost / total, 4) if total else 0, 'never tried': round(size(missing) / total, 4) if total else 0,
        'missing': [(x.kind, x.weight, x.text[:160]) for x in sorted(missing, key=lambda x: -x.weight)[:40]] + [('given up ' + e.kind, e.weight, (e.gone or e.come)[:160]) for e in marks if not e.shown][:40],
    }
    res['pass'] = not final and not res['wrong'] and res['not shown'] <= CAP
    res['sec'] = round(time.time() - started)
    return res


def line(r: dict) -> str:
    if 'excluded' in r:
        return f"{r['id']} left out: {r['excluded']}"
    return (f"{r['id']} {'pass' if r['pass'] else 'FAIL'} errors {r['errors']} wrong {r['wrong']} not shown {r['not shown']:.1%} (never tried {r['never tried']:.1%})"
            f" rounds {r['rounds']} edits {r['edits']} lowered {r['lowered']} given up {r['given up']} formulas in parts {r['formulas']} ({r['formulas off']} off)"
            f" list {r['list']}{'' if r['list in the PDF'] else ' (own file)'} words off {r['words off']}/{r['words']} source kept {r['new source kept']}"
            f" {r['engine sec']}+{r['sec']} s {r['first'] or ''}")


def table(results: list[dict]) -> None:
    used = [r for r in results if 'excluded' not in r]
    ok = [r for r in used if 'crash' not in r]
    shares = sorted(r['not shown'] for r in ok)
    total = lambda key: sum(r[key] for r in ok)
    print(f"\n{len(results)} papers, {len(used)} used, {len(used) - len(ok)} crashed; compiles {sum(not r['errors'] for r in ok)}, "
          f"numbers right too {sum(not r['errors'] and not r['wrong'] for r in ok)}, PASS {total('pass')} of {len(used)}")
    print(f"not shown: median {shares[len(shares) // 2]:.1%}, largest {shares[-1]:.1%}; all papers together {sum(r['not shown'] * r['change'] for r in ok) / max(1, total('change')):.1%}; "
          f"new source kept in {total('new source kept')}; words off {total('words off')} of {total('words')}; formulas in parts {total('formulas')}, off {total('formulas off')}; "
          f"lists in the PDF {total('list in the PDF')}")
    print(f"repair: {total('rounds')} rounds, {total('lowered')} edits lowered, {total('given up')} given up of {total('edits')}; most rounds {max(r['rounds'] for r in ok)}")


def against(results: list[dict], name: str) -> None:
    """Prints the papers that are worse than in a saved table, and the totals of both."""
    before = json.loads((DATA / 'runs' / f'{name}.json').read_text())
    both = [(before[r['id']], r) for r in results if r['id'] in before and 'rounds' in r and 'rounds' in before[r['id']]]
    worse = [(b['id'], {k: (a[k], b[k]) for k in TRACKED if a[k] != b[k]}) for a, b in both
             if (a['pass'] and not b['pass']) or b['rounds'] > a['rounds'] + 1 or b['given up'] > a['given up'] or b['not shown'] > a['not shown'] + .003]
    print(f'\nagainst {name}, {len(both)} papers in both: ' + '; '.join(f"{k} {sum(a[k] for a, _ in both)} -> {sum(b[k] for _, b in both)}" for k in ('pass', 'rounds', 'lowered', 'given up')))
    for paper, changed in worse:
        print(f'  worse: {paper} {changed}')
    if not worse:
        print('  no paper is worse')


def main(args: list[str]) -> None:
    options = {}
    for flag in ('--save', '--against'):
        if flag in args:
            k = args.index(flag)
            options[flag] = args[k + 1]
            del args[k:k + 2]
    keep = '--keep' in args
    papers = [a for a in args if a != '--keep'] or [o['id'] for o in json.loads((HERE / 'papers.json').read_text())]
    out = DATA / 'engine'
    out.mkdir(exist_ok=True)
    if len(papers) == 1 and not options:
        r = one(papers[0], keep)
        (out / f'{papers[0]}.json').write_text(json.dumps(r))
        print(line(r), flush=True)
        return

    def go(paper: str) -> None:
        run = subprocess.run([sys.executable, __file__, *(['--keep'] if keep else []), paper], capture_output=True, text=True)
        print((run.stdout or f'{paper} CRASH ' + run.stderr[-300:]).strip(), flush=True)
        if run.returncode:
            (out / f'{paper}.json').write_text(json.dumps({'id': paper, 'crash': run.stderr[-600:]}))

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(go, papers))
    results = [json.loads((out / f'{paper}.json').read_text()) for paper in papers]
    table(results)
    if '--against' in options:
        against(results, options['--against'])
    if '--save' in options:
        (DATA / 'runs').mkdir(exist_ok=True)
        (DATA / 'runs' / f"{options['--save']}.json").write_text(json.dumps({r['id']: {'id': r['id']} | {k: r[k] for k in TRACKED if k in r} for r in results}, indent=1))


if __name__ == '__main__':
    main(sys.argv[1:])

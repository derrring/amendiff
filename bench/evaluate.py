"""Run amentex on downloaded papers and count what passes. The rules are in docs/evaluation.md.

    evaluate.py [--save NAME] [--against NAME] [paper ...]

Without papers it takes those of bench/papers.json. Each paper is unpacked again and goes the way of amentex.pipeline in
a new folder, data/w/<id>/run, as a document does on the command line. Its result goes to data/engine/<id>.json. --save
keeps the table of this run as data/runs/NAME.json, and --against prints which papers got worse than in such a table: a
paper can need three times the repair and still pass, so the count of passes alone does not show a step back.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from prepare import DATA, bbl_of, sources

from amentex import engine, pipeline, reader, tex
from amentex.check import as_written, source_kept, undone

WORKERS = 6
CAP = 0.10  # the largest part of the change that may go unshown in a paper that passes
TRACKED = ('pass', 'errors', 'wrong', 'not shown', 'rounds', 'lowered', 'given up')
CLOSED = re.compile(r'\\begin\{(?:' + '|'.join(reader.CLOSED_ENV) + ')')


def crude(s: str) -> Counter[str]:
    """The words of a source, read without the engine: no commands, no names of environments, labels or lengths."""
    s = reader.without_comments(s)
    s = re.sub(r'\\iffalse[\s\S]*?\\fi(?![A-Za-z])|\\begin\{comment\}[\s\S]*?\\end\{comment\}|\\bibitem(?:\[[^\]]*\])?\{[^}]*\}|\\(?:hypersetup|bibliography|bibliographystyle)\{[^}]*\}', ' ', s)
    s = re.sub(r'\\(?:label|begin|end|includegraphics|vspace|hspace|color|textcolor|cmidrule|cline)\b\*?(?:\[[^\]]*\])?(?:\([^)]*\))?(?:\{[^}]*\})?|\\[A-Za-z@]+', ' ', s)
    return Counter(re.findall(r'[A-Za-z]{3,}', s))


def crude_list(s: str) -> list[str]:
    return re.findall(r'[^\W_]+', reader.without_comments(s))


def compared(s: str) -> str:
    """What the comparison covers: the title commands and the body. The title may stand before \\begin{document} in one
    version and after it in the other."""
    begin = reader.begin_document(s)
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


def one(paper: str) -> dict[str, Any]:
    started = time.time()
    work = DATA / 'w' / paper
    try:
        old_main, new_main = sources(paper, work)
        shutil.rmtree(work / 'run', ignore_errors=True)
        r = pipeline.prepare(old_main, new_main, work / 'run', bbl=bbl_of(new_main), old_bbl=bbl_of(old_main))
    except ValueError as e:
        return {'id': paper, 'excluded': str(e)}
    except pipeline.DoesNotCompile:
        return {'id': paper, 'excluded': 'new version does not compile cleanly here'}
    old, new, marks, missing, extra, d = r.old, r.new, r.marks, r.missing, r.extra, r.tex.d
    res: dict[str, Any] = {'id': paper, 'engine sec': r.compare_sec, 'new source kept': source_kept(new, marks, extra)}

    words, off = words_off(old, new, marks, missing)
    res |= {'words': words, 'words off': sum(map(abs, off.values())), 'off': dict(sorted(off.items(), key=lambda x: -abs(x[1]))[:12])}
    # The stricter count: a changed formula by its changed parts, not whole on both sides.
    res['by parts'] = [sum(reader.weigh(e.come) + reader.weigh(e.gone) if e.kind == 'change' else e.weight for e in marks), sum(x.weight for x in missing)]
    weigh_changed_blocks(marks, missing)
    parts = [e for e in marks if e.kind == 'change']
    wrong = [e for e in parts if not undone(e, new)]
    res |= {'formulas': len(parts), 'formulas off': len(wrong), 'formula off': [(e.before[:300], new[e.at:e.pieces[-1].at][:300]) for e in wrong[:5]]}

    pipeline.build(r)
    final = r.errors
    good, now = tex.labels(d / 'clean.aux'), tex.labels(d / 'marked.aux')
    changes = d / 'changes.md'
    res['list'] = sum(x.startswith('- ') for x in changes.read_text().splitlines()) if changes.exists() else 0
    res['list in the PDF'] = 'bfseries Changes}' in (d / 'marked.tex').read_text(errors='replace')

    unmarked = sum(x.weight for x in missing)
    total, lost = sum(e.weight for e in marks) + unmarked, unmarked + sum(e.weight for e in marks if not e.shown)
    res |= {
        'errors': len(final), 'first': final[:1], 'wrong': sum(now.get(k) != v for k, v in good.items() if k in r.fixed), 'pages counted': sorted(good.keys() - r.fixed),
        'rounds': r.rounds, 'log': r.log[:80], 'edits': len(marks),
        'lowered': sum(engine.FULL < e.level < e.out for e in marks), 'given up': sum(not e.shown for e in marks),
        'change': total, 'not shown': round(lost / total, 4) if total else 0, 'never tried': round(unmarked / total, 4) if total else 0,
        'missing': [(x.kind, x.weight, x.text[:160]) for x in sorted(missing, key=lambda x: -x.weight)[:40]] + [('given up ' + e.kind, e.weight, (e.gone or e.come)[:160]) for e in marks if not e.shown][:40],
    }
    res['pass'] = not final and not res['wrong'] and res['not shown'] <= CAP
    res['sec'] = round(time.time() - started)
    return res


def line(r: dict[str, Any]) -> str:
    if 'excluded' in r:
        return f"{r['id']} left out: {r['excluded']}"
    return (f"{r['id']} {'pass' if r['pass'] else 'FAIL'} errors {r['errors']} wrong {r['wrong']} not shown {r['not shown']:.1%} (never tried {r['never tried']:.1%})"
            f" rounds {r['rounds']} edits {r['edits']} lowered {r['lowered']} given up {r['given up']} formulas in parts {r['formulas']} ({r['formulas off']} off)"
            f" list {r['list']}{'' if r['list in the PDF'] else ' (own file)'}{f" pages counted by {r['pages counted']}" if r['pages counted'] else ''} words off {r['words off']}/{r['words']} source kept {r['new source kept']}"
            f" {r['engine sec']}+{r['sec']} s {r['first'] or ''}")


def table(results: list[dict[str, Any]]) -> None:
    used = [r for r in results if 'excluded' not in r]
    ok = [r for r in used if 'crash' not in r]
    shares = sorted(r['not shown'] for r in ok)

    def total(key: str) -> int:
        return sum(r[key] for r in ok)

    print(f"\n{len(results)} papers, {len(used)} used, {len(used) - len(ok)} crashed; compiles {sum(not r['errors'] for r in ok)}, "
          f"numbers right too {sum(not r['errors'] and not r['wrong'] for r in ok)}, PASS {total('pass')} of {len(used)}")
    print(f"not shown: median {shares[len(shares) // 2]:.1%}, largest {shares[-1]:.1%}; all papers together {sum(r['not shown'] * r['change'] for r in ok) / max(1, total('change')):.1%}; "
          f"new source kept in {total('new source kept')}; words off {total('words off')} of {total('words')}; formulas in parts {total('formulas')}, off {total('formulas off')}; "
          f"lists put into the marked source {total('list in the PDF')}")
    print(f"repair: {total('rounds')} rounds, {total('lowered')} edits lowered, {total('given up')} given up of {total('edits')}; most rounds {max(r['rounds'] for r in ok)}")


def against(results: list[dict[str, Any]], name: str) -> None:
    """Prints the papers that are worse than in a saved table, and the totals of both."""
    before = json.loads((DATA / 'runs' / f'{name}.json').read_text())
    both = [(before[r['id']], r) for r in results if r['id'] in before and 'rounds' in r and 'rounds' in before[r['id']]]
    worse = [(b['id'], {k: (a[k], b[k]) for k in TRACKED if a[k] != b[k]}) for a, b in both
             if (a['pass'] and not b['pass']) or b['rounds'] > a['rounds'] + 1 or b['given up'] > a['given up'] or b['not shown'] > a['not shown'] + .003]
    print(f'\nagainst {name}, {len(both)} papers in both: ' + '; '.join(f"{k} {sum(a[k] for a, _ in both)} -> {sum(b[k] for _, b in both)}" for k in ('pass', 'rounds', 'lowered', 'given up')))
    for paper, changed in worse:
        print(f'  worse: {paper} {changed}')
    lost = [r['id'] for r in results if 'rounds' in before.get(r['id'], {}) and 'rounds' not in r]
    for paper in lost:
        print(f'  worse: {paper} was marked, and is refused or crashes now')
    if not worse and not lost:
        print('  no paper is worse')


def main(args: list[str]) -> None:
    options = {}
    for flag in ('--save', '--against'):
        if flag in args:
            k = args.index(flag)
            options[flag] = args[k + 1]
            del args[k:k + 2]
    papers = args or [o['id'] for o in json.loads((HERE / 'papers.json').read_text())]
    out = DATA / 'engine'
    out.mkdir(exist_ok=True)
    if len(papers) == 1 and not options:
        r = one(papers[0])
        (out / f'{papers[0]}.json').write_text(json.dumps(r))
        print(line(r), flush=True)
        return

    def go(paper: str) -> None:
        run = subprocess.run([sys.executable, __file__, paper], capture_output=True, text=True, check=False)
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

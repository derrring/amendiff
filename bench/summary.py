"""Summarise data/out/ and data/repair/.

A marked file passes when it compiles without an error, every labelled number equals the one in the clean new version,
and at most CAP of the marked text was given up by the repair. Without the cap a file with no marks at all would pass.
"""
import json,statistics as st
from pathlib import Path
D=Path(__file__).resolve().parents[1]/'data'; CAP=0.10; NAME={'A':'latexdiff','B':'with our rewriting','C':'latexdiff, whole formulas'}
R=[json.loads(f.read_text()) for f in sorted((D/'out').glob('*.json'))]; used=[r for r in R if 'excluded' not in r]
print(f'{len(R)} papers, {len(used)} used; excluded:'); [print('  ',r['id'],r['excluded']) for r in R if 'excluded' in r]
slow=[(r['id'],k) for r in used for k in 'ABC' if 'timeout' in str(r[k].get('first'))]; print('timeouts:',slow or 'none')
for k,name in NAME.items():
    good={r['id'] for r in used if not r[k]['errors'] and r[k]['pdf']}; right={r['id'] for r in used if r['id'] in good and not r[k]['wrong']}
    print(f"\n{name}\n  as it comes: compiles {len(good)}, passes {len(right)} of {len(used)}; changes left unmarked {sum(r[k].get('unmarked',0) for r in used)}, characters marked {sum(r[k].get('chars',0) for r in used)}")
    F=[json.loads(f.read_text()) for f in sorted((D/'repair').glob(f'*_{k}.json'))]
    if not F: continue
    ok=[f for f in F if f['clean']]; num=[f for f in ok if not f['wrong']]; cap=[f for f in num if f['share of text given up']<=CAP]
    print(f"  after the repair: compiles {len(good)+len(ok)}, numbers right too {len(right)+len(num)}, passes {len(right)+len(cap)}; given up: median {st.median(f['share of text given up'] for f in ok):.2f}, largest {max(f['share of text given up'] for f in ok):.2f}")
    print('  does not compile even with every mark given up:',[f['id'] for f in F if f['control'][0]]); print('  wrong numbers after the repair:',[(f['id'],f['wrong']) for f in ok if f['wrong']])

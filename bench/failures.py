"""Print the first error, and the source around it, of every output that does not compile."""
import json,re
from pathlib import Path
R=Path(__file__).resolve().parents[1]/'data'
for f in sorted((R/'out').glob('*.json')):
    r=json.loads(f.read_text())
    if 'excluded' in r: continue
    for k in 'AB':
        v=r[k]
        if not v['errors'] and v['pdf']: continue
        t=next((R/'w'/r['id']/'new').rglob(f'{k}.tex'),None); s=''
        if v.get('line') and t:
            x=t.read_text(errors='replace').split('\n'); n=int(v['line'][0]); s=' || '.join(q.strip()[:120] for q in x[max(0,n-2):n+1])
        print(r['id'],k,v['errors'],'pdf' if v['pdf'] else 'NO PDF',v['first'][:2],(v.get('line') or [''])[0],'\n      ',s[:360])

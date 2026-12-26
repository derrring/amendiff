"""Compile the marked file; where it fails, put the new text back without marks; repeat.

repair.py <paper> <A or B> works on the marked file that compare.py left in data/w/ and writes data/repair/<paper>_<A or B>.json.
'control' is the same file with every mark given up: when it does not compile, no choice of marks can.
"""
import sys,json,re,subprocess,shutil,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bench'))
from compare import m,R,ENV,labels
SEG=re.compile(r'\\DIF(add|del)begin(?:FL)?\b.*?\\DIF\1end(?:FL)?\b ?',re.S)
def accept(k,s):
    if k=='del': return ''
    s=re.sub(r'^\\DIFaddbegin(?:FL)? ?|\\DIFaddend(?:FL)? ?$','',s)
    while q:=re.search(r'\\DIFadd(?:FL)?(?=\{)',s):
        e=m.closing_brace(s,q.end()); s=s[:q.start()]+(s[q.end()+1:e]+s[e+1:] if e>0 else s[q.end():])
    return s
def run(d,x,j,bbl,n):
    (d/f'{j}.tex').write_text(x,errors='surrogateescape')
    for e in ('aux','toc','out','lof','lot'): (d/f'{j}.{e}').unlink(missing_ok=True)
    if bbl: shutil.copy(bbl,d/f'{j}.bbl')
    for _ in range(n):
        try: subprocess.run(['pdflatex','-no-shell-escape','-file-line-error','-interaction=nonstopmode',f'{j}.tex'],cwd=d,env=ENV,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,timeout=60)
        except subprocess.TimeoutExpired: return [('timeout',0,'')],False
        l=(d/f'{j}.log').read_text(errors='replace'); e=[(a,int(b),c) for a,b,c in re.findall(r'^(\S+?):(\d+): (.*)$',l,re.M)]+[('?',0,c) for c in re.findall(r'^! (.*)',l,re.M)]
        if e: return e,'Output written' in l
    return e,'Output written' in l
def repair(i,k0,limit=60,budget=240):
    t0=time.time(); d=next((R/'w'/i/'new').rglob(f'{k0}.tex')).parent; J=f'{k0}fixed'; bbl=d/'clean.bbl'; bbl=bbl if bbl.exists() else None
    x=(d/f'{k0}.tex').read_text(errors='surrogateescape'); b=x.rfind('%DIF PREAMBLE\n'); P=[]; at=0
    for q in SEG.finditer(x):
        if '%DIF PREAMBLE' in q[0]: continue
        P+=[(None,x[at:q.start()]),(q[1],q[0])]; at=q.end()
    P.append((None,x[at:])); ch=[n for n,p in enumerate(P) if p[0]]; off=set(); size=lambda S: sum(len(accept(*P[n]) if P[n][0]=='add' else P[n][1]) for n in S)
    build=lambda: ''.join(accept(k,s) if n in off else s for n,(k,s) in enumerate(P))
    off=set(ch); e,ok=run(d,build(),f'{k0}none',bbl,2); control=(len(e),ok,e[:1]); off=set(); last=None; w=1; it=0
    while it<limit and time.time()-t0<budget:
        it+=1; e,ok=run(d,build(),J,bbl,2)
        if not e and ok: break
        f,n,msg=next((q for q in e if q[0].endswith(f'{J}.tex')),(None,0,e[0][2] if e else 'no output'))
        live=[c for c in ch if c not in off]
        if not live: break
        if f is None: hit=[c for c in live if re.search(r'\\(?:section|subsection|caption|label|title|author|thanks|footnote)',P[c][1])][:max(1,w)] or live[:w]; w*=2
        else:
            pos=[]; ln=1
            for c,(k,s) in enumerate(P): q=accept(k,s) if c in off else s; pos.append((ln,ln+q.count('\n'))); ln=pos[-1][1]
            w=w*2 if last is not None and abs(n-last)<4 else 1; last=n
            before=[c for c in live if pos[c][0]<=n]; hit=before[-w:] or live[:w]
        off|=set(hit)
    good=labels(d/'clean.aux'); lab=labels(d/f'{J}.aux') if (d/f'{J}.aux').exists() else {}
    return {'id':i,'from':k0,'wrong':sum(lab.get(q)!=v for q,v in good.items()),'control':control,'clean':not e and ok,'iterations':it,'changes':len(ch),'given up':len(off),'share of text given up':round(size(off)/max(1,size(ch)),3),'last':e[:1],'sec':round(time.time()-t0)}
if __name__=='__main__':
    i,k=sys.argv[1:]; r=json.loads((R/'out'/f'{i}.json').read_text()); v=r.get(k)
    if 'excluded' in r or v['errors']<0 and not any((R/'w'/i/'new').rglob(f'{k}.log')) or not v['errors'] and v['pdf']: sys.exit()
    r=repair(i,k); (R/'repair').mkdir(exist_ok=True); (R/'repair'/f'{i}_{k}.json').write_text(json.dumps(r)); print(r,flush=True)

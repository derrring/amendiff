"""One paper, three ways: latexdiff as it comes (A), with manuscript-rev's rewriting (B), and --math-markup=whole (C).

Same engine (pdflatex) and the same mark style for all three. Writes data/out/<id>.json; work files in data/w/<id>/.
The rewriting is read from ~/code/dotfiles/scripts/manuscript-rev.py; the variable MR names another copy.
"""
import importlib.util,json,re,shutil,subprocess,sys,tarfile,gzip,io,os,time
from importlib.machinery import SourceFileLoader
from pathlib import Path
sys.dont_write_bytecode=True; R=Path(__file__).resolve().parents[1]/'data'
L=SourceFileLoader('m',os.environ.get('MR',str(Path.home()/'code/dotfiles/scripts/manuscript-rev.py'))); s=importlib.util.spec_from_loader('m',L); m=importlib.util.module_from_spec(s); L.exec_module(m)
ENV=dict(os.environ,max_print_line='10000',openout_any='p')
def unpack(f,d):
    shutil.rmtree(d,ignore_errors=True); d.mkdir(parents=True); b=f.read_bytes()
    if b[:4]==b'%PDF': raise ValueError('no source, PDF only')
    try: tarfile.open(fileobj=io.BytesIO(b)).extractall(d,filter='data')
    except tarfile.ReadError: (d/'main.tex').write_bytes(gzip.decompress(b) if b[:2]==b'\x1f\x8b' else b)
def flat(d,out):
    best=None
    for t in sorted(d.rglob('*.tex')):
        x=re.sub(r'(?<!\\)%.*','',t.read_text(errors='replace'))
        if re.search(r'\\documentclass',x) and re.search(r'\\begin\s*\{document\}',x):
            r=subprocess.run(['latexpand','--keep-comments',t.name],cwd=t.parent,capture_output=True,timeout=60)
            if r.returncode==0 and (best is None or len(r.stdout)>len(best[1])): best=(t,r.stdout)
    if best is None: raise ValueError('no main file')
    out.write_bytes(best[1]); return best[0]
def tex(w,j,bbl):
    if bbl: shutil.copy(bbl,w/f'{j}.bbl')
    for _ in 1,2:
        try: subprocess.run(['pdflatex','-no-shell-escape','-interaction=nonstopmode',f'{j}.tex'],cwd=w,env=ENV,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,timeout=100)
        except subprocess.TimeoutExpired: return {'errors':-1,'pdf':False,'first':['timeout'],'labels':{}}
    l=(w/f'{j}.log').read_text(errors='replace') if (w/f'{j}.log').exists() else ''; a=(w/f'{j}.aux').read_text(errors='replace') if (w/f'{j}.aux').exists() else ''
    e=re.findall(r'^! .*',l,re.M); return {'errors':len(e),'pdf':'Output written' in l,'first':e[:3],'line':re.findall(r'^l\.(\d+)',l,re.M)[:1],'labels':dict(re.findall(r'\\newlabel\{([^}]+)\}\{\{((?:[^{}]|\{[^{}]*\})*)\}',a))}
def labels(aux):
    """The number of each label, without the entries that change with the line or repeat another one."""
    return {k:v for k,v in re.findall(r'\\newlabel\{([^}]+)\}\{\{((?:[^{}]|\{[^{}]*\})*)\}',aux.read_text(errors='replace')) if 'caption@xref' not in v and not k.endswith('@cref')}
def ours(w):
    b,a=((w/f).read_text(errors='surrogateescape') for f in ('old.tex','new.tex'))
    dl={x[1]:[k[1:-1] if k[0]=='{' else k for k in x.group(2,3)] for x in m.PAIRED.finditer(b+a)}
    o,n=m.simplify_math(b,a,dl),m.simplify_math(a,b,dl); (w/'oldB.tex').write_text(o,errors='surrogateescape'); (w/'newB.tex').write_text(n,errors='surrogateescape')
    known='--append-safecmd=autoref,'+','.join(f'{c}(?:[0-9*][0-9A-Za-z*]*)?' for c in m.commands_to_mark(o,n))
    return [*(x for x in m.LATEXDIFF if 'type=' not in x),known,'oldB.tex','newB.tex']
def body(x):
    q=re.search(r'(?m)^[^%\n]*\\begin\s*\{document\}',x); t=m.re.sub(r'(?m)^.*%DIF PREAMBLE$','',x[:q.end()]); title=''.join(b[0] for b in re.finditer(r'\\DIF(add|del)begin.*?\\DIF\1end',t,re.S))
    return [e for e in m.unmarked('\\begin{document}'+title+x[q.end():]) if re.search(r'[A-Za-z0-9]',e)]
def marked(x):
    x=re.sub(r'(?<!\\)%.*','',m.re.sub(r'(?m)^.*%DIF PREAMBLE$','',x)); return sum(max(0,m.closing_brace(x,q.end())-q.end()-1) for q in re.finditer(r'\\DIF(?:add|del)(?:FL)?(?=\{)',x))
def one(i):
    out=R/'out'/f'{i}.json'; res={'id':i}; w=R/'w'/i; t0=time.time()
    try:
        for k in 'old','new': unpack(R/'src'/f'{i}_{k}.bin',w/k)
        flat(w/'old',w/'o.tex'); mt=flat(w/'new',w/'n.tex'); d=mt.parent; shutil.move(w/'o.tex',d/'old.tex'); shutil.move(w/'n.tex',d/'new.tex')
        bbl=next((p for p in [mt.with_suffix('.bbl'),*sorted(d.glob('*.bbl'))] if p.exists()),None)
        strip=lambda p: ' '.join(re.sub(r'(?<!\\)%.*','',p.read_text(errors='replace')).split())
        if strip(d/'old.tex')==strip(d/'new.tex'): raise ValueError('source unchanged')
        for f in (w/'old').rglob('*'):
            g=w/'new'/f.relative_to(w/'old')
            if f.is_file() and f.suffix.lower() in ('.pdf','.png','.jpg','.jpeg','.eps','.tikz','.pgf') and not g.exists(): g.parent.mkdir(parents=True,exist_ok=True); shutil.copy(f,g)
        shutil.copy(d/'new.tex',d/'clean.tex'); c=tex(d,'clean',bbl); res['clean']={k:v for k,v in c.items() if k!='labels'}
        if c['errors'] or not c['pdf']: raise ValueError('new version does not compile cleanly here')
        for k,cmd in (('A',['old.tex','new.tex']),('B',None),('C',['--math-markup=whole','old.tex','new.tex'])):
            t=time.time()
            try:
                cmd=cmd or ours(d)
                if k=='B': cmd=cmd[1:]
                r=subprocess.run(['latexdiff',*cmd],cwd=d,capture_output=True,timeout=150)
                (d/f'{k}.tex').write_bytes(r.stdout)
                if r.returncode or not r.stdout: raise RuntimeError(r.stderr.decode(errors='replace')[-200:])
                x=r.stdout.decode(errors='surrogateescape'); v=tex(d,k,bbl); v.pop('labels'); good=labels(d/'clean.aux'); lab=labels(d/f'{k}.aux') if (d/f'{k}.aux').exists() else {}; v['wrong']=sum(lab.get(q)!=n for q,n in good.items()); v['nlabels']=len(good)
                u=body(x); v['unmarked']=len(u); v['list']=u; v['pre']=len(m.unmarked(x))-len(u); v['chars']=marked(x); v['sec']=round(time.time()-t); res[k]=v
            except Exception as e: res[k]={'errors':-1,'pdf':False,'first':[f'{type(e).__name__}: {str(e)[-200:]}']}
    except Exception as e: res['excluded']=f'{type(e).__name__}: {e}'
    res['sec']=round(time.time()-t0); out.write_text(json.dumps(res)); return res
if __name__=='__main__':
    (R/'out').mkdir(exist_ok=True)
    for i in sys.argv[1:]:
        r=one(i); print(i,r.get('excluded') or {k:(r[k]['errors'],r[k].get('wrong'),r[k].get('unmarked'),r[k].get('chars')) for k in 'ABC'},r['sec'],'s',flush=True)

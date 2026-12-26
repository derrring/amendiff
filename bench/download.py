"""Download the first and the latest source of each paper in papers.json to data/src/, one every three seconds."""
import urllib.request,json,time
from pathlib import Path
H=Path(__file__).resolve().parent; (H.parent/'data/src').mkdir(parents=True,exist_ok=True)
for o in json.load(open(H/'papers.json')):
    for k,v in (('old',1),('new',o['v'])):
        f=H.parent/'data/src'/f"{o['id']}_{k}.bin"
        if f.exists(): continue
        for t in range(3):
            try:
                r=urllib.request.urlopen(urllib.request.Request(f"https://export.arxiv.org/e-print/{o['id']}v{v}",headers={'User-Agent':'python-urllib'}),timeout=60); f.write_bytes(r.read()); print(f.name,r.headers.get('Content-Type'),f.stat().st_size,flush=True); break
            except Exception as e: print(f.name,e,flush=True); time.sleep(20)
        time.sleep(3)

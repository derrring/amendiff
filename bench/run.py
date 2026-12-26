"""Run the whole evaluation: every paper of papers.json, or those named, then the repair, then the summary."""
import json,subprocess,sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
H=Path(__file__).resolve().parent; WORKERS=6
def run(job):
    r=subprocess.run([sys.executable,*map(str,job)],capture_output=True,text=True,timeout=900); print((r.stdout or r.stderr[-300:]).strip()[:260],flush=True)
if __name__=='__main__':
    ids=sys.argv[1:] or [o['id'] for o in json.loads((H/'papers.json').read_text())]
    with ThreadPoolExecutor(WORKERS) as p:
        list(p.map(run,[(H/'compare.py',i) for i in ids])); list(p.map(run,[(H.parent/'prototype/repair.py',i,k) for i in ids for k in 'AB']))
    subprocess.run([sys.executable,H/'summary.py'],check=True)

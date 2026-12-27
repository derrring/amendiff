"""Take papers with a second version from each of some arXiv categories, in listing order.

select_papers.py wrote papers.json, the first ten of each of four categories. select_papers.py 10 5 fresh.json wrote the
five after those. release.json has the first two of each of ten others:
select_papers.py 0 2 release.json cs.LG cs.CL cs.LO astro-ph.GA hep-th physics.flu-dyn quant-ph stat.ME econ.TH math.CO
"""
import urllib.request,urllib.parse,re,sys,time,json
from pathlib import Path
SKIP,COUNT,FILE=(int(sys.argv[1]),int(sys.argv[2]),sys.argv[3]) if len(sys.argv)>1 else (0,10,'papers.json')
out=[]
for cat in sys.argv[4:] or ('math.NA','math.AP','math.OC','math.PR'):
    q=urllib.parse.urlencode({'search_query':f'cat:{cat} AND submittedDate:[202603020000 TO 202603130000]','max_results':200,'sortBy':'submittedDate','sortOrder':'ascending'})
    for t in range(3):
        try: x=urllib.request.urlopen(urllib.request.Request('https://export.arxiv.org/api/query?'+q,headers={'User-Agent':'python-urllib'}),timeout=40).read().decode(); break
        except Exception as e: print(cat,e); time.sleep(5)
    e=re.findall(r'<entry>(.*?)</entry>',x,re.S); r=[]
    for a in e:
        i=re.search(r'<id>http://arxiv.org/abs/([^<]+)v(\d+)</id>',a); prim=re.search(r'primary_category[^>]*term="([^"]+)"',a)[1]
        if int(i[2])>1 and prim==cat and not any(i[1]==o['id'] for o in out) and 'withdrawn' not in a.lower(): r.append({'id':i[1],'v':int(i[2]),'cat':cat})
    print(cat,'entries',len(e),'with two or more versions, primary here',len(r)); out+=r[SKIP:SKIP+COUNT]; time.sleep(3)
json.dump(out,open(Path(__file__).resolve().parent/FILE,'w')); print(len(out),[o['id']+'v'+str(o['v']) for o in out])

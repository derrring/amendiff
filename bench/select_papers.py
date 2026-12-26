"""Take the first ten papers with a second version in each of four arXiv categories, in listing order; write papers.json."""
import urllib.request,urllib.parse,re,time,json
from pathlib import Path
out=[]
for cat in ('math.NA','math.AP','math.OC','math.PR'):
    q=urllib.parse.urlencode({'search_query':f'cat:{cat} AND submittedDate:[202603020000 TO 202603130000]','max_results':200,'sortBy':'submittedDate','sortOrder':'ascending'})
    for t in range(3):
        try: x=urllib.request.urlopen(urllib.request.Request('https://export.arxiv.org/api/query?'+q,headers={'User-Agent':'python-urllib'}),timeout=40).read().decode(); break
        except Exception as e: print(cat,e); time.sleep(5)
    e=re.findall(r'<entry>(.*?)</entry>',x,re.S); r=[]
    for a in e:
        i=re.search(r'<id>http://arxiv.org/abs/([^<]+)v(\d+)</id>',a); prim=re.search(r'primary_category[^>]*term="([^"]+)"',a)[1]
        if int(i[2])>1 and prim==cat and not any(i[1]==o['id'] for o in out) and 'withdrawn' not in a.lower(): r.append({'id':i[1],'v':int(i[2]),'cat':cat})
    print(cat,'entries',len(e),'with two or more versions, primary here',len(r)); out+=r[:10]; time.sleep(3)
json.dump(out,open(Path(__file__).resolve().parent/'papers.json','w')); print(len(out),[o['id']+'v'+str(o['v']) for o in out])

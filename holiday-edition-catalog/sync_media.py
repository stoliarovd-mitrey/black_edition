import json,re,pathlib,urllib.parse,time
import requests
from bs4 import BeautifulSoup
ROOT=pathlib.Path(__file__).resolve().parent
BASE='https://caviar.global/on-stock/'
session=requests.Session()
session.headers['User-Agent']='Mozilla/5.0 (compatible; Caviar catalog preview)'
def get(url):
    r=session.get(url,timeout=25);r.raise_for_status();return r
def absolute(s,base):
    return urllib.parse.urljoin(base,s)
def urls(node,base):
    out=[]
    for im in node.select('img, source'):
        for attr in ('data-original','data-lazy-src','data-src','src','data-srcset','srcset'):
            val=im.get(attr,'')
            if not val: continue
            for v in (val.split(',') if 'srcset' in attr else [val]):
                u=v.strip().split(' ')[0]
                if u and not u.startswith('data:') and not re.search(r'logo|sprite|placeholder|icon|blank|loader|pixel',u,re.I):out.append(absolute(u,base))
    for elem in [node]+node.select('[style],[data-background],[data-bg]'):
        for u in re.findall(r'url\(["\']?([^"\')]+)',elem.get('style','')):out.append(absolute(u,base))
        for attr in ('data-background','data-bg'):
            if elem.get(attr):out.append(absolute(elem[attr],base))
    return list(dict.fromkeys(out))
page=BeautifulSoup(get(BASE).text,'html.parser')
slugs=["titanium_id28882","black-prince_id28865","emperor_id28862","trump-x-bitcoin_id28821","shadow_id28814","obsidian_id28501","golden-rose_id28524","rage_id28293","drive_id28294","extreme-impulse_id28243","stargazer_id28496","twin-spin_id28495","windigo_id28292","silver_id28978","dark-cherry_id28880","vector_id28871"]
out={}
assets=ROOT/'images';assets.mkdir(exist_ok=True)
for slug in slugs:
    pid=slug.rsplit('id',1)[-1]
    anchors=[a for a in page.select('a[href]') if re.search(r'id'+pid+r'(?:/|\?|$)',a['href'])]
    href=absolute(anchors[0]['href'],BASE) if anchors else BASE+slug
    candidates=[]
    for a in anchors:
        n=a
        for _ in range(4):
            if not n or n.name in ('body','main','html'):break
            if len(n.select('a[href*="_id"]'))>4:break
            candidates+=urls(n,BASE)
            if candidates:break
            n=n.parent
    if not candidates:
        try:
            p=BeautifulSoup(get(href).text,'html.parser')
            m=p.select_one('meta[property="og:image"]')
            if m and m.get('content'):candidates.append(absolute(m['content'],href))
        except Exception as exc:print('product page',slug,exc)
    item={'url':href}
    for u in dict.fromkeys(candidates):
        try:
            r=get(u);ct=r.headers.get('Content-Type','').split(';')[0];ext={'image/jpeg':'.jpg','image/png':'.png','image/webp':'.webp','image/avif':'.avif'}.get(ct)
            if not ext or len(r.content)<5000:continue
            from PIL import Image
            import io
            im=Image.open(io.BytesIO(r.content))
            if im.width<160 or im.height<160:continue
            filename=slug+ext;(assets/filename).write_bytes(r.content);item['image']='images/'+filename;print(slug,im.size,u);break
        except Exception as exc:print('candidate failed',slug,str(exc)[:180])
    out[slug]=item
(ROOT/'media.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print('Images obtained:',sum('image' in v for v in out.values()),'/',len(slugs))

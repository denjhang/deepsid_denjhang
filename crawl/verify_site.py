"""检查 web/ 里被引用但本地不存在的静态资源

    python -I verify_site.py [web 目录]

抓取时漏掉、或服务器上本来就 404 的引用都会列出来（后者见 WEB_MIRROR.md）。
"""
import os
import re
import sys
import urllib.parse

import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(common.ROOT, "web")
missing=set()
def check(rel):
    p=os.path.join(ROOT,*rel.split('/'))
    return os.path.isfile(p)
pat_src=re.compile(r'''(?:src|href)\s*=\s*["']([^"']+)["']''')
pat_str=re.compile(r'''["']([A-Za-z0-9_./-]+\.(?:js|wasm|css|json|png|svg|jpg|woff2?))["']''')
pat_worker=re.compile(r'''new\s+Worker\(\s*["']([^"']+)["']''')
for dp,_,fs in os.walk(ROOT):
    for f in fs:
        if not f.lower().endswith(('.html','.htm','.css','.js','.json')): continue
        fp=os.path.join(dp,f)
        rel=os.path.relpath(fp,ROOT).replace(os.sep,'/')
        try: t=open(fp,encoding='utf-8',errors='replace').read()
        except Exception: continue
        cands=set()
        for p in (pat_src,pat_str,pat_worker):
            for m in p.finditer(t):
                r=m.group(1)
                if r.startswith(('http','//','data:','#','mailto:','javascript:','php/','/php/','music/','/music/')): continue
                cands.add(r.split('?')[0].split('#')[0])
        for c in cands:
            res=urllib.parse.urljoin(rel,c).lstrip('/')
            if res.startswith('http'): continue
            if not check(res): missing.add(res)
print("missing local assets:", len(missing))
for m in sorted(missing)[:40]: print("  ",m)

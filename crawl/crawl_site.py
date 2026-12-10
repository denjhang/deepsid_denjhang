"""抓 DeepSID 前端静态站点（HTML/CSS/JS/WASM/图片）→ web/

    python -I crawl_site.py [web 目录]

递归解析 HTML/CSS/JS 里的引用，只抓静态资源：
  * 不抓 php/（服务端动态接口，由 localserve.py 复刻）
  * 不抓 music/（音频数据，由 dl.py 下到 music/）

抓不到的引用（服务器上本来就没有的 jsidplay2.js、*.temp.asm.js 等）会打印出来，
不影响运行，详见 WEB_MIRROR.md。
"""
import os
import re
import sys
import time
import urllib.parse
import urllib.request

import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(common.ROOT, "web")

ASSET_EXT = (".js", ".css", ".wasm", ".png", ".jpg", ".jpeg", ".gif", ".svg",
             ".ico", ".woff", ".woff2", ".ttf", ".json", ".webmanifest",
             ".html", ".htm")

PATTERNS = (
    re.compile(r'''(?:src|href)\s*=\s*["']([^"']+)["']'''),
    re.compile(r'''url\(\s*["']?([^"')]+)["']?\s*\)'''),
    re.compile(r'''new\s+Worker\(\s*["']([^"']+)["']'''),
    re.compile(r'''["']([A-Za-z0-9_./-]+\.(?:js|wasm|css|json))["']'''),
)


def fetch(rel, tries=4):
    url = urllib.parse.urljoin(common.BASE, rel)
    op = common.opener()
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": common.UA, "Referer": common.BASE})
            with op.open(req, timeout=60) as resp:
                return resp.read()
        except Exception as e:
            if a == tries - 1:
                print("FAIL", rel, e)
                return None
            time.sleep(1 + a)


def refs(text, base_rel):
    """从 HTML/CSS/JS 文本里抽出同站资源引用（相对当前文件解析）。"""
    raw = set()
    for p in PATTERNS:
        raw.update(m.group(1) for m in p.finditer(text))

    out = set()
    for r in raw:
        if r.startswith(("http://", "https://", "//", "data:", "#",
                         "mailto:", "javascript:")):
            if r.startswith(("//deepsid", "https://deepsid.chordian.net")):
                r = urllib.parse.urlparse(
                    ("https:" + r) if r.startswith("//") else r).path
            else:
                continue
        if r.lstrip("/").startswith(("php/", "music/")):
            continue                                   # 动态接口和音频不走这里
        p = urllib.parse.urljoin(base_rel, r.split("?")[0].split("#")[0])
        if p.startswith("http"):
            p = urllib.parse.urlparse(p).path
        p = p.lstrip("/")
        if p:
            out.add(p)
    return out


seen, queue, total = set(), [""], 0
while queue:
    rel = queue.pop(0)
    if rel in seen:
        continue
    seen.add(rel)
    if rel and not rel.lower().endswith(ASSET_EXT):
        continue
    blob = fetch(rel)
    if blob is None:
        continue
    dst = os.path.join(OUT, *rel.split("/")) if rel else os.path.join(OUT, "index.html")
    os.makedirs(os.path.dirname(dst) or OUT, exist_ok=True)
    with open(dst, "wb") as f:
        f.write(blob)
    total += len(blob)
    if (rel or "index.html").lower().endswith((".html", ".htm", ".css", ".js",
                                               ".json", ".webmanifest")):
        queue.extend(r for r in refs(blob.decode("utf-8", "replace"), rel or "index.html")
                     if r not in seen)
    print(f"{len(blob):9d}  {rel}")
    time.sleep(0.05)

print(f"\nDONE files={len(seen)} bytes={total} -> {OUT}")
print("注意：官方 Images/Fonts 是单独 zip，见 README 的下载清单。")

"""Crawl DeepSID collection trees -> manifest with full server paths."""
import json, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "https://deepsid.chordian.net/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
OUT, COLLS = sys.argv[1], sys.argv[2].split(",")

def api(folder, tries=5):
    q = urllib.parse.urlencode({"folder": folder, "searchType": "#all#",
                                "searchQuery": "", "searchHere": 0, "page": 1})
    for a in range(tries):
        try:
            r = urllib.request.Request(BASE + "php/music.php?" + q, headers={
                "User-Agent": UA, "X-Requested-With": "XMLHttpRequest", "Referer": BASE})
            return json.load(urllib.request.urlopen(r, timeout=90))
        except Exception as e:
            if a == tries - 1:
                print(f"FAIL {folder}: {e}", file=sys.stderr); return None
            import time; time.sleep(1 + a)

def crawl(root):
    files, level, seen = [], [root], {root}
    while level:
        with ThreadPoolExecutor(8) as ex:
            results = list(ex.map(lambda d: (d, api(d)), level))
        nxt = []
        for folder, d in results:
            if not d: continue
            for f in d.get("files", []):
                fn = f["filename"]
                full = fn if fn.startswith("_") or fn.startswith("$") or "/" in fn \
                       else folder.rstrip("/") + "/" + fn
                files.append(full)
            for sub in d.get("folders", []):
                p = folder.rstrip("/") + "/" + sub["foldername"]
                if p not in seen:
                    seen.add(p); nxt.append(p)
        print(f"  level {len(level)} folders -> {len(files)} files, next {len(nxt)}", file=sys.stderr)
        level = nxt
    return sorted(set(files))

out = []
for coll in COLLS:
    fs = crawl("/" + coll)
    print(f"{coll}: {len(fs)}", file=sys.stderr)
    slug = coll.strip("_ ").split()[0].lower()
    for fn in fs:
        out.append({"url": BASE + "music/" + urllib.parse.quote(fn),
                    "path": fn, "collection": slug})
json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
print(f"{OUT}: {len(out)}")

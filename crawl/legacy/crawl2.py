"""Parallel crawl of DeepSID collection trees -> manifest.json of file URLs."""
import json, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "https://deepsid.chordian.net/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
OUT = sys.argv[1]
COLLS = sys.argv[2].split(",")   # e.g. "_Compute's Gazette SID Collection"

def api(folder, page=1, tries=5):
    q = urllib.parse.urlencode({"folder": folder, "searchType": "#all#",
                                "searchQuery": "", "searchHere": 0, "page": page})
    url = BASE + "php/music.php?" + q
    for a in range(tries):
        try:
            r = urllib.request.Request(url, headers={
                "User-Agent": UA, "X-Requested-With": "XMLHttpRequest", "Referer": BASE})
            return json.load(urllib.request.urlopen(r, timeout=90))
        except Exception as e:
            if a == tries - 1:
                print(f"FAIL {folder} {e}", file=sys.stderr)
                return None
            time.sleep(1 + a)

def crawl(root):
    files, queue, done = set(), [root], 0
    with ThreadPoolExecutor(8) as ex:
        while queue:
            batch, queue = queue, []
            for d in ex.map(api, batch):
                done += 1
                if not d:
                    continue
                for f in d.get("files", []):
                    files.add(f["filename"])
                for sub in d.get("folders", []):
                    queue.append(batch_dir(sub, d) if False else None)
            break
    return files

# simpler: BFS iterative with pool per level
def crawl_level(root):
    files, level, seen = set(), [root], set()
    while level:
        nxt = []
        with ThreadPoolExecutor(8) as ex:
            results = list(ex.map(lambda d: (d, api(d)), level))
        for folder, d in results:
            if not d:
                continue
            for f in d.get("files", []):
                files.add(f["filename"])
            for sub in d.get("folders", []):
                p = folder.rstrip("/") + "/" + sub["foldername"]
                if p not in seen:
                    seen.add(p); nxt.append(p)
            for p in d.get("pages") and [] or []:
                pass
        print(f"  level done: {len(level)} folders, {len(files)} files, {len(nxt)} next", file=sys.stderr)
        level = nxt
    return files

manifest = []
for coll in COLLS:
    fs = crawl_level("/" + coll)
    print(f"{coll}: {len(fs)} files", file=sys.stderr)
    for fn in sorted(fs):
        if not fn.lower().endswith((".sid", ".mus")):
            continue
        manifest.append({"url": BASE + "music/" + urllib.parse.quote(fn),
                         "file": fn, "collection": coll.strip("_ ").split()[0].lower()})
json.dump(manifest, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
print(f"manifest {OUT}: {len(manifest)} entries")

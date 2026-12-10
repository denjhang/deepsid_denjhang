import json, os, sys, time, urllib.parse, urllib.request

BASE = "https://deepsid.chordian.net/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
OUT = sys.argv[1]

def api(folder, page=1, tries=4):
    q = urllib.parse.urlencode({"folder": folder, "searchType": "#all#",
                                "searchQuery": "", "searchHere": 0, "page": page})
    for a in range(tries):
        try:
            r = urllib.request.Request(BASE + "php/music.php?" + q, headers={
                "User-Agent": UA, "X-Requested-With": "XMLHttpRequest", "Referer": BASE})
            return json.load(urllib.request.urlopen(r, timeout=90))
        except Exception as e:
            if a == tries - 1:
                print("  ! api fail", folder, e, file=sys.stderr)
                return {"folders": [], "files": []}
            time.sleep(1.5 * (a + 1))

def walk(folder, acc, depth=0):
    d = api(folder)
    for f in d.get("files", []):
        acc.append(f["filename"])
    for sub in d.get("folders", []):
        name = sub["foldername"]
        # playlist-style folders ($...) already contain full paths in files; don't recurse into them twice
        walk(folder + "/" + name, acc, depth + 1)
    if depth == 0:
        print(f"  {folder}: total so far {len(acc)}", file=sys.stderr)

COLLECTIONS = {
    "_Compute's Gazette SID Collection": "cgsc",
    "_SID Happens": "sidhappens",
    "_Exotic SID Tunes Collection": "estc",
}

manifest, summary = [], {}
for coll, slug in COLLECTIONS.items():
    acc = []
    walk("/" + coll, acc)
    uniq = sorted(set(acc))
    summary[coll] = len(uniq)
    for fn in uniq:
        url = BASE + "music/" + urllib.parse.quote(fn)
        rel = fn.split("/", 1)[1] if "/" in fn else fn
        if not rel.lower().endswith((".sid", ".mus")):
            continue
        manifest.append({"url": url, "file": rel, "collection": slug})
    print(f"{coll}: {len(uniq)} unique files", file=sys.stderr)

json.dump({"summary": summary, "files": manifest}, open(OUT, "w", encoding="utf-8"),
          ensure_ascii=False, indent=0)
print(json.dumps(summary, indent=1))

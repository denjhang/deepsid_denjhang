import json, os, sys, urllib.parse, urllib.request

BASE = "https://deepsid.chordian.net/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

def api(path):
    req = urllib.request.Request(BASE + path, headers={
        "User-Agent": UA, "X-Requested-With": "XMLHttpRequest", "Referer": BASE})
    return json.load(urllib.request.urlopen(req, timeout=60))

def search(qtype, query, page=1):
    q = urllib.parse.urlencode({"folder": "", "searchType": qtype, "searchQuery": query,
                                "searchHere": 0, "page": page})
    return api("php/music.php?" + q)

def collect(qtype, query):
    first = search(qtype, query)
    files = list(first["files"])
    for p in range(2, (first.get("pages") or 1) + 1):
        files += search(qtype, query, p)["files"]
    print(f"{query}: results={first.get('results')} fetched={len(files)}")
    return files

def run(qtype, query, outdir):
    os.makedirs(outdir, exist_ok=True)
    files = collect(qtype, query)
    used, meta, new = {}, [], 0
    for f in files:
        full = f["filename"]
        base = os.path.basename(full)
        key = base.lower()            # Windows FS is case-insensitive
        if key in used and used[key] != full:
            coll = full.split("/")[0].strip("_$").replace(" ", "")
            base = coll + "__" + base
            key = base.lower()
        used[key] = full
        dst = os.path.join(outdir, base)
        if not (os.path.exists(dst) and os.path.getsize(dst) > 100):
            url = BASE + "music/" + urllib.parse.quote(full)
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": BASE})
            blob = urllib.request.urlopen(req, timeout=60).read()
            assert blob[:4] in (b"PSID", b"RSID"), (full, blob[:8])
            open(dst, "wb").write(blob)
            new += 1
        meta.append({k: f.get(k) for k in ("id","filename","player","lengths","sidmodel",
                    "clockspeed","type","subtunes","author","released","tags")},
                    )
        meta[-1]["saved_as"] = base
    json.dump(meta, open(os.path.join(outdir, "_index.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"  {len(meta)} entries, {new} new -> {outdir}")

if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], sys.argv[3])

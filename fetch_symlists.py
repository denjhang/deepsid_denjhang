"""从 deepsid.chordian.net 抓取全部 $ 播放列表的真实内容 → data/symlists.json

为什么必须联网抓：官方 `DeepSID_Database.zip` 里 `symlists` 表是空的
（"There are no playlists."），播放列表内容只存在线站数据库里。

用法:
    python -I fetch_symlists.py [--proxy http://127.0.0.1:7890] [--port 8769]

输出结构:
    {"$0Day AA Rated": {"owner": "0Day", "files": [
        {"filename": "_High Voltage SID Collection/...sid", "substname": "03. HVSC/..."}]}}
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "symlists.json")
BASE = "https://deepsid.chordian.net/php/music.php"
HEADERS = {"X-Requested-With": "XMLHttpRequest",
           "Referer": "https://deepsid.chordian.net/",
           "User-Agent": "Mozilla/5.0"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--db", default=os.path.join(HERE, "data", "deepsid.db"))
    ap.add_argument("--delay", type=float, default=0.2)
    a = ap.parse_args()

    import sqlite3
    con = sqlite3.connect(a.db)
    names = [r[0] for r in con.execute(
        'SELECT collection_path FROM folders WHERE collection_path LIKE "$%" '
        'ORDER BY collection_path')]
    con.close()
    print(f"播放列表 {len(names)} 个")

    handler = urllib.request.ProxyHandler({"http": a.proxy, "https": a.proxy}) if a.proxy else None
    opener = urllib.request.build_opener(*([handler] if handler else []))

    out = {}
    if os.path.isfile(OUT):
        out = json.load(open(OUT, encoding="utf-8"))

    for i, name in enumerate(names, 1):
        if (name in out and out[name].get("files")
                and out[name]["files"] and "start" in out[name]["files"][0]):
            continue
        page, files, owner = 1, [], ""
        while True:
            url = f"{BASE}?folder={urllib.parse.quote('/' + name)}&page={page}"
            req = urllib.request.Request(url, headers=HEADERS)
            try:
                data = json.loads(opener.open(req, timeout=60).read())
            except Exception as e:
                print(f"  ! {name} page {page}: {e}")
                break
            if data.get("status") != "ok":
                print(f"  ! {name}: {data.get('message')}")
                break
            owner = data.get("owner") or owner
            for f in data.get("files") or []:
                files.append({"filename": f.get("filename", ""),
                              "substname": f.get("substname", ""),
                              "start": f.get("startsubtune")})
            pages = int(data.get("pages") or 0)
            if not pages or page >= pages:
                break
            page += 1
            time.sleep(a.delay)
        out[name] = {"owner": owner, "files": files}
        print(f"[{i}/{len(names)}] {name}: {len(files)} 首  (owner={owner})")
        json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        time.sleep(a.delay)

    total = sum(len(v["files"]) for v in out.values())
    print(f"完成：{len(out)} 个列表 / {total} 条 → {OUT}")


if __name__ == "__main__":
    sys.exit(main())

"""从线上抓 CSDb 竞赛目录的内容与顺序 → data/csdb_compos.json

为什么不能只靠数据库：官方 dump 的 `competitions_cache` 里名次是全的，但
**展示顺序**是上游按 CSDb web service 的返回顺序来的，数据库里没有这个顺序
（`SELECT ... WHERE event_id` 没有 ORDER BY）。本地要 1:1，只能照线上抄一份。

用法:
    python -I fetch_csdb_compos.py [--proxy http://127.0.0.1:7890]

输出:
    {"The Party 1993": [{"filename": "...sid", "substname": "03. ..."}, ...]}
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "csdb_compos.json")
BASE = "https://deepsid.chordian.net/php/music.php"
HEADERS = {"X-Requested-With": "XMLHttpRequest",
           "Referer": "https://deepsid.chordian.net/",
           "User-Agent": "Mozilla/5.0"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--db", default=os.path.join(HERE, "data", "deepsid.db"))
    ap.add_argument("--delay", type=float, default=0.15)
    a = ap.parse_args()

    con = sqlite3.connect(a.db)
    comps = [r[0] for r in con.execute("SELECT competition FROM competitions ORDER BY competition")]
    con.close()
    print(f"竞赛目录 {len(comps)} 个")

    handler = urllib.request.ProxyHandler({"http": a.proxy, "https": a.proxy}) if a.proxy else None
    opener = urllib.request.build_opener(*([handler] if handler else []))

    out = json.load(open(OUT, encoding="utf-8")) if os.path.isfile(OUT) else {}
    for i, name in enumerate(comps, 1):
        if name in out:
            continue
        url = f"{BASE}?folder={urllib.parse.quote('/CSDb Music Competitions/' + name)}"
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            data = json.loads(opener.open(req, timeout=60).read())
        except Exception as e:
            print(f"  ! {name}: {e}")
            continue
        out[name] = [{"filename": f.get("filename", ""), "substname": f.get("substname", "")}
                     for f in (data.get("files") or [])]
        if i % 25 == 0 or i == len(comps):
            print(f"[{i}/{len(comps)}] {sum(len(v) for v in out.values())} 条")
            json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        time.sleep(a.delay)

    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"完成：{len(out)} 个竞赛 / {sum(len(v) for v in out.values())} 条 → {OUT}")


if __name__ == "__main__":
    sys.exit(main())

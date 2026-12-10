"""从线上抓 CGSC 每个 .mus 的真实播放器名 → data/cgsc_players.json

为什么需要：CGSC 的 `.mus` 在数据库里 player 字段是空的，上游 `music.php`
这样补齐：

    $player = in_array(str_replace('.mus', '.str', $file), $files)
        ? "Stereo_SidPlayer" : "SidPlayer";

也就是**看同目录有没有同名 `.str`**。`.str` 是配套声道文件，网页上不显示，
所以镜像里没下载它。这里直接问线上要结果，落到一个 JSON 里，
本地服务照抄 player 字段，不必再复制上万个 .str。

用法:
    python -I fetch_cgsc_players.py [--proxy http://127.0.0.1:7890]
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
OUT = os.path.join(HERE, "data", "cgsc_players.json")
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
    dirs = sorted({r[0].rsplit("/", 1)[0] for r in con.execute(
        "SELECT collection_path FROM files WHERE collection_path LIKE ?",
        ("_Compute's Gazette SID Collection/%",))})
    con.close()
    print(f"CGSC 目录 {len(dirs)} 个")

    handler = urllib.request.ProxyHandler({"http": a.proxy, "https": a.proxy}) if a.proxy else None
    opener = urllib.request.build_opener(*([handler] if handler else []))

    out = json.load(open(OUT, encoding="utf-8")) if os.path.isfile(OUT) else {}
    for i, d in enumerate(dirs, 1):
        url = f"{BASE}?folder={urllib.parse.quote('/' + d)}"
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            data = json.loads(opener.open(req, timeout=60).read())
        except Exception as e:
            print(f"  ! {d}: {e}")
            continue
        for f in data.get("files") or []:
            raw = f.get("playerraw") or ""
            if raw:
                out[d + "/" + f["filename"]] = raw
        if i % 20 == 0 or i == len(dirs):
            print(f"[{i}/{len(dirs)}] {len(out)} 条")
            json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        time.sleep(a.delay)

    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    stereo = sum(1 for v in out.values() if v == "Stereo_SidPlayer")
    print(f"完成：{len(out)} 条（其中 Stereo_SidPlayer {stereo}）→ {OUT}")


if __name__ == "__main__":
    sys.exit(main())

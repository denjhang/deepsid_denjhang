"""核对所有 `$` 播放列表 + CSDb 竞赛引用的文件是否都落在 4 个真实集合里

    python -I checkplaylists.py [out.json]

结论（2026-12-09 全量遍历过）：顶层 151 个播放列表/竞赛目录引用的文件
**100% 落在 HVSC / CGSC / SID Happens / Exotic** 内，不会指向外部，
所以不需要额外下载第 5 个集合。
"""
import collections
import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

COLLS = {"_High Voltage SID Collection",
         "_Compute's Gazette SID Collection",
         "_SID Happens",
         "_Exotic SID Tunes Collection"}

OUT = sys.argv[1] if len(sys.argv) > 1 else common.cache_path("playlists_check.json")

root = common.listing("")
if not root:
    sys.exit("拿不到根目录")
tops = [f["foldername"] for f in root["folders"]]
print("顶层条目", len(tops))

targets = [t for t in tops if t.startswith("$") or t == "CSDb Music Competitions"]
print("要走的列表:", len(targets))


def walk(folder):
    """BFS 收一棵列表树的全部文件（目录浏览给的是 basename，要自己拼）。"""
    out, level, seen = set(), [folder], {folder}
    while level:
        nxt = []
        for fd in level:
            d = common.listing(fd)
            if not d:
                continue
            for f in d.get("files", []):
                fn = f["filename"]
                out.add(fn if ("/" in fn or fn.startswith(("_", "$")))
                        else fd.rstrip("/") + "/" + fn)
            for s in d.get("folders", []):
                p = fd.rstrip("/") + "/" + s["foldername"]
                if p not in seen:
                    seen.add(p)
                    nxt.append(p)
        level = nxt
    return out


outside, per, total = collections.Counter(), {}, 0
for t in targets:
    files = walk("/" + t)
    total += len(files)
    bad = {f for f in files if f.split("/")[0] not in COLLS}
    if bad:
        outside[t] = len(bad)
        print(f"  OUTSIDE {t}: {len(bad)} 个，例如 {list(bad)[:2]}")
    per[t] = len(files)

print("引用条目总数:", total)
print("指向集合外的列表数:", len(outside))
common.dump_json(OUT, {"per": per, "outside": dict(outside)})
print("->", OUT)

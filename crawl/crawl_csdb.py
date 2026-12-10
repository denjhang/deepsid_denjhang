"""爬 CSDb Music Competitions：889 个扁平叶子目录 → csdb.json

    python -I crawl_csdb.py [out.json]

输出与 crawl_final.py 同构：{"/CSDb Music Competitions": {...}, ".../<竞赛名>": {...}}
每个文件条目的 filename 是完整服务器路径（CSDb 目录是指向 HVSC 文件的视图）。
"""
import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else common.cache_path("csdb.json")
ROOT = "/CSDb Music Competitions"

root = common.listing(ROOT)
if not root:
    sys.exit("拿不到 " + ROOT)
names = [s["foldername"] for s in root.get("folders", [])]
print(f"compos: {len(names)}")

tree = {ROOT: {"folders": names, "files": []}}
for i, name in enumerate(names, 1):
    path = ROOT + "/" + name
    d = common.listing(path)
    if d:
        tree[path] = {"folders": [s.get("foldername") for s in d.get("folders", [])],
                      "files": [f.get("filename") for f in d.get("files", [])]}
    if i % 25 == 0:
        print(f"[{i}/{len(names)}]")
        common.dump_json(OUT, tree)

common.dump_json(OUT, tree)
print("DONE nodes", len(tree), "files", sum(len(v["files"]) for v in tree.values()))
print("->", OUT)

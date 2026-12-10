"""逐层 BFS 爬 DeepSID 整棵目录树 → tree.json

    python -I crawl_tree.py [out.json]

输出 {"<网页路径>": {"folders":[子目录名...], "files":[filename...]}}
`files` 保留原始值：目录浏览给纯文件名，搜索结果给完整服务器路径。

只做最简单的 BFS，不区分搜索快捷键（`^`）和重定向目录（`rf_path`）。
要一次爬全（含这两类）请用 crawl_final.py。
"""
import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else common.cache_path("tree.json")

tree, level, seen = {}, [""], {""}
depth = 0
while level:
    nxt = []
    for folder in level:
        d = common.listing(folder)
        if not d:
            continue
        names = [s["foldername"] for s in d.get("folders", [])]
        tree[folder] = {"folders": names,
                        "files": [f["filename"] for f in d.get("files", [])]}
        for name in names:
            p = (folder + "/" + name) if folder else "/" + name
            if p not in seen:
                seen.add(p)
                nxt.append(p)
    depth += 1
    print(f"depth {depth}: nodes={len(tree)} "
          f"files={sum(len(v['files']) for v in tree.values())} next={len(nxt)}")
    level = nxt
    common.dump_json(OUT, tree)

print("TOTAL nodes:", len(tree),
      "file entries:", sum(len(v["files"]) for v in tree.values()))
print("->", OUT)

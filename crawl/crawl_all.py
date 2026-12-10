"""全量串行爬 DeepSID 目录树，可断点续爬 → tree.json

    python -I crawl_all.py [out.json]

和 crawl_tree.py 的区别：这个是**队列式**（不是分层），失败节点会放回队尾重试，
已有 tree.json 会自动续爬。适合跑到一半被打断后接着跑。

仍然不处理 `^` 搜索快捷键和 rf_path 重定向，要一次爬全请用 crawl_final.py。
"""
import os
import sys
import time

import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else common.cache_path("tree.json")
tree = common.load_json(OUT) if os.path.exists(OUT) else {}


def enqueue(folder, names, q, seen):
    for name in names:
        p = (folder + "/" + name) if folder else "/" + name
        if p not in seen:
            seen.add(p)
            q.append(p)


queue, seen = [], set(tree)
if tree:
    for folder, node in tree.items():
        enqueue(folder, node.get("folders", []), queue, seen)
else:
    queue.append("")
    seen.add("")

while queue:
    folder = queue.pop(0)
    if folder in tree:
        continue
    d = common.listing(folder)
    if d is None:
        queue.append(folder)
        time.sleep(3)
        continue
    tree[folder] = {"folders": [s["foldername"] for s in d.get("folders", [])],
                    "files": [f["filename"] for f in d.get("files", [])]}
    enqueue(folder, tree[folder]["folders"], queue, seen)
    if len(tree) % 20 == 0:
        common.dump_json(OUT, tree)
        print(f"nodes={len(tree)} queue={len(queue)} "
              f"files={sum(len(v['files']) for v in tree.values())}")
    time.sleep(0.2)

common.dump_json(OUT, tree)
print("DONE nodes", len(tree),
      "files", sum(len(v["files"]) for v in tree.values()))
print("->", OUT)

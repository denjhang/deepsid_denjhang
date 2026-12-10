"""全量爬 DeepSID 目录树，正确处理三种特殊条目 → tree.json

    python -I crawl_final.py [out.json]

  1. 普通目录          -> 递归
  2. ss_type 搜索快捷  -> 用 searchType/ss_query 搜索，结果当作该目录的文件
                          （`^000New in HVSC update #85` 这类，网页上有内容但不落盘）
  3. rf_path 重定向    -> 只记 redirect，子项本身就是别处的文件（GROUPS 成员目录）

断点续爬：已有的 tree.json 会被读进来，只补没爬过的节点；每 20 个节点落盘一次。
实测并发会触发 500，所以这里串行 + 0.15 s 间隔。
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

queue, seen = [], set(tree)
if tree:
    for folder, node in tree.items():
        for name in node.get("folders", []):
            p = (folder + "/" + name) if folder else "/" + name
            if p not in seen:
                seen.add(p)
                queue.append(p)
else:
    queue.append("")

while queue:
    folder = queue.pop(0)
    if folder in tree:
        continue
    d = common.listing(folder)
    if d is None:
        queue.append(folder)          # 放回队尾，下一轮再试
        time.sleep(3)
        continue

    node = {"folders": [], "files": []}
    for sub in d.get("folders", []):
        name = sub["foldername"]
        p = (folder + "/" + name) if folder else "/" + name
        node["folders"].append(name)
        if p in tree:
            continue
        if sub.get("ss_type"):
            # 搜索快捷键：内容靠一次搜索得到
            tree[p] = {"folders": [], "search": True,
                       "files": common.search(sub["ss_type"], sub["ss_query"])}
        elif sub.get("rf_path"):
            tree[p] = {"folders": [], "files": [],
                       "redirect": sub["rf_path"], "filescount": sub.get("filescount", 0)}
        else:
            if p not in seen:
                seen.add(p)
                queue.append(p)

    node["files"] = [f["filename"] for f in d.get("files", [])]
    tree[folder] = node

    if len(tree) % 20 == 0:
        common.dump_json(OUT, tree)
        print(f"nodes={len(tree)} queue={len(queue)} "
              f"files={sum(len(v.get('files', [])) for v in tree.values())}")
    time.sleep(0.15)

common.dump_json(OUT, tree)
print("DONE nodes", len(tree),
      "files", sum(len(v.get("files", [])) for v in tree.values()))
print("->", OUT)

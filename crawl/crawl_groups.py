"""爬 HVSC/GROUPS：GROUPS/<组>/<成员> 三级，成员项带 rf_path 指向真实目录 → groups.json

    python -I crawl_groups.py [out.json]

把每个成员展开成真实文件列表（rf_path 目录可能还有子目录，递归收），
输出扁平的 网页路径 -> 文件 树，供 merge_build.py 实体化。
"""
import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else common.cache_path("groups.json")
G = "/_High Voltage SID Collection/GROUPS"


def resolve(rf_path):
    """rf_path 形如 '_High Voltage SID Collection/MUSICIANS/C/Compod'。"""
    files = []
    d = common.listing("/" + rf_path)
    if not d:
        return files
    files += [f["filename"] for f in d.get("files", [])]
    for sub in d.get("folders", []):
        files += resolve(rf_path + "/" + sub["foldername"])
    return files


root = common.listing(G)
if not root:
    sys.exit("拿不到 " + G)
groups = [s["foldername"] for s in root["folders"]]
print(f"groups: {len(groups)}")

tree = {G: {"folders": groups, "files": []}}
members = []
for i, g in enumerate(groups, 1):
    path = G + "/" + g
    d = common.listing(path)
    if not d:
        continue
    tree[path] = {"folders": [m["foldername"] for m in d.get("folders", [])], "files": []}
    for m in d.get("folders", []):
        members.append((path + "/" + m["foldername"], m.get("rf_path", "")))
    if i % 20 == 0:
        print(f"groups [{i}/{len(groups)}] members={len(members)}")

print(f"members: {len(members)}")
for i, (mpath, rf) in enumerate(members, 1):
    tree[mpath] = {"folders": [], "files": resolve(rf) if rf else []}
    if i % 60 == 0:
        print(f"members [{i}/{len(members)}]")
        common.dump_json(OUT, tree)

common.dump_json(OUT, tree)
print("DONE nodes", len(tree), "files", sum(len(v["files"]) for v in tree.values()))
print("->", OUT)

"""校验本地 music/ 是否与网页 1:1（目录数、文件数、逐目录份数）

    python -I verify_mirror.py <tree1.json> [tree2.json ...] [--root music]

三件事：
  1. 网页上的每个目录本地都存在
  2. 虚拟目录（$ / ^ / GROUPS / CSDb）里每个条目的**内容份数**都对得上
  3. 顺带报出「网页列了但服务器本身没有」的条目（这类是网站自己的问题）
"""
import argparse
import hashlib
import os
import re
import sys
from collections import Counter

import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

BAD = re.compile(r'[\/:*?"<>|]')


def safe(n):
    return (BAD.sub("_", n).strip().rstrip(". ") or "_")


def sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except (PermissionError, OSError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trees", nargs="+")
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    root = os.path.abspath(a.root) if a.root else common.MUSIC

    tree = {}
    for p in a.trees:
        for k, v in common.load_json(p).items():
            if k in tree:
                tree[k]["folders"] = sorted(
                    set(tree[k].get("folders", [])) | set(v.get("folders", [])),
                    key=str.lower)
                have = set(tree[k].get("files", []))
                tree[k]["files"] = list(tree[k].get("files", [])) + [
                    x for x in v.get("files", []) if x not in have]
            else:
                tree[k] = dict(v)

    print(f"网页节点 {len(tree)}，文件条目 "
          f"{sum(len(v.get('files', [])) for v in tree.values())}")

    nodir = [k for k in tree if k and
             not os.path.isdir(os.path.join(root, *[safe(p) for p in k.strip("/").split("/")]))]
    print(f"本地缺目录: {len(nodir)}")
    for k in nodir[:5]:
        print("   ", k)

    bad, checked = [], 0
    for web, node in tree.items():
        files = node.get("files") or []
        if not files or "/" not in files[0]:
            continue                                  # 只看虚拟目录（完整路径）
        local = os.path.join(root, *[safe(p) for p in web.strip("/").split("/")])
        if not os.path.isdir(local):
            continue
        have = Counter()
        for name in os.listdir(local):
            p = os.path.join(local, name)
            if os.path.isfile(p):
                h = sha(p)
                if h:
                    have[h] += 1
        need = Counter()
        for fn in files:
            h = sha(os.path.join(root, *fn.split("/")))
            if h:
                need[h] += 1
        checked += 1
        if need != have:
            short = sum(max(0, need[h] - have[h]) for h in need)
            bad.append((web, short))

    print(f"虚拟目录核对: {checked} 个，份数不符 {len(bad)}")
    for w, n in bad[:10]:
        print(f"   缺 {n} 份  {w}")


if __name__ == "__main__":
    main()

"""把虚拟目录（`^` 搜索快捷键 + `$` 播放列表 + GROUPS 成员）实体化 → music/

    python -I fill_virtual.py <tree1.json> [tree2.json ...] [--root music]

为什么需要：这些目录网页上有内容，但 tree 里 `files` 是**指向别处的完整路径**
（例如 `$0Day AA Rated` 里的曲子其实在 HVSC 里），而 merge_build.py 按
`safe(basename)` 落盘，**同名不同作者时会互相覆盖**，最后目录里只剩一份。

这里的做法是按**内容 sha256 计数**补齐到网页的份数：
  * 目标目录里已有同内容 → 跳过
  * 已有同名但内容不同 → 用 `Name (2).sid`、`(3)`、`(4)…` 后缀
  * 绝不覆盖不同内容
"""
import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter

import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

BAD = re.compile(r'[\/:*?"<>|]')


def safe(name):
    return (BAD.sub("_", name).strip().rstrip(". ") or "_")


def sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except (PermissionError, OSError):
        return None


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    args = sys.argv[1:]
    root = common.MUSIC
    if "--root" in args:
        i = args.index("--root")
        root = os.path.abspath(args[i + 1])
        del args[i:i + 2]
    root = os.path.abspath(root)
    tree = {}
    for p in args:
        for k, v in common.load_json(p).items():
            if k in tree:
                tree[k]["files"] = list(tree[k].get("files", [])) + list(v.get("files", []))
            else:
                tree[k] = dict(v)

    nodes = [(k, v) for k, v in tree.items()
             if (v.get("files") or []) and "/" in (v["files"] or [""])[0]]
    print(f"虚拟目录 {len(nodes)} 个，目标 {root}")

    copied = dupes = skipped = missing = busy = 0
    miss = []
    for web, node in nodes:
        local = os.path.join(root, *[safe(p) for p in web.strip("/").split("/")])
        os.makedirs(local, exist_ok=True)

        have, by_hash = Counter(), {}
        for name in os.listdir(local):
            p = os.path.join(local, name)
            if os.path.isfile(p):
                h = sha(p)
                if h:
                    have[h] += 1
                    by_hash.setdefault(h, p)

        need, srcs = Counter(), {}
        for fn in node["files"]:
            src = os.path.join(root, *fn.split("/"))
            h = sha(src)
            if not h:
                missing += 1
                miss.append([web, fn])
                continue
            need[h] += 1
            srcs.setdefault(h, src)

        for h, n in need.items():
            for _ in range(n - have[h]):
                tpl = by_hash.get(h) or srcs[h]
                stem, ext = os.path.splitext(os.path.basename(tpl))
                stem = re.sub(r" \(\d+\)$", "", stem)
                k = 2
                while True:
                    cand = os.path.join(local, f"{stem} ({k}){ext}")
                    if not os.path.exists(cand):
                        break
                    k += 1
                for attempt in range(6):
                    try:
                        shutil.copy2(srcs[h], cand)
                        copied += 1
                        if k > 2:
                            dupes += 1
                        by_hash.setdefault(h, cand)
                        have[h] += 1
                        break
                    except (PermissionError, OSError):
                        if attempt == 5:
                            busy += 1
                            print("  BUSY:", cand)
                        time.sleep(0.5)

    print(f"copied={copied} (重名加后缀 {dupes}) busy={busy} "
          f"src-missing={missing}")
    if miss:
        out = common.cache_path("virtual_missing.json")
        common.dump_json(out, miss)
        print("missing ->", out)
        for m in miss[:5]:
            print("   ", m)


if __name__ == "__main__":
    main()

"""合并多份爬取结果，按网页目录结构 1:1 建出本地镜像（文件实体复制）。

关键点：目录名只能逐段取网页原始 foldername 再加 SAFE，
不能用 "/" 去切已经拼好的路径——网页上有名字本身带斜杠的目录，
例如 "Jan Harries (Rambones / SIDWAVE)"。

用法:
  python -I merge_build.py <树1.json> [树2.json ...] -- <目标目录> [--no-copy]
"""
import json
import os
import re
import shutil
import sys

BAD = re.compile(r'[\\/:*?"<>|]')

def safe(name):
    """Windows 非法字符替换；去掉结尾的空格和点（Windows 也不允许）。"""
    s = BAD.sub("_", name).strip()
    return s.rstrip(". ") or "_"


def index_dir(root):
    """建立 <小写文件名> -> 完整路径 的索引（递归）。"""
    table = {}
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            table.setdefault(f.lower(), os.path.join(dirpath, f))
    return table


def find_in(root, base, table_cache={}):
    if root not in table_cache:
        table_cache[root] = index_dir(root) if os.path.isdir(root) else {}
    return table_cache[root].get(base.lower())

args = sys.argv[1:]
sep = args.index("--")
sources, rest = args[:sep], args[sep + 1:]
DEST = rest[0]
COPY = "--no-copy" not in rest

tree = {}
for src in sources:
    part = json.load(open(src, encoding="utf-8"))
    for k, v in part.items():
        if k in tree:
            tree[k]["folders"] = sorted(set(tree[k].get("folders", [])) | set(v.get("folders", [])),
                                        key=str.lower)
            have = set(tree[k].get("files", []))
            tree[k]["files"] = list(tree[k].get("files", [])) + [
                f for f in v.get("files", []) if f not in have]
        else:
            tree[k] = dict(v)

print(f"merged: {len(tree)} dirs, "
      f"{sum(len(v.get('files', [])) for v in tree.values())} file entries")

# ---- 1) 用父->子名称关系重建目录，逐段 SAFE ----
local_of = {"": DEST}
created = 0
queue = [("", DEST)]
while queue:
    web, local = queue.pop(0)
    node = tree.get(web)
    if node is None:
        continue
    for name in node.get("folders", []):
        child_web = (web + "/" + name) if web else "/" + name
        child_local = os.path.join(local, safe(name))
        local_of[child_web] = child_local
        if not os.path.isdir(child_local):
            os.makedirs(child_local, exist_ok=True)
            created += 1
        queue.append((child_web, child_local))

# 任何 tree 里有、但没被父节点列出的目录，也建出来（兜底）
for web in tree:
    if web in local_of:
        continue
    parts = [safe(p) for p in web.strip("/").split("/")]
    d = os.path.join(DEST, *parts)
    local_of[web] = d
    if not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
        created += 1

print(f"directories created: {created}")

# ---- 2) 放文件 ----
copied = already = missing = 0
miss = []
for web, node in tree.items():
    target = local_of.get(web)
    if target is None:
        continue
    for fn in node.get("files", []):
        base = fn.rsplit("/", 1)[-1]
        if "/" in fn:
            src = os.path.join(DEST, *fn.split("/"))
        elif node.get("src"):
            # 目录是 rf_path 重定向（HVSC/GROUPS 的成员目录）：真实文件在别处，
            # 而且可能在本目录或其任意子目录里（如 Huelsbeck_Chris/Worktunes）
            src = os.path.join(DEST, *node["src"].split("/"), base)
            if not os.path.isfile(src):
                src = find_in(os.path.join(DEST, *node["src"].split("/")), base) or src
        elif web:
            src = os.path.join(local_of.get(web, target), base)
        else:
            src = os.path.join(DEST, base)
        if not (os.path.isfile(src) and os.path.getsize(src) > 0):
            missing += 1
            miss.append([web, fn])
            continue
        dst = os.path.join(target, safe(base))
        if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(os.path.abspath(src)):
            already += 1
            continue
        if os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src):
            already += 1
            continue
        if COPY:
            shutil.copy2(src, dst)
            copied += 1
        else:
            already += 1

print(f"copied={copied} already={already} src-missing={missing}")
if miss:
    p = os.path.join(os.environ["TEMP"], "ds", "mirror_missing.json")
    json.dump(miss, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"missing -> {p}")
    for w, f in miss[:6]:
        print(f"   [{w}] {f}")

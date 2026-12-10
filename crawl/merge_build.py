"""合并多份爬取结果，按网页目录结构 1:1 建出本地镜像（文件实体复制）→ music/

    python -I merge_build.py <树1.json> [树2.json ...] -- <目标目录> [--no-copy]

输入是 crawl_final.py / crawl_csdb.py / crawl_groups.py 的输出。
关键点：目录名逐段取网页原始 foldername 再加 safe()，**不能用 "/" 切已经
拼好的路径** —— 网页上有名字本身带斜杠的目录，例如
"Jan Harries (Rambones / SIDWAVE)"。

同名不同源（同一个 basename 指向两个不同 SID）会互相覆盖，这正是
fill_virtual.py 要补的缺口。
"""
import json
import os
import re
import shutil
import sys

BAD = re.compile(r'[\/:*?"<>|]')


def safe(name):
    """Windows 非法字符替换；去掉结尾的空格和点（Windows 也不允许）。"""
    s = BAD.sub("_", name).strip()
    return s.rstrip(". ") or "_"


def index_dir(root):
    """<小写文件名> -> 完整路径 的递归索引。"""
    table = {}
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            table.setdefault(f.lower(), os.path.join(dirpath, f))
    return table


def find_in(root, base, _cache={}):
    if root not in _cache:
        _cache[root] = index_dir(root) if os.path.isdir(root) else {}
    return _cache[root].get(base.lower())


def main():
    args = sys.argv[1:]
    if "--" not in args:
        sys.exit(__doc__)
    sep = args.index("--")
    sources, rest = args[:sep], args[sep + 1:]
    if not sources or not rest:
        sys.exit(__doc__)
    dest = rest[0]
    copy = "--no-copy" not in rest

    tree = {}
    for src in sources:
        part = json.load(open(src, encoding="utf-8"))
        for k, v in part.items():
            if k in tree:
                tree[k]["folders"] = sorted(
                    set(tree[k].get("folders", [])) | set(v.get("folders", [])),
                    key=str.lower)
                have = set(tree[k].get("files", []))
                tree[k]["files"] = list(tree[k].get("files", [])) + [
                    f for f in v.get("files", []) if f not in have]
            else:
                tree[k] = dict(v)

    print(f"merged: {len(tree)} dirs, "
          f"{sum(len(v.get('files', [])) for v in tree.values())} file entries")

    # ---- 1) 用父→子名称关系重建目录，逐段 safe ----
    local_of = {"": dest}
    created = 0
    queue = [("", dest)]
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
        d = os.path.join(dest, *[safe(p) for p in web.strip("/").split("/")])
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
                src = os.path.join(dest, *fn.split("/"))
            elif node.get("src"):
                # rf_path 重定向：真实文件在别处，可能在本目录或其任意子目录里
                # （如 Huelsbeck_Chris/Worktunes）
                src = os.path.join(dest, *node["src"].split("/"), base)
                if not os.path.isfile(src):
                    src = find_in(os.path.join(dest, *node["src"].split("/")), base) or src
            elif web:
                src = os.path.join(local_of.get(web, target), base)
            else:
                src = os.path.join(dest, base)
            if not (os.path.isfile(src) and os.path.getsize(src) > 0):
                missing += 1
                miss.append([web, fn])
                continue
            dst = os.path.join(target, safe(base))
            if os.path.normcase(os.path.abspath(dst)) == \
               os.path.normcase(os.path.abspath(src)):
                already += 1
                continue
            if os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src):
                already += 1
                continue
            if copy:
                shutil.copy2(src, dst)
                copied += 1
            else:
                already += 1

    print(f"copied={copied} already={already} src-missing={missing}")
    if miss:
        out = os.path.join(os.path.dirname(os.path.abspath(sources[0])),
                           "mirror_missing.json")
        json.dump(miss, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        print(f"missing -> {out}")
        for w, f in miss[:6]:
            print(f"   [{w}] {f}")


if __name__ == "__main__":
    main()

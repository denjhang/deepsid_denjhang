"""按 DeepSID 网页目录树 1:1 重建本地目录，文件用实体复制 → music/

    python -I build_mirror.py <tree.json> <目标目录> [-n]

tree.json 形如 {"<网页路径>": {"folders":[名称...], "files":[filename...]}}
files 里的 filename 有两种形态：
  目录浏览            -> 只有文件名（basename）
  搜索结果/播放列表   -> 服务器完整路径（"_High Voltage SID Collection/..."）

输出 <dest>/<网页路径>/<basename>，内容从 <dest>/<服务器路径> 复制过来。
`-n` 只建目录不复制。
"""
import json
import os
import re
import shutil
import sys

BAD = re.compile(r'[\/:*?"<>|]')


def safe(name):
    return BAD.sub("_", name)


def resolve(folder, filename):
    """返回 (服务器相对路径, 目标 basename)。"""
    if "/" in filename and (filename.startswith("_") or filename.startswith("$")):
        return filename, filename.rsplit("/", 1)[-1]
    base = filename.rsplit("/", 1)[-1]
    if folder:
        return folder.lstrip("/") + "/" + base, base
    return base, base


def main():
    tree = json.load(open(sys.argv[1], encoding="utf-8"))
    dest = sys.argv[2]
    copy = "-n" not in sys.argv

    created = copied = skipped = missing = 0
    miss = []

    # 1. 先建出网页上出现过的每一个目录
    for folder in tree:
        if not folder:
            continue
        target = os.path.join(dest, *[safe(p) for p in folder.strip("/").split("/")])
        if not os.path.isdir(target):
            os.makedirs(target, exist_ok=True)
            created += 1

    # 2. 再在每个目录里放文件
    for folder, node in tree.items():
        if not folder:
            continue
        target_dir = os.path.join(dest, *[safe(p) for p in folder.strip("/").split("/")])
        for fn in node["files"]:
            src_rel, base = resolve(folder, fn)
            src = os.path.join(dest, *src_rel.split("/"))
            if not (os.path.isfile(src) and os.path.getsize(src) > 0):
                missing += 1
                miss.append((folder, fn, src_rel))
                continue
            dst = os.path.join(target_dir, safe(base))
            if os.path.abspath(dst).lower() == os.path.abspath(src).lower():
                skipped += 1                   # 就是源文件本身（集合目录）
                continue
            if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src):
                skipped += 1
                continue
            if copy:
                shutil.copy2(src, dst)
                copied += 1
            else:
                skipped += 1

    print(f"dirs created: {created}")
    print(f"files copied: {copied}  already-present: {skipped}  src missing: {missing}")
    if miss:
        out = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])),
                           "mirror_missing.json")
        json.dump(miss, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        print(f"missing list -> {out}")
        for f, fn, sr in miss[:8]:
            print(f"   [{f}] {fn} -> {sr}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main()

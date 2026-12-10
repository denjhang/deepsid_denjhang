"""按 DeepSID 网页目录树 1:1 重建本地目录，文件用实体复制。

输入 tree.json: {"folder_path": {"folders":[名称...], "files":[filename...]}}
  - folder_path 是网页路径，根为 ""，子目录如 "/_SID Happens/2024"
  - files 里的 filename 两种形态：
      目录浏览 -> 只有文件名（basename）
      搜索结果/播放列表 -> 服务器完整路径（"_High Voltage SID Collection/..."）

输出：<dest>/<网页路径>/<basename>，内容从 <dest>/<服务器路径> 复制。
"""
import json
import os
import re
import shutil
import sys

TREE = sys.argv[1]
DEST = sys.argv[2]
COPY = "-n" not in sys.argv          # --no-copy 只建目录不复制

BAD = re.compile(r'[\\/:*?"<>|]')

def safe(name):
    """Windows 不允许的字符替换成下划线；其余原样保留。"""
    return BAD.sub("_", name)

def resolve(folder, filename):
    """返回 (服务器相对路径, 目标 basename)。"""
    if "/" in filename and (filename.startswith("_") or filename.startswith("$")):
        return filename, filename.rsplit("/", 1)[-1]
    base = filename.rsplit("/", 1)[-1]
    if folder:
        return folder.lstrip("/") + "/" + base, base
    return base, base

tree = json.load(open(TREE, encoding="utf-8"))
created = copied = skipped = missing = 0
miss = []

# 1. 先建出所有目录（网页上出现过的每一个）
for folder in tree:
    if not folder:
        continue
    target = os.path.join(DEST, *[safe(p) for p in folder.strip("/").split("/")])
    if not os.path.isdir(target):
        os.makedirs(target, exist_ok=True)
        created += 1

# 2. 再在每个目录里放文件
for folder, node in tree.items():
    if not folder:
        continue
    target_dir = os.path.join(DEST, *[safe(p) for p in folder.strip("/").split("/")])
    for fn in node["files"]:
        src_rel, base = resolve(folder, fn)
        src = os.path.join(DEST, *src_rel.split("/"))
        if not (os.path.isfile(src) and os.path.getsize(src) > 0):
            missing += 1
            miss.append((folder, fn, src_rel))
            continue
        dst = os.path.join(target_dir, safe(base))
        if os.path.abspath(dst).lower() == os.path.abspath(src).lower():
            skipped += 1                      # 就是源文件本身（集合目录）
            continue
        if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(src):
            skipped += 1
            continue
        if COPY:
            shutil.copy2(src, dst)
            copied += 1
        else:
            skipped += 1

print(f"dirs created: {created}")
print(f"files copied: {copied}  already-present: {skipped}  src missing: {missing}")
if miss:
    out = os.path.join(os.environ["TEMP"], "ds", "mirror_missing.json")
    json.dump(miss, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"missing list -> {out}")
    for f, fn, sr in miss[:8]:
        print(f"   [{f}] {fn} -> {sr}")

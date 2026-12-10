"""tree/manifest → aria2c 任务表，可选直接跑下载 → music/

    python -I dl.py <tree.json> [--root music] [--jobs out.txt] [--run]

三种用法：
  1) 只生成任务表（默认）：给 aria2c -i 用
  2) --run：生成后立刻调用 aria2c（走 common.ARIA / DEEPSID_PROXY）
  3) 已下载的文件按大小跳过，可重复跑

为什么用 aria2c：DeepSID 的 /music/ 单连接会被限流，多连接能把 60 KB/s
拉到 1~2 MB/s；大文件（3.6 MB wasm）走 curl 还会偶发 503 截断。
"""
import argparse
import os
import subprocess
import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402

BAD = "\\/:*?\"<>|"


def iter_files(tree):
    """tree 里每条文件条目 -> (服务器相对路径, 本地目标绝对路径)。"""
    for folder, node in tree.items():
        redirect = node.get("redirect")
        for fn in node.get("files", []):
            if "/" in fn:
                server_rel = fn                     # 搜索/播放列表给的是完整路径
                web_dir = fn.rsplit("/", 1)[0]
            else:
                web_dir = (folder.strip("/") + "/" + fn.rsplit("/", 1)[0]).rstrip("/")
                server_rel = (redirect + "/" + fn) if redirect else \
                             ((folder.strip("/") + "/" + fn) if folder else fn)
            yield server_rel, common.disk_path(server_rel)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tree")
    ap.add_argument("--root", default=None, help="下载根目录（默认 ./music）")
    ap.add_argument("--jobs", default=None, help="aria2c 任务表输出（默认 .cache/jobs.txt）")
    ap.add_argument("--run", action="store_true", help="生成后立刻跑 aria2c")
    ap.add_argument("--proxy", default=common.PROXY)
    a = ap.parse_args()

    global music_root
    music_root = os.path.abspath(a.root) if a.root else common.MUSIC
    jobs = a.jobs or common.cache_path("jobs.txt")

    tree = common.load_json(a.tree)
    lines, seen, skipped, dup = [], set(), 0, 0
    for server_rel, _ in iter_files(tree):
        dst = os.path.join(music_root, *[
            "".join("_" if c in BAD else c for c in seg).strip().rstrip(". ") or "_"
            for seg in server_rel.split("/")])
        if dst in seen:
            dup += 1
            continue
        seen.add(dst)
        if os.path.isfile(dst) and os.path.getsize(dst) > 100:
            skipped += 1
            continue
        lines.append(common.music_file_url(server_rel))
        lines.append("  dir=" + os.path.dirname(dst).replace("\\", "/"))
        lines.append("  out=" + os.path.basename(dst))

    os.makedirs(os.path.dirname(jobs) or ".", exist_ok=True)
    with open(jobs, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"jobs={len(seen)-skipped-dup} already={skipped} dup={dup} -> {jobs}")
    print(f"dest root = {music_root}")

    if a.run:
        cmd = [common.ARIA, "-i", jobs,
               "-x", "8", "-s", "8", "-j", "16", "-k", "1M",
               "--max-tries=8", "--retry-wait=3", "--connect-timeout=30",
               "--timeout=120", "--auto-file-renaming=false",
               "--allow-overwrite=false", "--file-allocation=none",
               "--check-integrity=false",
               "--user-agent=" + common.UA,
               "--referer=https://deepsid.chordian.net/",
               "--console-log-level=warn", "--summary-interval=15"]
        if a.proxy:
            cmd.append("--all-proxy=" + a.proxy)
        print(" ".join(cmd))
        return subprocess.call(cmd)
    return 0


music_root = common.MUSIC

if __name__ == "__main__":
    sys.exit(main())

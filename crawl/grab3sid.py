"""按搜索关键词抓一整套 SID 到扁平目录 → <outdir>/ 和 <outdir>/_index.json

    python -I grab3sid.py "#all#" "3sid" <outdir>

Windows 文件名大小写不敏感，同名不同源时用 `<集合>__原名` 前缀区分，
绝不互相覆盖。文件名/作者/时长等元数据写进 _index.json。
"""
import json
import os
import os
import sys

# python -I 不把脚本目录放进 sys.path，这里自己加，才能 import common
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common  # noqa: E402


def run(kind, query, outdir):
    os.makedirs(outdir, exist_ok=True)
    paths = common.search(kind, query)
    print(f"{query}: {len(paths)} 首")

    used, meta, new = {}, [], 0
    for i, server_rel in enumerate(paths, 1):
        base = server_rel.rsplit("/", 1)[-1]
        key = base.lower()                     # Windows 文件系统大小写不敏感
        if key in used and used[key] != server_rel:
            coll = server_rel.split("/")[0].strip("_$").replace(" ", "")
            base = coll + "__" + base
            key = base.lower()
        used[key] = server_rel

        dst = os.path.join(outdir, base)
        if not (os.path.isfile(dst) and os.path.getsize(dst) > 100):
            req = urllib_request(common.music_file_url(server_rel))
            blob = common.opener().open(req, timeout=60).read()
            if blob[:4] not in (b"PSID", b"RSID"):
                print(f"  ! 不是 PSID/RSID，跳过 {server_rel}")
                continue
            open(dst, "wb").write(blob)
            new += 1
        meta.append({"filename": server_rel, "saved_as": base})
        if i % 10 == 0:
            print(f"  [{i}/{len(paths)}] new={new}")

    with open(os.path.join(outdir, "_index.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"  {len(meta)} 条，新下载 {new} -> {outdir}")


def urllib_request(url):
    import urllib.request
    return urllib.request.Request(url, headers={
        "User-Agent": common.UA, "Referer": common.BASE})


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    run(sys.argv[1], sys.argv[2], sys.argv[3])

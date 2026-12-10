"""manifest.json -> aria2c input file (absolute out paths, per-file dirs)."""
import json, os, sys

manifest, dest_root, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
entries = []
for mf in manifest.split(","):
    entries += json.load(open(mf, encoding="utf-8"))

lines, n = [], 0
for e in entries:
    path = e["path"].lstrip("/")
    # strip the leading collection segment so files land in <dest>/<coll>/<rest>
    parts = path.split("/")
    coll, rel = parts[0], "/".join(parts[1:]) if len(parts) > 1 else parts[0]
    slug = {"_Compute's Gazette SID Collection": "computes_gazette",
            "_SID Happens": "sid_happens",
            "_Exotic SID Tunes Collection": "exotic"}.get(coll, coll.strip("_$ ").lower())
    dst = os.path.join(dest_root, slug, rel).replace("\\", "/")
    if os.path.exists(dst) and os.path.getsize(dst) > 40:
        continue
    lines.append(e["url"])
    lines.append("  dir=" + os.path.dirname(dst))
    lines.append("  out=" + os.path.basename(dst))
    n += 1

open(out_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(f"jobs={n} -> {out_path}")

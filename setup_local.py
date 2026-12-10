"""本地跑 DeepSID 的完整流程（一条命令到底）。

    python -I setup_local.py            # 首次：转换数据库 + 抓播放列表/竞赛/播放器名
    python -I setup_local.py --serve    # 之后：只起服务

产出的文件都落在 ./data/：
    deepsid.db         官方 DeepSID_Database.zip 转成的 SQLite（作者发布，含 81,707 条元数据）
    symlists.json      151 个 $ 播放列表的真实内容（官方 DB 里是空的）
    csdb_compos.json   889 个竞赛目录的条目顺序（DB 里没存顺序）
    cgsc_players.json  16,615 个 .mus 的播放器名（靠同目录有没有 .str 判定）
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB_ZIP = os.path.join(DATA, "DeepSID_Database.zip")
DB = os.path.join(DATA, "deepsid.db")


def run(args, **kw):
    print("$", " ".join(args))
    subprocess.run([sys.executable, "-I"] + args, check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true", help="只起本地服务")
    ap.add_argument("--port", type=int, default=8769)
    ap.add_argument("--proxy", default="", help="抓线上数据时走的代理，例如 http://127.0.0.1:7890")
    ap.add_argument("--refresh", action="store_true", help="强制重新抓线上数据")
    a = ap.parse_args()

    if a.serve:
        os.execv(sys.executable, [sys.executable, "-I",
                                  os.path.join(HERE, "localserve.py"),
                                  "--port", str(a.port)])
        return

    os.makedirs(DATA, exist_ok=True)

    if not os.path.isfile(DB_ZIP):
        sys.exit(f"缺少 {DB_ZIP}\n从 https://chordian.net/files/deepsid/DeepSID_Database.zip 下载后放进来")
    if not os.path.isfile(DB) or a.refresh:
        run([os.path.join(HERE, "sql2sqlite.py"), DB_ZIP, DB])

    proxy = ["--proxy", a.proxy] if a.proxy else []
    for script, out in (("fetch_symlists.py", "symlists.json"),
                        ("fetch_csdb_compos.py", "csdb_compos.json"),
                        ("fetch_cgsc_players.py", "cgsc_players.json")):
        path = os.path.join(DATA, out)
        if a.refresh and os.path.isfile(path):
            os.remove(path)
        if not os.path.isfile(path):
            run([os.path.join(HERE, script), "--db", DB] + proxy)

    print("\n全部就绪，启动服务…")
    os.execv(sys.executable, [sys.executable, "-I",
                              os.path.join(HERE, "localserve.py"),
                              "--port", str(a.port)])


if __name__ == "__main__":
    main()

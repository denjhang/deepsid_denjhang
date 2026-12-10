"""爬虫/下载脚本共用的小工具：接口调用、路径约定、代理。

所有脚本都能用环境变量覆盖默认值，便于换机器：
    DEEPSID_MUSIC   曲库目录（默认 ../music）
    DEEPSID_CACHE   中间产物目录（tree.json / manifest / aria2c 任务表，默认 ./.cache）
    DEEPSID_PROXY   下载时走的代理，例如 http://127.0.0.1:7890
    DEEPSID_ARIA    aria2c 路径（默认 D:/msys64/mingw64/bin/aria2c.exe）
"""
import json
import os
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                      # 仓库根

BASE = "https://deepsid.chordian.net/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
HEADERS = {"User-Agent": UA, "X-Requested-With": "XMLHttpRequest", "Referer": BASE}

MUSIC = os.path.abspath(os.environ.get("DEEPSID_MUSIC") or os.path.join(ROOT, "music"))
CACHE = os.path.abspath(os.environ.get("DEEPSID_CACHE") or os.path.join(HERE, ".cache"))
PROXY = os.environ.get("DEEPSID_PROXY", "")
ARIA = os.environ.get("DEEPSID_ARIA", "D:/msys64/mingw64/bin/aria2c.exe")


def cache_path(name):
    os.makedirs(CACHE, exist_ok=True)
    return os.path.join(CACHE, name)


def dump_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)          # 断点续爬时别写坏正在读的文件


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def opener():
    if not PROXY:
        return urllib.request.build_opener()
    h = urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
    return urllib.request.build_opener(h)


def api(params, tries=10, timeout=120):
    """调 php/music.php。params 是 dict，原样 urlencode。

    两个必须的细节：X-Requested-With 少了会直接返回
    'Direct access not permitted.'；folder 必须带前导 /。
    """
    q = urllib.parse.urlencode(params)
    op = opener()
    last = None
    for a in range(tries):
        try:
            req = urllib.request.Request(BASE + "php/music.php?" + q, headers=HEADERS)
            return json.loads(op.open(req, timeout=timeout).read())
        except Exception as e:                       # 500/连接重置都要退避重试
            last = e
            time.sleep(min(2 * (a + 1), 20))
    print("FAIL", params.get("folder") or params.get("searchQuery"), last)
    return None


def listing(folder, page=1):
    return api({"folder": folder, "searchType": "#all#", "searchQuery": "",
                "searchHere": 0, "page": page})


def search(kind, query, folder=""):
    """把某个搜索的全部结果（跨页）拼起来，返回 filename 列表。"""
    files, page = [], 1
    while True:
        d = api({"folder": folder, "searchType": kind, "searchQuery": query,
                 "searchHere": 0, "page": page})
        if not d:
            return files
        files += [f["filename"] for f in d.get("files", [])]
        pages = d.get("pages") or 1
        if page >= pages:
            return files
        page += 1
        time.sleep(0.2)


def music_file_url(server_rel_path):
    return BASE + "music/" + urllib.parse.quote(server_rel_path)


def disk_path(web_rel_path):
    """网页路径 → 本地 music/ 下的路径（Windows 非法字符换成下划线）。"""
    bad = '\\/:*?"<>|'
    segs = []
    for seg in web_rel_path.strip("/").split("/"):
        s = "".join("_" if c in bad else c for c in seg).strip().rstrip(". ")
        segs.append(s or "_")
    return os.path.join(MUSIC, *segs) if segs else MUSIC


def web_name(disk_name):
    return disk_name

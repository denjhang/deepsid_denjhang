"""本地运行 DeepSID：静态前端 + 官方数据库（SQLite） + 本地 .sid 文件树。

不再用"瞎猜的桩"：接口逻辑按上游 `php/music.php` / `php/info.php` 复刻，
元数据来自作者官方发布的 `DeepSID_Database.zip`（已用 sql2sqlite.py 转成 SQLite）。

用法:
    python -I localserve.py [--root web] [--music music] [--db data/deepsid.db] [--port 8769]

覆盖的接口
----------
* php/music.php          目录浏览 / 搜索 / $ 播放列表 / CSDb 竞赛 / ^ 搜索快捷键
* php/info.php           单曲头部信息（数据库）
* php/player_list.php    播放器/编辑器列表（HTML）
* php/symlist_folders.php 公共 $ 播放列表清单
* php/file_exists.php    文件存在性
* php/tags_get.php       单曲标签
* 其它 php/*             空 JSON，避免前端抛异常
* /music/<path>          真实 .sid / .mus 文件

复刻的上游细节（都是有意的，别"优化"掉）
------------------------------------------
* 目录列表来自**文件系统**，元数据来自 **folders / files 表**；
* `folder` 参数带前导 `/`，数据库里不带；
* CGSC（.mus）在搜索里永远排在后面，且分页要跨过它；
* CSV/`^` 搜索快捷键有 ss_type/ss_query，前端据此点开就走搜索；
* CSDb 竞赛文件夹的内容来自 competitions_cache，带名次；
* 响应必须是 text/html（前端用 $.parseJSON）。
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
WEB = os.path.join(HERE, "web")
MUSIC = None
DB = None            # sqlite3.Connection
SYMLISTS = {}        # data/symlists.json：官方 DB 没有播放列表，只能从线上抓
CGSC_PLAYERS = {}    # data/cgsc_players.json：.mus 的播放器名（看同目录有无 .str）
CSDB_COMPOS = {}     # data/csdb_compos.json：竞赛目录的条目顺序（DB 里没存）

HVSC_VERSION = "85"
CGSC_VERSION = "148"
PAGE_SIZE = 400
CGSC_PREFIX = "_Compute's Gazette SID Collection"

# 上游 music.php 里 scandir 的黑名单（HVSC/CGSC 的非音乐目录和磁盘镜像）
SKIP_ENTRIES = {
    ".", "..", "DOCUMENTS", "UPDATE", "update",
    "10_Years_HVSC.d71", "10_Years_HVSC.d81", "10_Years_HVSC.dfi",
    "10_Years_HVSC_1.d64", "10_Years_HVSC_2.d64", "20_Years_HVSC.d64",
    "HVSC_Intro_41.d64", "HVSC_Intro_42.d64", "HVSC_Intro_43.d64",
    "HVSC_Intro_44.d64", "readme.1st", "sid.bat", "sidinfo.csv", "sidinfo.exe",
    "00_Commodore64", "00_Documents", "00_SIDfests", "00_SidNews", "00_Utils",
}
MUSIC_EXT = (".sid", ".mus")


# --------------------------------------------------------------------------
# 网页目录名 ⇄ Windows 磁盘目录名
# --------------------------------------------------------------------------
# 上游的目录名里有 `:` `.` `$` 等字符，Windows 不能直接用：
# `:` → `_`，结尾的 `.`/空格被去掉。数据库里存的是**网页原名**，
# 磁盘上是**改过的名字**，两边必须能对上，否则列表重复、点进去 404。
_BAD = re.compile(r'[\\/:*?"<>|]')


def safe_name(name):
    return (_BAD.sub("_", name).strip().rstrip(". ") or "_")


_DISK_CACHE = {}


def disk_dir_of(rel):
    """网页相对目录 → 磁盘上的真实目录路径；找不到就按原样拼一个。"""
    if not rel:
        return MUSIC
    full = os.path.join(MUSIC, *rel.split("/"))
    if os.path.isdir(full):
        return full
    parent_rel, _, last = rel.rpartition("/")
    parent = disk_dir_of(parent_rel) if parent_rel else MUSIC
    want = safe_name(last).lower()
    if os.path.isdir(parent):
        for d in os.listdir(parent):
            if safe_name(d).lower() == want and os.path.isdir(os.path.join(parent, d)):
                return os.path.join(parent, d)
    return full


def disk_path_of(rel):
    """网页相对路径 → 磁盘上的真实文件/目录路径。"""
    full = os.path.join(MUSIC, *rel.split("/")) if rel else MUSIC
    if os.path.exists(full):
        return full
    parent_rel, _, last = rel.rpartition("/")
    parent = disk_dir_of(parent_rel) if parent_rel else MUSIC
    want = safe_name(last).lower()
    if os.path.isdir(parent):
        for d in os.listdir(parent):
            if safe_name(d).lower() == want:
                return os.path.join(parent, d)
    return full


def web_names_under(web_parent):
    """父目录下的 {磁盘名小写安全形式: 网页原名}，用于把磁盘名还原成网页名。"""
    key = web_parent
    if key in _DISK_CACHE:
        return _DISK_CACHE[key]
    prefix = (web_parent + "/") if web_parent else ""
    rows = db_rows("SELECT collection_path FROM folders WHERE collection_path LIKE ?",
                   (prefix + "%",))
    m = {}
    for r in rows:
        p = r["collection_path"]
        if not p.startswith(prefix) or "/" in p[len(prefix):]:
            continue
        leaf = p[len(prefix):]
        m[safe_name(leaf).lower()] = leaf
    _DISK_CACHE[key] = m
    return m


# --------------------------------------------------------------------------
# 数据库小工具
# --------------------------------------------------------------------------
def db_rows(sql, args=()):
    cur = DB.execute(sql, args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur]


def db_one(sql, args=()):
    r = db_rows(sql, args)
    return r[0] if r else None


def pretty_player(raw):
    """上游：players_pretty 映射，并把 "/" 后面的部分包进 <div class="by">。"""
    if not raw:
        return raw
    row = db_one("SELECT pretty_name FROM players_pretty WHERE raw_name=? LIMIT 1", (raw,))
    name = (row or {}).get("pretty_name") or raw
    m = re.match(r"^(.*?)/(.+)$", name, re.S)
    if m:
        name = f'{m.group(1)}<div class="by">{m.group(2)}</div>'
    return name


def tags_of(file_id):
    """上游 getTagsAndTypes()：类型优先级 + 类型内特殊排序，最后统一小写类型。
    tagidstart/tagidend 取**排序后第一个 end_id>0 的标签**的 tags_id/end_id。"""
    rows = db_rows(
        "SELECT i.id, i.name, i.type, l.tags_id, l.end_id FROM tags_lookup l "
        "JOIN tags_info i ON l.tags_id = i.id WHERE l.files_id = ?", (file_id,))
    if not rows:
        return [], [], [], 0, 0

    order = {"EVENT": 1, "DEVELOPER": 2, "PRODUCTION": 3, "ORIGIN": 4,
             "SUBORIGIN": 5, "MIXORIGIN": 6, "DIGI": 7, "SUBDIGI": 8}

    def event_rank(nm):
        if nm in ("Compo", "<-"):
            return 1
        if nm in ("Winner", "Solitary") or nm.startswith("#"):
            return 2
        if nm == "->":
            return 4
        return 0

    def dev_rank(nm):
        if nm in ("GameBase64", "Game", "Game Prev", "GTW"):
            return 0
        if nm == "SEUCK":
            return 1
        return 2

    def key(r):
        t = (r["type"] or "").upper()
        rank = order.get(t, 999)
        extra = 0
        if t == "EVENT":
            extra = event_rank(r["name"])
        elif t == "PRODUCTION":
            extra = -1 if r["name"] == "Music" else (0 if r["name"] == "Collection" else 1)
        elif t == "DEVELOPER":
            extra = dev_rank(r["name"])
        return (rank, extra, r["name"].lower())

    rows.sort(key=key)

    names, types, ids = [], [], []
    start = end = 0
    for r in rows:
        raw = (r["type"] or "").strip().upper()
        t = raw.lower() if raw in ("EVENT", "DEVELOPER", "PRODUCTION", "ORIGIN",
                                   "SUBORIGIN", "MIXORIGIN", "DIGI", "SUBDIGI") else "other"
        names.append(r["name"])
        types.append(t)
        ids.append(r["id"])
        if (r["end_id"] or 0) > 0 and start == 0 and end == 0:
            start, end = r["tags_id"], r["end_id"]
    return names, types, ids, start, end


def pretty_stil(stil):
    """上游对 STIL 的固定清洗顺序。"""
    if not stil:
        return ""
    s = stil.replace("<br />", " ")
    s = s.replace("<?>", '<small class="u1">?</small>?<small class="u2">?</small>')
    for key in ("ARTIST", "AUTHOR", "COMMENT", "NAME", "TITLE"):
        s = s.replace(key + ":", f'<br /><b>{key}:</b>')
    s = re.sub(r"\(#(\d+)\)", r'<hr /><div class="subtune">\1</div>', s)
    s = re.sub(r"(/DEMOS[^\s]+\.sid|/GAMES[^\s]+\.sid|/MUSICIANS[^\s]+\.sid)",
               r'<a class="redirect" href="#">\1</a>', s)
    return s


# --------------------------------------------------------------------------
# 文件夹元数据
# --------------------------------------------------------------------------
def folder_meta(collection_path):
    """folders 表一行 + composers 的 focus + 缩略图是否存在。"""
    row = db_one("SELECT * FROM folders WHERE collection_path=? LIMIT 1", (collection_path,))
    focus1 = focus2 = "N/A"
    if re.search(r"(?:^|/)MUSICIANS/[^/]+/[^/]+(?:/|$)", collection_path, re.I):
        c = db_one("SELECT focus1, focus2 FROM composers WHERE collection_path=? LIMIT 1",
                   (collection_path,))
        focus1 = c["focus1"] if c else ""
        focus2 = c["focus2"] if c else ""

    thumb = collection_path.replace("_High Voltage SID Collection/", "")
    thumb = thumb.replace("_Compute's Gazette SID Collection/", "cgsc_")
    thumb = thumb.lower().replace("/", "_").replace(" ", "_")
    has_photo = os.path.isfile(os.path.join(WEB, "images", "composers", thumb + ".jpg"))

    if not row:
        return {"foldertype": "FOLDERS", "filescount": 0, "incompatible": "",
                "hasphoto": has_photo, "focus1": focus1, "focus2": focus2,
                "flags": 0, "hvsc": 0}
    return {"foldertype": row["type"] or "FOLDERS",
            "filescount": row["files"] or 0,
            "incompatible": row["incompatible"] or "",
            "hasphoto": has_photo, "focus1": focus1, "focus2": focus2,
            "flags": row["flags"] or 0, "hvsc": row["new"] or 0}


def compo_info(collection_path):
    name = collection_path.split("CSDb Music Competitions/")[-1].strip("/")
    row = db_one("SELECT prefix,year,country,type,event_id FROM competitions "
                 "WHERE competition=? LIMIT 1", (name,))
    if not row:
        return None
    return {"prefix": row["prefix"] or "", "year": row["year"] or 0,
            "country": row["country"] or "", "type": row["type"] or "",
            "event_id": row["event_id"] or 0}


def make_folder_entry(foldername, collection_path, *, compo=False,
                      ss_type="", ss_query="", rf_path=""):
    meta = folder_meta(collection_path)
    ftype = "COMPO" if compo else meta["foldertype"]
    ci = compo_info(collection_path) if compo else None
    return {
        "foldername": foldername,
        "foldertype": ftype,
        "filescount": meta["filescount"],
        "incompatible": meta["incompatible"],
        "hasphoto": meta["hasphoto"],
        "focus1": meta["focus1"], "focus2": meta["focus2"],
        "rating": 0, "flags": meta["flags"], "hvsc": meta["hvsc"],
        "prefix": (ci or {}).get("prefix", ""),
        "compo_year": (ci or {}).get("year", 0),
        "compo_country": (ci or {}).get("country", ""),
        "compo_type": (ci or {}).get("type", ""),
        "compo_id": (ci or {}).get("event_id", 0),
        "ss_type": ss_type, "ss_query": ss_query, "rf_path": rf_path,
    }


# --------------------------------------------------------------------------
# 文件元数据 → 前端行
# --------------------------------------------------------------------------
UNIT_SEP = ' " " '


def sid_legacy_hash(path):
    """上游 functions.sid_header.php 的 sidHeaderLegacyHash()：
    payload + init/play/subtunes + 每子曲一字节速度 [+ 0x02]，再 md5。
    数据库里的 files.hash 就是这个值，所以播放列表里换了名字的副本
    能靠它找回玩家名/时长/STIL。"""
    import hashlib
    import struct
    try:
        b = open(path, "rb").read()
    except OSError:
        return ""
    if len(b) < 0x7C or b[:4] not in (b"PSID", b"RSID"):
        return ""
    ver = int.from_bytes(b[4:6], "big")
    off = int.from_bytes(b[6:8], "big")
    load = int.from_bytes(b[8:10], "big")
    init = int.from_bytes(b[10:12], "big")
    play = int.from_bytes(b[12:14], "big")
    songs = int.from_bytes(b[14:16], "big") or 1
    speed = int.from_bytes(b[16:20], "big")
    flags = int.from_bytes(b[0x76:0x78], "big") if ver >= 2 else 0
    payload = b[off:]
    if load == 0:
        payload = payload[2:]
    payload += struct.pack("<HHH", init, play, songs)
    for i in range(songs):
        bit = min(i, 31)
        payload += bytes([60 if (b[:4] == b"RSID" or (speed >> bit) & 1) else 0])
    if ((flags >> 2) & 3) == 2:
        payload += b"\x02"
    return hashlib.md5(payload).hexdigest()


def file_entry(collection_path, filename=None, *, subst="", factoid=(0, 0),
               player_hint=None, compo_place=None, sym_subtune=None):
    """上游语义：
    * 物理目录 → filename 只有文件名；
    * 搜索 / $ 播放列表 / CSDb 竞赛 → filename 是完整路径；
    * 播放列表改名、竞赛名次都放在 substname（前端只拿它显示）。"""
    row = db_one("SELECT * FROM files WHERE collection_path=? LIMIT 1", (collection_path,))
    is_cgsc = collection_path.startswith(CGSC_PREFIX + "/")
    fname = filename or collection_path.rsplit("/", 1)[-1]

    if not row:
        # 数据库按路径没收录（播放列表里的重命名副本、或本地多出来的副本）：
        # 先按 SIDInfo 指纹找同内容的正本，实在没有才退回读文件头。
        h = sid_legacy_hash(disk_path_of(collection_path))
        if h:
            row = db_one("SELECT * FROM files WHERE hash=? LIMIT 1", (h,))
    if not row:
        # 连指纹都对不上（本地多出来的副本、或服务器上已删的曲子）：
        # 用文件系统兜底，至少能列出来并播放。
        info = read_sid_header(disk_path_of(collection_path))
        row = {
            "id": 0, "collection_path": collection_path,
            "player": (player_hint or ""), "lengths": "3:00",
            "type": info["magic"] if info else "PSID",
            "version": info["version"] if info else "2.0",
            "player_type": "Normal built-in", "player_compat": "C64 compatible",
            "clock_speed": info["clockspeed"] if info else "PAL 50Hz",
            "sid_model": info["sidmodel"] if info else "MOS6581",
            "data_offset": 0, "data_size": info["datasize"] if info else 0,
            "load_addr": info["loadaddr"] if info else 0,
            "init_addr": info["initaddr"] if info else 0,
            "play_addr": info["playaddr"] if info else 0,
            "subtunes": info["subtunes"] if info else 1,
            "start_subtune": info["startsubtune"] if info else 1,
            "name": info["name"] if info else "", "author": info["author"] if info else "",
            "released": info["released"] if info else "", "hash": "", "stil": "",
            "new": 0, "csdb_type": "", "csdb_id": 0,
        }

    raw_player = row["player"] or ""
    # 上游：解包过的 JCH NewPlayer（靠 load_addr==3840 判断，两个例外除外）
    if ("jch_newplayer" in raw_player.lower() and str(row.get("load_addr")) == "3840"
            and "Altitude.sid" not in fname and "Quadtron.sid" not in fname):
        raw_player += " (unpacked)"
    if not raw_player and fname.lower().endswith(".mus"):
        # 上游：CGSC 的 .mus 没有 player 字段，同目录有同名 .str 就是立体声。
        # .str 网页上不显示、镜像里也没下载，所以优先用线上抓好的结果。
        # 注意：只有**物理目录**里的 .mus 才按 .str 判立体声。搜索/播放列表/
        # 竞赛目录里上游拿 $file（完整路径）去比 $files（同路径），永远不命中
        # ⇒ 一律 SidPlayer。实测线上 /$0Day AA Rated 里 4 个 .mus 全是 SidPlayer。
        bare = "/" not in fname
        raw_player = ((CGSC_PLAYERS.get(collection_path) if bare else None)
                      or ("Stereo_SidPlayer" if bare and os.path.isfile(
                          os.path.join(os.path.dirname(disk_path_of(collection_path)),
                                       fname[:-4] + ".str")) else "SidPlayer"))
    elif not raw_player:
        raw_player = "an unidentified player"

    lengths = row["lengths"] or ("5:00" if is_cgsc else "")
    subtunes = row["subtunes"] or 1
    start_subtune = row["start_subtune"] or 1
    if sym_subtune:
        start_subtune = sym_subtune

    fact = ["", ""]
    fval = ["", ""]
    fkind = {"top": factoid[0], "bottom": factoid[1]}
    for i, kind in enumerate((factoid[0], factoid[1])):
        if kind == 2:                       # 播放时长（子曲默认为 start_subtune）
            if not is_cgsc and lengths:
                subs = lengths.split(" ")
                idx = 0 if start_subtune < 1 else min(start_subtune - 1, len(subs) - 1)
                fact[i] = subs[idx]
                fval[i] = song_length_ms(fact[i])
        elif kind == 3:                     # 类型 + 版本
            fact[i] = f'{row["type"]} {row["version"]}'
            if fact[i] == "PSID 2.0":
                fact[i] = f"<div>{fact[i]}</div>"
        elif kind == 4:                     # 兼容性
            fact[i] = "BASIC" if row["player_compat"] == "C64 BASIC" else ""
        elif kind == 5:                     # 时钟
            fact[i] = "<div>PAL</div>" if row["clock_speed"] == "PAL 50Hz" else (
                "NTSC" if row["clock_speed"] == "NTSC 60Hz" else "")
        elif kind == 6:                     # SID 型号
            fact[i] = "<div>6581</div>" if row["sid_model"] == "MOS6581" else (
                "8580" if row["sid_model"] == "MOS8580" else "")
        elif kind == 7:                     # 字节数
            if not is_cgsc:
                fval[i] = (row["data_size"] or 0) - 3
                fact[i] = f'{fval[i]} bytes'
        elif kind == 8:                     # 起止地址
            if row["data_size"] and row["load_addr"]:
                lo = row["load_addr"]
                hi = lo + row["data_size"] - 3
                fact[i] = f"${lo:04X}-${hi:04X}"
        elif kind == 9:                     # HVSC / CGSC 版本
            if int(row["new"] or 0):
                nv = str(row["new"])
                fact[i] = (f"CGSC v{nv[0]}.{nv[1:]}" if is_cgsc else f"HVSC #{nv}")
        elif kind == 11:                    # CSDb 条目数
            if row["csdb_type"] == "sid" and row["csdb_id"]:
                cr = db_one("SELECT entries FROM csdb WHERE sid_id=? LIMIT 1", (row["csdb_id"],))
                if cr:
                    fval[i] = cr["entries"]
                    fact[i] = f"CSDb:<span>{cr['entries']}</span>"
                    if not cr["entries"]:
                        fact[i] = f"<div>{fact[i]}</div>"
        elif kind == 12:                    # 主发行
            lr = db_one("SELECT i.site, i.name, i.type, i.site_id FROM labels_lookup l "
                        "JOIN labels_info i ON l.labels_id = i.id WHERE l.files_id=? LIMIT 1",
                        (row["id"],))
            if lr:
                fact[i] = lr["name"] or ""

    sid_model = row["sid_model"] or ""
    if sid_model != "MOS8580":
        sid_model = "MOS6581"

    tnames, ttypes, tids, tstart, tend = tags_of(row["id"]) if row["id"] else ([], [], [], 0, 0)

    if compo_place:
        # 上游：str_pad($number, 4, "0", STR_PAD_LEFT) + 去掉首个下划线的路径
        subst = compo_place.rjust(4, "0") + collection_path[1:]

    return {
        "id": row["id"] or 0,
        "filename": collection_path if not fname else fname,
        "substname": subst,
        "playerraw": raw_player,
        "player": pretty_player(raw_player),
        "tags": tnames, "tagtypes": ttypes, "tagids": tids,
        "tagidstart": tstart, "tagidend": tend,
        "lengths": lengths,
        "type": row["type"] or "", "version": row["version"] or "",
        "clockspeed": row["clock_speed"] or "",
        "sidmodel": sid_model,
        "datasize": row["data_size"] or 0,
        "loadaddr": row["load_addr"] or 0,
        "initaddr": row["init_addr"] or 0,
        "playaddr": row["play_addr"] or 0,
        "subtunes": subtunes, "startsubtune": start_subtune,
        "author": row["author"] or "", "released": row["released"] or "",
        "stil": pretty_stil(row["stil"]),
        "rating": 0, "hvsc": row["new"] or 0, "symid": 0,
        "videos": db_one("SELECT COUNT(1) c FROM youtube WHERE file_id=?", (row["id"],))["c"]
        if row["id"] else 0,
        "factoidtop": fact[0], "factoidbottom": fact[1],
        "fvaluetop": fval[0], "fvaluebottom": fval[1],
        "labelsite": None, "labelname": None,
        "labeltype": None, "labelsiteid": None,
        "profile": "", "uploaded": "",
    }


def song_length_ms(text):
    """'3:47' 或 '3:47.16' → 毫秒（上游 songLengthToMilliseconds）。"""
    m = re.match(r"^(\d+):(\d+)(?:\.(\d+))?$", (text or "").strip())
    if not m:
        return 0
    ms = (int(m.group(1)) * 60 + int(m.group(2))) * 1000
    if m.group(3):
        ms += int(m.group(3).ljust(2, "0")[:2]) * 10
    return ms


# --------------------------------------------------------------------------
# PSID/RSID 头（数据库没收录时的兜底）
# --------------------------------------------------------------------------
def read_sid_header(path):
    try:
        with open(path, "rb") as fh:
            h = fh.read(0x7C)
        if len(h) < 0x76 or h[:4] not in (b"PSID", b"RSID"):
            return None
        ver = int.from_bytes(h[4:6], "big")
        load = int.from_bytes(h[8:10], "big")
        init = int.from_bytes(h[10:12], "big")
        play = int.from_bytes(h[12:14], "big")
        songs = int.from_bytes(h[14:16], "big")
        start = int.from_bytes(h[16:18], "big")
        flags = int.from_bytes(h[0x76:0x78], "big") if ver >= 2 else 0

        def dec(b):
            for enc in ("utf-8", "latin-1"):
                try:
                    return b.decode(enc)
                except Exception:
                    pass
            return b.decode("latin-1", "replace")

        return {
            "magic": h[:4].decode(),
            "version": "2.0",
            "name": dec(h[0x16:0x36].split(b"\x00")[0]),
            "author": dec(h[0x36:0x56].split(b"\x00")[0]),
            "released": dec(h[0x56:0x76].split(b"\x00")[0]),
            "subtunes": songs or 1, "startsubtune": start or 1,
            "loadaddr": load, "initaddr": init, "playaddr": play,
            "clockspeed": {0: "PAL 50Hz", 1: "NTSC 60Hz", 2: "PAL / NTSC"}.get(flags & 3, "PAL 50Hz"),
            "sidmodel": "MOS8580" if (flags >> 4) & 1 else "MOS6581",
            "datasize": os.path.getsize(path),
        }
    except Exception:
        return None


# --------------------------------------------------------------------------
# 文件夹内容
# --------------------------------------------------------------------------
def physical_folder(web_folder, factoid=(0, 0)):
    """GET 的 folder（带前导 /）→ (folders, files)。"""
    rel = web_folder.strip("/")
    if ".." in web_folder:
        return None
    base = disk_dir_of(rel)
    if not os.path.isdir(base):
        return None

    web_of = web_names_under(rel)        # 磁盘安全名 → 网页原名
    adding = []                          # 追加型条目（$ / ^ / GROUPS 成员）
    claimed = set()                      # 已经被追加条目占用的磁盘名

    # ---- 1) 追加型：根 ($ 播放列表 + CSDb)、HVSC 根的 7 个快捷键、GROUPS 成员 ----
    if not rel:
        adding.append(make_folder_entry("CSDb Music Competitions", "CSDb Music Competitions"))
        claimed.add(safe_name("CSDb Music Competitions").lower())
        for r in db_rows('SELECT collection_path FROM folders '
                         'WHERE collection_path LIKE "$%" ORDER BY collection_path'):
            p = r["collection_path"]
            # 官方 DB 里有、但当前网站/本地镜像已不存在的，不列出来
            if not os.path.isdir(disk_dir_of(p)):
                continue
            adding.append(make_folder_entry(p, p))
            claimed.add(safe_name(p).lower())

    if rel == "_High Voltage SID Collection":
        for i in range(5):
            nm = f"^00{i}New in HVSC update #{int(HVSC_VERSION) - i}"
            adding.append(make_folder_entry(nm, rel + "/" + nm, ss_type="new",
                                            ss_query=str(int(HVSC_VERSION) - i)))
            claimed.add(safe_name(nm).lower())
        for nm, q in (("^030All multispeed tunes", "multispeed"),
                      ("^035All multisid tunes", "multisid")):
            adding.append(make_folder_entry(nm, rel + "/" + nm, ss_type="special", ss_query=q))
            claimed.add(safe_name(nm).lower())

    if rel.startswith("_High Voltage SID Collection/GROUPS/"):
        parts = rel.split("/")
        group = parts[2] if len(parts) > 2 else ""
        for m in db_rows("SELECT folder, redirect FROM groups WHERE name=?", (group,)):
            nm = m["folder"]
            adding.append(make_folder_entry(nm, rel + "/" + nm, rf_path=m["redirect"] or ""))
            claimed.add(safe_name(nm).lower())

    # ---- 2) 磁盘实体条目 ----
    dirs, files = [], []
    for disk_name in sorted(os.listdir(base)):
        if disk_name in SKIP_ENTRIES:
            continue
        web_name = web_of.get(safe_name(disk_name).lower(), disk_name)
        if safe_name(web_name).lower() in claimed:
            continue                     # 已由上面追加
        cp = (rel + "/" + web_name) if rel else web_name
        p = os.path.join(base, disk_name)
        if os.path.isdir(p):
            dirs.append(make_folder_entry(web_name, cp))
        elif disk_name.lower().endswith(MUSIC_EXT):
            files.append(file_entry(cp, web_name, factoid=factoid))
        # .str/.wds 等一概不显示（上游行为）

    # 上游顺序：scandir 的实体条目在前，追加的 $ / ^ / GROUPS 成员在后
    return dirs + adding, files


def symlist_folder(web_folder, factoid=(0, 0)):
    """$ 播放列表：内容来自 data/symlists.json。

    官方 DeepSID_Database.zip 里 symlists 表是空的（README 明说 "There are no
    playlists."），所以列表内容只能用 fetch_symlists.py 从线上抓。"""
    name = web_folder.strip("/")
    entry = (SYMLISTS or {}).get(name)
    if entry and entry.get("files"):
        files = []
        for f in entry["files"]:
            subst = f.get("substname") or ""
            # 播放列表可以指定「该曲从这个子曲开始播」（上游 symlists.subtune）
            start = f.get("start")
            files.append(file_entry(f["filename"], f["filename"], subst=subst,
                                    sym_subtune=start))
        return [], files
    # 没抓到的列表：本地镜像里已有实体副本，退化读盘
    return physical_folder(web_folder, factoid)


def csdb_compo_folder(web_folder):
    """CSDb Music Competitions/<竞赛名>：内容与名次来自 competitions_cache。"""
    if web_folder.strip("/") == "CSDb Music Competitions":
        folders = []
        for r in db_rows("SELECT competition,year,country,type,event_id FROM competitions "
                         "ORDER BY competition"):
            e = make_folder_entry(r["competition"],
                                  "CSDb Music Competitions/" + r["competition"], compo=True)
            e["compo_year"] = r["year"] or 0
            e["compo_country"] = r["country"] or ""
            e["compo_type"] = r["type"] or ""
            e["compo_id"] = r["event_id"] or 0
            cnt = db_one("SELECT files FROM folders WHERE collection_path=?",
                         (r["competition"],))
            e["filescount"] = (cnt or {}).get("files") or 0
            folders.append(e)
        return folders, []

    compo = web_folder.strip("/").split("/")[1]

    # 优先用线上抓好的顺序（DB 的 competitions_cache 没有 ORDER BY 的语义）
    pinned = (CSDB_COMPOS or {}).get(compo)
    if pinned:
        files = [file_entry(f["filename"], f["filename"], subst=f["substname"])
                 for f in pinned]
        return [], files

    row = db_one("SELECT event_id,name FROM competitions WHERE competition=? LIMIT 1", (compo,))
    if not row:
        return None
    files = []
    for r in db_rows("SELECT cf.collection_path, cc.place FROM competitions_cache cc "
                     "JOIN files cf ON cf.id = cc.file_id "
                     "WHERE cc.event_id=? AND cc.name=? ORDER BY (cc.place<0) DESC, cc.place, cc.id",
                     (row["event_id"], row["name"])):
        place = r["place"] if r["place"] is not None else 0
        num = ('<span class="q">?</span><span class="q">?</span><span class="dot">.</span> '
               if place in (-1, 0) else f"{place}.")
        files.append(file_entry(r["collection_path"], r["collection_path"], compo_place=num))
    return [], files


# --------------------------------------------------------------------------
# 搜索（复刻上游的 #all# / author / player / tag / type / special / latest）
# --------------------------------------------------------------------------
def parse_query(query):
    quoted = re.findall(r'"[^"]+"', query or "")
    q = query or ""
    for phrase in quoted:
        q = q.replace(phrase, phrase.strip('"').replace("_", "\u00a4"))
    words = (q.replace('"', "")).split("_")
    return [w.replace("\u00a4", "_") for w in words]


def like_clause(cols, query):
    """把 '-word' 变排除、其余变 AND LIKE。"""
    include, exclude = [], []
    for w in parse_query(query):
        if not w:
            continue
        if w.startswith("-"):
            exclude.append((cols, w[1:]))
        else:
            include.append((cols, w))
    return include, exclude


def search_files(stype, query, context=None):
    """返回文件 collection_path 列表（未分页、非 CGSC 在前）。"""
    stype_sql = "collection_path" if stype == "fullname" else stype
    ctx_sql, ctx_args = "", ()
    if context:
        ctx_sql = " AND collection_path LIKE ?"
        ctx_args = (context.strip("/") + "%",)

    if stype_sql == "type":
        rows = db_rows("SELECT collection_path FROM files WHERE type=?" + ctx_sql,
                       (query,) + ctx_args)
        return [r["collection_path"] for r in rows]

    if stype_sql == "special":
        q = (query or "").lower()
        if q == "multispeed":
            rows = db_rows(
                "SELECT DISTINCT f.collection_path FROM files f "
                "JOIN tags_lookup l ON l.files_id = f.id "
                "JOIN tags_info i ON i.id = l.tags_id "
                'WHERE i.name IN ("multispeed","2x","3x","4x","5x","6x","7x","8x","9x",'
                '"10x","11x","12x","13x","14x","15x","16x")' + ctx_sql, ctx_args)
        elif q == "multisid":
            rows = db_rows("SELECT collection_path FROM files "
                           "WHERE (collection_path LIKE '%_2SID%' OR collection_path LIKE '%_3SID%' "
                           "OR collection_path LIKE '%_4SID%' OR collection_path LIKE '%_8SID%' "
                           "OR collection_path LIKE '%_10SID%')" + ctx_sql, ctx_args)
        else:
            rows = []
        return [r["collection_path"] for r in rows]

    if stype_sql == "latest":
        parts = (query or "").split(",")
        ver = parts[1] if len(parts) > 1 else HVSC_VERSION
        rows = db_rows("SELECT collection_path FROM files WHERE new=? AND collection_path LIKE ?" +
                       ctx_sql, (ver, "%" + parts[0] + "%") + ctx_args)
        return [r["collection_path"] for r in rows]

    if stype_sql == "tag":
        rows = db_rows(
            "SELECT DISTINCT f.collection_path FROM files f "
            "JOIN tags_lookup l ON l.files_id = f.id "
            "JOIN tags_info i ON i.id = l.tags_id WHERE i.name LIKE ?" + ctx_sql,
            ("%" + (query or "") + "%",) + ctx_args)
        return [r["collection_path"] for r in rows]

    if stype_sql == "new":
        v = (query or "").replace(".", "")
        rows = db_rows("SELECT collection_path FROM files WHERE CAST(new AS TEXT) LIKE ?" + ctx_sql,
                       ("%" + v + "%",) + ctx_args)
        return [r["collection_path"] for r in rows]

    # 普通字段搜索（含 #all#）
    if stype_sql == "#all#":
        cols = ["f.collection_path", "f.author", "f.released", "f.player",
                'COALESCE(pp.pretty_name,"")', "f.stil"]
    elif stype_sql == "player":
        # 上游：player 搜索走 COALESCE(pretty_name, player)，不是裸 player 列
        cols = ['COALESCE(pp.pretty_name, f.player)']
    else:
        cols = ["f." + stype_sql]
    # 单列就只搜那一列（原来写死 collection_path，导致 author/player 搜索
    # 连文件名都匹配，条数比线上多）
    joined = cols[0] if len(cols) == 1 else " || ' ' || ".join(cols)
    sql = (f"SELECT f.collection_path FROM files f "
           f"LEFT JOIN players_pretty pp ON pp.raw_name = f.player WHERE 1=1")
    args = []
    if context:
        sql += " AND f.collection_path LIKE ?"
        args.append(context.strip("/") + "%")
    include, exclude = like_clause(joined, query)
    for col, word in include:
        sql += f" AND {joined} LIKE ?"
        args.append("%" + word + "%")
    for col, word in exclude:
        sql += f" AND {joined} NOT LIKE ?"
        args.append("%" + word + "%")
    rows = db_rows(sql, args)
    return [r["collection_path"] for r in rows]


def search_folders(stype, query, context=None):
    """文件夹命中的 collection_path 列表（上游会排除 ! 私有和 ^ 快捷键）。"""
    ctx_sql, ctx_args = "", ()
    if context:
        ctx_sql = " AND collection_path LIKE ?"
        ctx_args = (context.strip("/") + "%",)
    sql = ("SELECT collection_path FROM folders WHERE 1=1"
           + ctx_sql + ' AND collection_path NOT LIKE "!%"'
           + ' AND collection_path NOT LIKE "_High Voltage SID Collection/^%"')
    args = list(ctx_args)
    words = [(w[0] == "-", w.lstrip("-")) for w in parse_query(query) if w]
    for neg, w in words:
        sql += " AND collection_path " + ("NOT LIKE ?" if neg else "LIKE ?")
        args.append("%" + w + "%")
    # #all# 还要按作曲家真名命中（上游是**顶层 OR**，不是 AND：
    # 搜 "Hubbard" 既命中路径，也命中 composers.full_name 指到的目录）
    tail = ""
    if stype == "#all#":
        names = [w for neg, w in words if not neg]
        if names:
            extra = db_rows("SELECT collection_path FROM composers WHERE full_name LIKE ?" +
                            ("".join(" AND full_name LIKE ?" for _ in names[1:])),
                            tuple("%" + n + "%" for n in names))
            if extra:
                tail = " OR " + " OR ".join("collection_path=?" for _ in extra)
                args += [e["collection_path"] for e in extra]
    return [r["collection_path"] for r in db_rows(sql + tail, args)]


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if "--quiet" not in sys.argv:
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if path.startswith("/music/"):
            return self.serve_music(path[len("/music/"):])
        if path.startswith("/php/"):
            try:
                return self.serve_php(path[len("/php/"):], qs)
            except Exception as e:
                import traceback
                traceback.print_exc()
                return self.json({"status": "error", "message": repr(e)})
        return self.serve_static(path)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path.startswith("/php/"):
            return self.serve_php(path[len("/php/"):], {})
        return self.json({"status": "ok"})

    # ---- 静态 ----
    def serve_static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        target = os.path.join(WEB, *path.lstrip("/").split("/"))
        if os.path.isdir(target):
            target = os.path.join(target, "index.html")
        if not os.path.isfile(target):
            return self.send_error(404, "not found: " + path)
        ctype = {
            ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8", ".json": "application/json",
            ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
            ".gif": "image/gif", ".ico": "image/x-icon", ".wasm": "application/wasm",
            ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf",
            ".eot": "application/vnd.ms-fontobject",
        }.get(os.path.splitext(target)[1].lower(), "application/octet-stream")
        data = open(target, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store, must-revalidate")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.end_headers()
        self.wfile.write(data)

    # ---- 音乐文件 ----
    def serve_music(self, rel):
        rel = re.sub(r"/+", "/", urllib.parse.unquote(rel).strip("/"))
        target = disk_path_of(rel)
        if not os.path.isfile(target):
            self.send_error(404, "music not found: " + rel)
            return
        data = open(target, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ---- PHP 等价接口 ----
    def serve_php(self, name, qs):
        g = lambda k, d="": (qs.get(k) or [d])[0]

        if name == "music.php":
            return self.php_music(g)
        if name == "info.php":
            return self.php_info(g)
        if name == "file_exists.php":
            f = g("file")
            p = disk_path_of(f.lstrip("/"))
            return self.text("1" if os.path.isfile(p) else "0")
        if name == "symlist_folders.php":
            rows = db_rows('SELECT id,collection_path,files FROM folders '
                           'WHERE collection_path LIKE "$%" ORDER BY collection_path')
            return self.json({"status": "ok", "symlists": [
                {"id": r["id"], "fullname": r["collection_path"],
                 "files": r["files"], "public": r["collection_path"][0] == "$"} for r in rows]})
        if name == "player_list.php":
            return self.php_player_list()
        if name == "tags_get.php":
            f = g("fullname")
            row = db_one("SELECT id FROM files WHERE collection_path=? LIMIT 1",
                         (f.lstrip("/"),))
            if not row:
                return self.json({"status": "ok", "all": [], "sid": [], "id": 0,
                                  "start": 0, "end": 0})
            names, types, ids, st, en = tags_of(row["id"])
            tags = [{"id": i, "name": n, "type": t} for i, n, t in zip(ids, names, types)]
            return self.json({"status": "ok", "all": tags, "sid": tags,
                              "id": row["id"], "start": st, "end": en})
        if name == "settings.php":
            return self.json({"status": "ok", "settings": {
                "firstsubtune": 0, "primaryrelease": 0, "delaynext": 0,
                "skiptune": 0, "marktune": 0, "skipbad": 0,
                "skiplong": 0, "skipshort": 0, "delayduration": 0}})
        if name == "root.php":
            # 首页推荐位：本地无此数据，给个空 HTML（结构要齐，前端直接取的）
            return self.json({"status": "ok", "html": "", "left": "", "right": ""})
        if name == "composer.php":
            import composer_page
            full = g("fullname").strip("/")
            return self.json({"status": "ok",
                              **composer_page.composer_page(full, WEB, db_one)})
        if name in ("groups.php",):
            return self.json({"status": "ok", "dexter_html": "", "annex_html": ""})
        if name in ("csdb.php",):
            return self.json({"status": "ok", "sticky": "", "html": "", "count": 0,
                              "entries": 0, "primary": ""})
        if name in ("sundry_message.php",):
            return self.json({"status": "ok", "html": "", "type": "notes"})
        if name in ("annex_help.php",):
            return self.json({"status": "ok", "html": ""})
        if name in ("csdb_folders.php",):
            return self.json([])
        if name in ("gb64.php",):
            return self.json({"status": "ok", "html": "", "annex_html": "", "rating": 0})
        return self.json({"status": "ok"})

    def php_player_list(self):
        rows = db_rows("SELECT * FROM players_info ORDER BY "
                       "CASE WHEN title LIKE 'The %' THEN substr(title,4) ELSE title END")
        out = []
        for r in rows:
            devs = [d for d in str(r["developer"] or "").split("|") if d]
            years = ""
            if str(r["start_year"]) != "0000":
                years += str(r["start_year"])
            if str(r["end_year"]) != "0000":
                years += "-" + str(r["end_year"])
            search = r["search"] or r["title"]
            imgs = [f for f in os.listdir(os.path.join(WEB, "images", "players"))
                    if f.startswith(f"{r['id']}_1_")] if os.path.isdir(
                os.path.join(WEB, "images", "players")) else []
            thumb = "images/players/" + imgs[0] if imgs else "images/player.png"
            out.append(f'<tr><td class="thumbnail"><a class="player-entry" href="#" '
                       f'data-id="{r["id"]}" data-search="{search}">'
                       f'<img src="{thumb}" alt="{r["title"]}" /></a></td>'
                       f'<td class="info"><a class="name player-entry" href="#" '
                       f'data-id="{r["id"]}" data-search="{search}">{r["title"]}</a><br />'
                       f'{years} by {", ".join(devs)}<br />'
                       f'<span class="player-line" style="margin-right:0;">{r["platform"] or ""}</span>'
                       f'</td></tr>')
        html = ('<p style="margin-top:0;">This is a list of all the players/editors in the '
                'database. Click one and the SID browser will find all tunes related to it.</p>'
                '<table class="releases">' + "".join(out) + "</table>")
        sticky = '<h2 style="display:inline-block;margin-top:0;">Players / Editors</h2>'
        return self.json({"status": "ok", "sticky": sticky, "html": html})

    def php_info(self, g):
        full = g("fullname").lstrip("/")
        if full.lower().endswith(".mus"):
            info = {"subtunes": 1, "startsubtune": 1, "name": "N/A", "author": "",
                    "released": "", "stil": "", "flags": 0, "sidcount": 1,
                    "sidaddressconfig": 0, "sidaddressstart": 0,
                    "panninglayout": 0, "panningmode": 0, "fmopl": 0}
            return self.json({"status": "ok", "info": info})

        row = db_one("SELECT * FROM files WHERE collection_path=? LIMIT 1", (full,))
        if not row:
            h = sid_legacy_hash(disk_path_of(full))
            if h:
                row = db_one("SELECT * FROM files WHERE hash=? LIMIT 1", (h,))
        if row:
            info = {
                "player": row["player"], "lengths": row["lengths"], "type": row["type"],
                "version": row["version"], "playertype": row["player_type"],
                "playercompat": row["player_compat"], "clockspeed": row["clock_speed"],
                "sidmodel": row["sid_model"], "flags": 0, "sidcount": 1,
                "sidaddressconfig": 0, "sidaddressstart": 0,
                "panninglayout": 0, "panningmode": 0, "fmopl": 0,
                "dataoffset": row["data_offset"], "datasize": row["data_size"],
                "loadaddr": row["load_addr"], "initaddr": row["init_addr"],
                "playaddr": row["play_addr"], "subtunes": row["subtunes"],
                "startsubtune": row["start_subtune"], "name": row["name"],
                "author": row["author"], "released": row["released"],
                "hash": row["hash"], "stil": row["stil"],
            }
        else:
            info = read_sid_header(disk_path_of(full))
            if not info:
                return self.json({"status": "error", "message": "cannot read SID"})
            info["dataoffset"] = 0
        if info.get("sidmodel") != "MOS8580":
            info["sidmodel"] = "MOS6581"
        return self.json({"status": "ok", "info": info})

    def php_music(self, g):
        folder = g("folder")
        stype = g("searchType", "#all#")
        query = g("searchQuery")
        here = g("searchHere", "0") in ("1", "true")
        try:
            page = max(1, int(g("page", "1") or 1))
        except ValueError:
            page = 1
        factoid = (int(g("factoidTop", "0") or 0), int(g("factoidBottom", "0") or 0))

        is_searching = bool(query)
        is_public = folder.startswith("/$")
        is_csdb = folder.startswith("/CSDb Music Competitions")
        message = ""
        owner = ""
        results = 0
        pages = 0

        if is_searching:
            ctx = folder if here else None
            fpaths = search_files(stype, query, ctx)
            # 上游只有这几种搜索类型会同时搜文件夹（music.php:708）、
            # player / tag / type 等只搜文件
            dpaths = (search_folders(stype, query, ctx)
                      if stype in ("#all#", "fullname", "author", "new", "folders") else [])

            # 上游：CGSC 排在最后，且分页要跨过
            def split(lst):
                a = [p for p in lst if p.startswith(CGSC_PREFIX + "/")]
                b = [p for p in lst if not p.startswith(CGSC_PREFIX + "/")]
                return sorted(b, key=str.lower), sorted(a, key=str.lower)

            fdirs, fcgsc_d = split(dpaths)
            ffiles, fcgsc_f = split(fpaths)
            non = fdirs + ffiles
            cgsc = fcgsc_d + fcgsc_f

            results = len(non) + len(cgsc)
            pages_non = (len(non) + PAGE_SIZE - 1) // PAGE_SIZE
            pages = pages_non + (len(cgsc) + PAGE_SIZE - 1) // PAGE_SIZE

            if page <= pages_non:
                chunk = non[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
                if page < pages and page == pages_non:
                    message = "#CGSCNEXT#"
            else:
                off = (page - pages_non - 1) * PAGE_SIZE
                chunk = cgsc[off:off + PAGE_SIZE]

            folders, files = [], []
            for p in chunk:
                nm = p.rsplit("/", 1)[-1]
                if p.lower().endswith(MUSIC_EXT) or os.path.isfile(disk_path_of(p)):
                    files.append(file_entry(p, p, factoid=factoid))
                else:
                    # 搜索结果的 foldername 用**完整路径**（上游 $file 就是完整路径，
                    # 前端拿它当 data-name 直接跳转）
                    folders.append(make_folder_entry(
                        p, p, compo=p.startswith("CSDb Music Competitions"),
                        ss_type="latest" if stype == "folders" else "",
                        ss_query="/" + nm + "/," + HVSC_VERSION if stype == "folders" else ""))

        elif is_public and not is_csdb:
            r = symlist_folder(folder, factoid) or ([], [])
            folders, files = r
            ent = (SYMLISTS or {}).get(folder.strip("/")) or {}
            owner = ent.get("owner") or "an unknown user"

        elif is_csdb:
            r = csdb_compo_folder(folder)
            if r is None:
                return self.json({"status": "error", "message": "no such folder"})
            folders, files = r

        else:
            r = physical_folder(folder, factoid)
            if r is None:
                return self.json({"status": "error", "message": "no such folder"})
            folders, files = r

        # 非搜索时手动分页（目录里单个目录文件不会超过 400，但保险）
        if not is_searching:
            pages = 1
            results = 0

        uploads = db_one("SELECT COUNT(1) c FROM uploads WHERE date(uploaded)=date('now')")
        n_up = uploads["c"] if uploads else 0
        uploads_text = ("NO NEW FILES TODAY" if not n_up else
                        "ONE NEW FILE TODAY" if n_up == 1 else f"{n_up} NEW FILES TODAY")

        return self.json({
            "status": "ok", "files": files, "folders": folders,
            "results": results, "pages": pages, "message": message,
            "incompatible": "", "owner": owner,
            "compo": is_csdb, "today": "NO NEW SIDS", "uploads": uploads_text,
        })

    # ---- 输出 ----
    def json(self, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        # 关键：必须是 text/html。前端用 $.parseJSON(data)，
        # 若报 application/json，jQuery 会先解析成对象，前端再 parseJSON(对象) 就抛异常。
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def text(self, s):
        data = s.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def find_music():
    """音乐根目录：优先本仓库的 music/，其次兼容之前的 spfm 工作区布局。

    曲库（694 MB、129,833 个文件）不进 git，见 .gitignore。"""
    here = [
        os.path.join(HERE, "music"),
        os.path.join(HERE, "..", "spfm_sid6581", "sid", "deepsid"),  # 旧工作区的曲库
        os.path.join(HERE, "..", "..", "sid", "deepsid"),
        os.path.join(HERE, "..", "sid", "deepsid"),
    ]
    for p in here:
        p = os.path.abspath(p)
        if os.path.isdir(p):
            return p
    return os.path.abspath(here[0])


def main():
    global WEB, MUSIC, DB
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=WEB)
    ap.add_argument("--music", default=None,
                    help="曲库目录（默认 ./music，缺失时回退到旧布局）")
    ap.add_argument("--db", default=os.path.join(HERE, "data", "deepsid.db"))
    ap.add_argument("--port", type=int, default=8769)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    WEB = os.path.abspath(a.root)
    MUSIC = os.path.abspath(a.music) if a.music else find_music()
    if not os.path.isdir(MUSIC):
        print("music root not found:", MUSIC, file=sys.stderr)
        print("把 HVSC / CGSC / SID Happens 解到 ./music 下，或用 --music 指定",
              file=sys.stderr)
        return 1
    if not os.path.isfile(a.db):
        print("database not found:", a.db, file=sys.stderr)
        print("先运行: python -I sql2sqlite.py data/DeepSID_Database.zip data/deepsid.db",
              file=sys.stderr)
        return 1
    DB = sqlite3.connect(os.path.abspath(a.db), check_same_thread=False)
    DB.row_factory = None

    global SYMLISTS
    sl_path = os.path.join(os.path.dirname(os.path.abspath(a.db)), "symlists.json")
    if os.path.isfile(sl_path):
        SYMLISTS = json.load(open(sl_path, encoding="utf-8"))
        print(f"symlists = {len(SYMLISTS)} 个播放列表")
    else:
        print("symlists = 未找到（$ 播放列表将退化为读本地目录）")

    global CGSC_PLAYERS
    cg_path = os.path.join(os.path.dirname(os.path.abspath(a.db)), "cgsc_players.json")
    if os.path.isfile(cg_path):
        CGSC_PLAYERS = json.load(open(cg_path, encoding="utf-8"))
        print(f"cgsc  = {len(CGSC_PLAYERS)} 个 .mus 播放器名")

    global CSDB_COMPOS
    cs_path = os.path.join(os.path.dirname(os.path.abspath(a.db)), "csdb_compos.json")
    if os.path.isfile(cs_path):
        CSDB_COMPOS = json.load(open(cs_path, encoding="utf-8"))
        print(f"compos= {len(CSDB_COMPOS)} 个竞赛顺序")

    print(f"web   = {WEB}")
    print(f"music = {MUSIC}")
    print(f"db    = {os.path.abspath(a.db)}")
    print(f"open  = http://127.0.0.1:{a.port}/")
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())

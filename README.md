# DeepSID 抓取工具

DeepSID（https://deepsid.chordian.net）没有官方 API 文档，但它的前端只靠两个无鉴权的
HTTP 接口工作。这里的脚本就是从 `js/browser.js` / `js/main.js` 逆向出来的等价实现。

## 接口（速查）

```
# 列目录 / 搜索
GET https://deepsid.chordian.net/php/music.php
    ?folder=<绝对路径，必须带前导 />
    &searchType=#all#|fullname|author|tag|rating|new
    &searchQuery=<关键词>
    &searchHere=0
    &page=1
Header: X-Requested-With: XMLHttpRequest
        Referer: https://deepsid.chordian.net/

# 下载单个文件（路径 = /music/ + 服务器相对路径）
GET https://deepsid.chordian.net/music/<相对路径>
Header: Referer: https://deepsid.chordian.net/
```

要点：

- `folder` 不带前导 `/` 会 **500**。
- `/music/` 目录本身 **403**，不能列目录、也没有整包 zip，只能按已知文件名逐个取。
- 搜索结果里的 `filename` 是完整服务器路径；**目录浏览时只有文件名**，必须拼
  `folder + "/" + filename`，否则 404。
- 每页 400 条，`pages` 字段给总页数。
- `tag` 搜索依赖人工标注，不完整；要精确判定多芯片曲子请直接读 PSID 头
  （v3 的 `SID2` / v4 的 `SID3` 地址字段）。

## 顶层目录

| 目录 | 文件数 | 本地目录 | 说明 |
|---|---|---|---|
| `_High Voltage SID Collection` | 61,157 | `refs/hvsc/C64Music` | 正式集合，另有官方 7z：`https://hvsc.brona.dk/HVSC/HVSC_85-all-of-them.7z` |
| `_Compute's Gazette SID Collection` | 16,610 | `music/` | 全部是 `.mus`（Compute's Gazette 自有格式，不是 SID） |
| `_SID Happens` | 4,086 | `music/` | 投稿区，`.sid` / `.rsid` |
| `_Exotic SID Tunes Collection` | 10 | `music/` | 极小，全部 4SID~10SID |
| `CSDb Music Competitions` | 889 个子目录 | — | 只是 HVSC 文件的索引，无独立文件 |
| `$...`（150 个） | 3~1039/个 | — | 收藏列表，同样是 HVSC/SID Happens 文件的指针 |

即：真正独立的“包”只有 Compute's Gazette、SID Happens、Exotic 三个。
顶层 `$` 播放列表和 `CSDb Music Competitions` 共 151 项，2026-12-09 全量遍历过，
**引用的文件 100% 落在上述四个集合内**（含 4 个俄语 `$Геройский Хобототряс` 列表），
所以不需要额外下载。

本地目录名一律用集合的完整名称，不用缩写（`exotic` 不是 `estc`，
`computes_gazette` 不是 `cgsc`）。

## 用法

```bash
# 1. 抓某个搜索结果的整套文件（自动处理同名冲突）
python -I search_grab.py "#all#" "3sid" "E:/.../music/3sid"

# 2. 爬一个集合的完整文件清单
python -I crawl.py "<out.json>" "_Compute's Gazette SID Collection,_SID Happens"

# 3. 清单 -> aria2c 任务表
python -I mklist.py "<manifest.json[,manifest2.json]>" "<dest_root>" "<jobs.txt>"

# 4. 跑下载（aria2c 在 D:\msys64\mingw64\bin）
/d/msys64/mingw64/bin/aria2c.exe -i "<jobs.txt>" -j16 -x4 -s4 -k1M \
    --file-allocation=none --allow-overwrite=false --auto-file-renaming=false \
    --max-tries=5 --retry-wait=2 --referer="https://deepsid.chordian.net/" \
    --user-agent="Mozilla/5.0" --console-log-level=warn
```

注意：`-j 16` 是实测较优值（服务器限流，16 并发约 12 文件/s、60 KB/s）。

---

# 本地运行 DeepSID（用作者开源项目补全）

用作者的 MIT 仓库 <https://github.com/Chordian/deepsid> 逐段复刻 PHP 接口，元数据直接吃官方发布的
`DeepSID_Database.zip`。播放器名、时长、STIL、标签、HVSC 版本号、CSDb 名次、
国旗、作曲家头像全部是真的，不是猜的。

## 一条命令

```bash
cd E:\working\zcode-projects\deepsid_denjhang
python -I setup_local.py --proxy http://127.0.0.1:7890
```

首次：转数据库 → 抓播放列表 → 抓竞赛顺序 → 抓 .mus 播放器名 → 起服务。
之后只 `--serve`。打开 <http://127.0.0.1:8769/>。

## 官方数据库里故意没有的三块

| 缺的东西 | 原因 | 补法 |
|---|---|---|
| `symlists` 表空 | README 明说 "There are no playlists." | `fetch_symlists.py` → `data/symlists.json`（11,829 条） |
| 竞赛目录**展示顺序** | `competitions_cache` 只存名次不存顺序 | `fetch_csdb_compos.py` → `data/csdb_compos.json` |
| `.mus` 播放器名 | 上游靠「同目录有无 `.str`」推，`.str` 不上网页 | `fetch_cgsc_players.py` → `data/cgsc_players.json`（4,382 首 Stereo_SidPlayer） |

三份 JSON 一次性抓取后本地固化，之后完全离线。

## 文件

```
web/                    静态前端（官方 Images/Fonts zip 已解包进 images/ fonts/）
data/deepsid.db         官方 dump → SQLite（81,707 首元数据）
data/*.json             上面三块补抓结果
sql2sqlite.py           MySQL dump → SQLite（手写转义解析，不用正则抠引号）
localserve.py           服务本体（接口逻辑按 php/music.php 复刻）
composer_page.py        作曲家资料页（对应 php/composer.php）
fetch_*.py              三个线上补抓脚本
crawl/                  爬虫与下载（common.py + crawl_* / dl / merge / verify）
music/                  曲库（不进 git）
```

音乐文件放 `music/`（155 顶层 / 3,887 目录 / **129,852 文件 / 946 MB**）。
**曲库不进 git**（见 `.gitignore`），需要自己解压；`localserve.py` 会依次找
`./music`（本仓库唯一位置，曲库已从 spfm_sid6581 整体剪过来）。

## 爬虫与下载

`crawl/` 目录负责把曲库和前端静态站抓到本地，用 `common.py` 共享接口调用
（必须带 `X-Requested-With`、`folder` 必须带前导 `/`、串行 + 退避重试）。
完整跑法与踩坑说明见 [crawl/README.md](crawl/README.md)。

最小可用流程：
```bash
cd crawl
python -I crawl_final.py                    # 整棵目录树
python -I merge_build.py .cache/tree.json -- ../music
python -I dl.py .cache/tree.json --run --proxy http://127.0.0.1:7890
python -I fill_virtual.py .cache/tree.json --root ../music
python -I verify_mirror.py .cache/tree.json
```

## 复刻的上游细节（挖掉哪条都会「能跑但不一样」）

1. `folder` 带前导 `/`；目录列表来自文件系统、元数据来自 `folders`/`files` 表，
   两边靠 `safe_name()` 对账（网页的 `:` `.` 在 Windows 上是 `_`）。
2. `filename` 语义分两种：物理目录给纯文件名，搜索 / `$` 列表 / 竞赛给完整路径；
   改名与名次放 `substname`。
3. 目录内条目按**字节序**（`scandir` 不排序）；追加型条目（`$`、`^`、GROUPS 成员）
   **排在实体条目之后**。
4. `^` 那 7 个是硬编码的搜索快捷键（`ss_type`/`ss_query`），不落盘。
5. GROUPS 成员目录是重定向（`rf_path`）。
6. 竞赛名次 = `str_pad($num,4,"0",STR_PAD_LEFT)` + 去掉首个下划线；`??` 用三段 span。
7. 标签排序：类型优先级 + 类型内特殊规则 + 同分按字母；`tagidstart/end` 取
   **排序后**第一个 `end_id>0` 的标签。
8. `sid_model` 不是 8580 一律报 6581；`GENRE` 显示成 `other`；CGSC 时长固定 `5:00`。
9. 响应 `Content-Type` 必须是 `text/html`（前端用 `$.parseJSON`），
   并必须带 `X-Requested-With: XMLHttpRequest`。

## 与线上的已知差异（数据层面）

- 官方 dump 是 HVSC #85 / CGSC #148，线上已 #86 / #149 ⇒ `_SID Happens` 少数新曲
  的播放器名/时长略有出入。
- 21 个文件列得出但播不了：服务器上本来就 404（如 `Tomas_Danko_01.sid`）。
- `player_list` / composer 页的 Chartist 图表：上游用线上统计现算，本地留相同占位。

## 弹窗

`web/local-debug.js` 定义 `__quietAlert`，`js/` 下 36 处 `alert(` 已替换，
`player.js` 的 `showError()` 也重写成只 `console.warn`（`alert` 阻塞 JS 线程）。

## 版权

`web/` 与 `refs/deepsid-upstream/` 是 **Jens-Christian Huus (Chordian)** 的第三方
代码（MIT），仓库根 `LICENSE` 不覆盖。`data/*` 的数据库与图片同样是他发布的资源。

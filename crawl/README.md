# 爬虫与下载脚本

把 https://deepsid.chordian.net 的**曲库**和**前端静态站**抓到本地。

所有脚本都能直接用 `python -I xxx.py` 跑（`-I` 隔离模式不把脚本目录放进
`sys.path`，所以每个脚本自己 `sys.path.insert` 再 `import common`）。

## 公共约定（`common.py`）

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `DEEPSID_MUSIC` | `../music` | 曲库根目录 |
| `DEEPSID_CACHE` | `./.cache` | 中间产物（tree.json / 任务表 / 校验报告） |
| `DEEPSID_PROXY` | 空 | 下载与抓取走的代理，如 `http://127.0.0.1:7890` |
| `DEEPSID_ARIA` | `D:/msys64/mingw64/bin/aria2c.exe` | aria2c 路径 |

接口的两个硬要求（缺一个就被拒）：

- `X-Requested-With: XMLHttpRequest` — 少了返回纯文本 `Direct access not permitted.`
- `folder` 必须带**前导 `/`**，根目录用空字符串

## 抓曲库（按这个顺序跑）

```bash
cd crawl
python -I crawl_final.py                                   # 1. 整棵树 -> .cache/tree.json
python -I crawl_csdb.py                                    # 2. 889 个竞赛目录 -> .cache/csdb.json
python -I crawl_groups.py                                  # 3. GROUPS 成员展开 -> .cache/groups.json

python -I merge_build.py .cache/tree.json .cache/csdb.json .cache/groups.json \
        -- ../music                                        # 4. 目录 1:1 建出来
python -I dl.py .cache/tree.json --run --proxy http://127.0.0.1:7890
                                                           # 5. aria2c 下 129k 个文件
python -I fill_virtual.py .cache/tree.json .cache/csdb.json --root ../music
                                                           # 6. 补虚拟目录的重复份数
python -I verify_mirror.py .cache/tree.json .cache/csdb.json .cache/groups.json
                                                           # 7. 核对
```

**第 6 步不能省**。`merge_build.py` 按 basename 落盘，而 `$` 播放列表 / `^`
搜索快捷键 / GROUPS 成员目录里的条目是指向别处的完整路径——同一个
`Echoing.sid` 可能同时是 The_Tea_Drinker 和 TMR 的作品，按名字落盘会互相
覆盖，最后只剩一份。`fill_virtual.py` 按**内容 sha256 计数**补齐到网页的
份数，同名不同源用 `Name (2).sid` / `(3)` / `(4)` 后缀，绝不覆盖不同内容。

实测：54 个虚拟目录、12,278 份，补完 0 差异。

### 为什么必须串行

服务器对并发很敏感：8~12 线程 BFS 会大面积 500，3 线程 + 0.12 s 仍偶发。
`crawl_final.py` 是**串行 + 0.15 s 间隔 + 指数退避 + 每 20 节点落盘**，
可断点续爬（重跑会自动从已有的 tree.json 接着爬）。

### 为什么必须 aria2c

单连接被限流到约 60 KB/s；`-x8 -s8 -j16` 能到 1~2 MB/s。
另外 3.6 MB 的 `jsidplay2-005.wasm` 用 curl 抓会偶发 503 截断（`Content-Length`
对得上但文件不完整），moot 校验一下 `sha256` 更保险。

## 抓前端静态站

```bash
python -I crawl_site.py            # -> ../web（递归解析 HTML/CSS/JS 引用）
python -I verify_site.py           # 报告被引用但本地缺失的资源
```

`crawl_site.py` 只抓静态资源，不抓 `php/`（由 `localserve.py` 复刻）和
`music/`（由上面的流程下到 `music/`）。

**图片和字体不在页面引用链里**，要单独下官方的 7 个 zip（见仓库根 README）。

## 单独抓一批曲子

```bash
python -I grab3sid.py "#all#" "3sid" ../music/3sid      # 按搜索词抓到扁平目录
```

Windows 文件名大小写不敏感，同名不同源时加 `<集合>__` 前缀区分。

## 辅助脚本

| 脚本 | 用途 |
|---|---|
| `crawl_tree.py` | 最简单的逐层 BFS，不处理 `^` / `rf_path`，用来快速看树 |
| `crawl_all.py` | 队列式全量爬，失败放回队尾，适合长时间跑 |
| `build_mirror.py` | `merge_build.py` 的旧版（单文件输入） |
| `checkplaylists.py` | 核对 151 个 `$` 列表引用的文件是否都落在 4 个真实集合里 |

结论（2026-12-09 全量遍历）：**100% 落在 HVSC / CGSC / SID Happens / Exotic 内**，
所以不需要额外下载第 5 个集合。

`legacy/` 里是当时的中间版本，逻辑重复，只留备查。

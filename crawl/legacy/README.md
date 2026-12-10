# 历史脚本（保留备查，不建议再用）

这些是 2026-12-09 抓 DeepSID 时的中间版本，逻辑重复、路径写死、错误处理不一。
已被上一层的正式版本取代：

| 旧脚本 | 现在用 |
|---|---|
| `crawl.py` / `crawl2.py` / `crawl3.py` / `crawl_tree.py` | `../crawl_tree.py` |
| `crawl_serial.py` / `crawl_serial2.py` | `../crawl_all.py` |
| `crawl_part.py` / `crawl_sub.py` | `../crawl_final.py` |

主要区别：正式版本统一用 `common.py` 的 `api()`（带 `X-Requested-With`、
指数退避、代理支持），并把中间产物统一放 `crawl/.cache/`。

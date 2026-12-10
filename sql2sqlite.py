"""把官方 DeepSID_Database.zip 里的 MySQL dump 转成 SQLite，供 localserve.py 读取。

官方 dump 只有 MySQL 语法，本机没有 PHP/MySQL。这里只做一件事：
把 `INSERT INTO \`t\` (...) VALUES (...),(...);` 逐行解析、转义还原后写进 SQLite。

用法:
    python -I sql2sqlite.py <DeepSID_Database.zip> <输出.db>

要点
----
* MySQL 的转义是反斜杠风格：\\0 \\' \\" \\n \\r \\Z \\\\ 等，必须按字符流解析，
  不能用正则抠引号（路径里本来就有 `\\'`，即 Compute's 的撇号）。
* `NULL` 要写成 None，字符串里的 `NULL` 不能误判。
* `year(4)`、`date` 里的 `0000-00-00` 原样存成文本即可，SQLite 不校验。
"""
import os
import re
import sqlite3
import sys
import zipfile

ESCAPES = {
    "0": "\0", "'": "'", '"': '"', "b": "\b", "n": "\n", "r": "\r",
    "t": "\t", "Z": "\x1a", "\\": "\\", "%": "\\%", "_": "\\_",
}


def parse_tuples(body):
    """把 VALUES 后面的 `(...),(...)` 解析成行列表（每行是值列表）。"""
    rows = []
    i, n = 0, len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,":
            i += 1
        if i >= n or body[i] == ";":
            break
        if body[i] != "(":
            i += 1
            continue
        i += 1
        row = []
        while i < n:
            while i < n and body[i] in " \t\r\n":
                i += 1
            if body[i] == "'":
                i += 1
                buf = []
                while i < n:
                    c = body[i]
                    if c == "\\" and i + 1 < n:
                        d = body[i + 1]
                        buf.append(ESCAPES.get(d, d))
                        i += 2
                        continue
                    if c == "'":
                        # '' 是逃逸的单引号
                        if i + 1 < n and body[i + 1] == "'":
                            buf.append("'")
                            i += 2
                            continue
                        i += 1
                        break
                    buf.append(c)
                    i += 1
                row.append("".join(buf))
            else:
                j = i
                depth = 0
                while j < n:
                    ch = body[j]
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        if depth == 0:
                            break
                        depth -= 1
                    elif ch == "," and depth == 0:
                        break
                    j += 1
                tok = body[i:j].strip()
                i = j
                if tok.upper() == "NULL":
                    row.append(None)
                elif re.fullmatch(r"-?\d+", tok):
                    row.append(int(tok))
                elif re.fullmatch(r"-?\d+\.\d+", tok):
                    row.append(float(tok))
                else:
                    row.append(tok)
            while i < n and body[i] in " \t\r\n":
                i += 1
            if i < n and body[i] == ",":
                i += 1
                continue
            if i < n and body[i] == ")":
                i += 1
                break
        rows.append(row)
    return rows


INSERT_RE = re.compile(r"INSERT INTO `(\w+)` \(([^)]*)\) VALUES\s*", re.I)
CREATE_RE = re.compile(r"CREATE TABLE `(\w+)` \((.*?)\n\) ENGINE", re.S | re.I)


def columns_of(create_body):
    cols = []
    for line in create_body.splitlines():
        m = re.match(r"\s*`(\w+)`\s+(\w+)", line)
        if m:
            cols.append((m.group(1), m.group(2)))
    return cols


def convert(zip_path, db_path):
    z = zipfile.ZipFile(zip_path)
    if os.path.exists(db_path):
        os.remove(db_path)
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA journal_mode=OFF")
    con.execute("PRAGMA synchronous=OFF")

    total = 0
    for name in sorted(z.namelist()):
        if not name.endswith(".sql"):
            continue
        sql = z.read(name).decode("utf-8", "replace").replace("\r\n", "\n")

        created = set()
        for m in CREATE_RE.finditer(sql):
            table = m.group(1)
            cols = columns_of(m.group(2))
            if table in created or not cols:
                continue
            created.add(table)
            # 全部按 TEXT/INTEGER 存，不做类型映射之外的约束
            defs = ", ".join(
                f'"{c}" {"INTEGER" if t.lower() in ("mediumint", "smallint", "tinyint", "int", "year") else "TEXT"}'
                for c, t in cols
            )
            con.execute(f'CREATE TABLE IF NOT EXISTS "{table}" ({defs})')
            con.execute(f'CREATE INDEX IF NOT EXISTS "ix_{table}_id" ON "{table}"("id")')

        for m in INSERT_RE.finditer(sql):
            table = m.group(1)
            colnames = [c.strip().strip("`") for c in m.group(2).split(",")]
            body = sql[m.end():]
            # 空 INSERT 后面紧跟着下一条 INSERT 时，别把它的列名当数据行
            nxt = body.find("INSERT INTO")
            if nxt >= 0:
                body = body[:nxt]
            end = body.find(";\n")
            body = body if end < 0 else body[:end]
            rows = parse_tuples(body)
            if not rows:
                continue
            # 表可能在这个文件里没有 CREATE（极少见），按列名补齐
            exist = con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not exist:
                defs = ", ".join(f'"{c}" TEXT' for c in colnames)
                con.execute(f'CREATE TABLE "{table}" ({defs})')
            ph = ",".join("?" * len(colnames))
            collist = ",".join(f'"{c}"' for c in colnames)
            good = [r for r in rows if len(r) == len(colnames)]
            # 官方 dump 里个别行（如 users 的测试用户）少一列，补齐成 NULL 而不是丢掉
            for r in rows:
                if len(r) < len(colnames):
                    good.append(r + [None] * (len(colnames) - len(r)))
                elif len(r) > len(colnames):
                    print(f"  ! {table}: 某行多出 {len(r)-len(colnames)} 列，已截断")
                    good.append(r[:len(colnames)])
            con.executemany(f'INSERT OR REPLACE INTO "{table}" ({collist}) VALUES ({ph})', good)
            total += len(good)
            if len(good) != len(rows):
                print(f"  ! {table}: {len(rows)-len(good)} 行列数不符，已跳过")

    # 常用查询索引
    for table, cols in [
        ("files", ["collection_path"]),
        ("folders", ["collection_path"]),
        ("tags_lookup", ["files_id"]),
        ("sid_lengths", ["collection_path"]),
        ("composers", ["collection_path"]),
        ("players_pretty", ["raw_name"]),
        ("folders_map", ["collection_path"]),
        ("groups", ["folder"]),
    ]:
        have = {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}
        for c in cols:
            if c in have:
                try:
                    con.execute(f'CREATE INDEX IF NOT EXISTS "ix_{table}_{c}" ON "{table}"("{c}")')
                except sqlite3.Error:
                    pass

    con.commit()
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    print(f"rows={total} tables={len(tables)} -> {db_path} ({os.path.getsize(db_path)/1048576:.1f} MB)")
    for t in tables:
        c = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        print(f"   {t:22s} {c:7d}")
    con.close()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    convert(sys.argv[1], sys.argv[2])

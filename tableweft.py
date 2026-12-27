"""Inspect the structure of a closed SQLite snapshot without reading user rows."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def metadata_only(action, arg1, arg2, database, trigger):
    operations = ("table_list", "table_xinfo", "foreign_key_list", "index_list", "index_xinfo")
    if action == sqlite3.SQLITE_PRAGMA and arg1 in operations and database == "main":
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def describe(db, table):
    name = table["name"]
    # PRAGMA doesn't accept bound parameters. Quote the whole name as one SQL literal.
    def pragma(operation, identifier):
        quoted = identifier.replace("'", "''")
        return db.execute(f"PRAGMA main.{operation}('{quoted}')")

    fields = [
        dict(name=row["name"], type=row["type"], not_null=bool(row["notnull"]),
             pk=row["pk"], generated={2: "virtual", 3: "stored"}.get(row["hidden"]))
        for row in pragma("table_xinfo", name)
    ]
    indexes = []
    for index in pragma("index_list", name):
        keys = [
            dict(column=key["name"], descending=bool(key["desc"]), collation=key["coll"])
            for key in pragma("index_xinfo", index["name"]) if key["key"]
        ]
        indexes.append(dict(name=index["name"], unique=bool(index["unique"]),
                            origin=index["origin"], partial=bool(index["partial"]), keys=keys))
    links = {}
    for row in pragma("foreign_key_list", name):
        fk = links.setdefault(row["id"], dict(target=row["table"], pairs=[],
                                               on_delete=row["on_delete"], on_update=row["on_update"]))
        fk["pairs"].append(dict(source=row["from"], target=row["to"]))
    return dict(name=name, strict=bool(table["strict"]), without_rowid=bool(table["wr"]),
                fields=fields, indexes=indexes, foreign_keys=list(links.values()))


def canonical(identifier):
    # SQLite identifier comparison folds ASCII letters only.
    return identifier.translate(str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                                             "abcdefghijklmnopqrstuvwxyz"))


def resolve_relations(tables):
    lookup = {canonical(t["name"]): t for t in tables}
    for table in tables:
        sources = {canonical(f["name"]): f["name"] for f in table["fields"]}
        for fk in table["foreign_keys"]:
            target = lookup.get(canonical(fk["target"]))
            fk["resolved"] = False
            if target is None:
                continue
            fk["target"] = target["name"]
            columns = {canonical(f["name"]): f["name"] for f in target["fields"]}
            primary = sorted((f for f in target["fields"] if f["pk"]), key=lambda f: f["pk"])
            if all(p["target"] is None for p in fk["pairs"]) and len(primary) == len(fk["pairs"]):
                for pair, key in zip(fk["pairs"], primary):
                    pair["target"] = key["name"]
            for pair in fk["pairs"]:
                pair["source"] = sources.get(canonical(pair["source"]), pair["source"])
                if pair["target"] is not None:
                    pair["target"] = columns.get(canonical(pair["target"]), pair["target"])
            fk["resolved"] = all(p["target"] is not None and canonical(p["target"]) in columns
                                 for p in fk["pairs"])


def snapshot(path):
    if sqlite3.sqlite_version_info < (3, 37):
        raise ValueError("需要 SQLite 3.37 或更高版本")
    path = path.resolve(strict=True)
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("请输入非空的 SQLite 数据库文件")

    def check_snapshot():
        for suffix in ("-wal", "-journal"):
            sidecar = Path(str(path)+suffix)
            if sidecar.exists() and sidecar.stat().st_size:
                raise ValueError("存在非空 WAL 或回滚日志，请先导出独立的 SQLite 快照")
        stat = path.stat()
        return stat.st_ino, stat.st_size, stat.st_mtime_ns

    before = check_snapshot()
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True, timeout=3)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.set_authorizer(metadata_only)
        tables = [describe(db, row) for row in db.execute("PRAGMA main.table_list")
                  if row["type"] == "table" and not row["name"].lower().startswith("sqlite_")]
    if check_snapshot() != before:
        raise ValueError("读取过程中数据库发生了变化，请换用静态快照")
    tables.sort(key=lambda t: t["name"])
    resolve_relations(tables)
    return {"tables": tables,
            "unresolved": sum(not fk["resolved"] for t in tables for fk in t["foreign_keys"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--html", type=Path, help="create a new standalone diagram")
    parser.add_argument("--json", action="store_true", help="emit metadata as JSON")
    parser.add_argument("--check", action="store_true", help="return 1 for unresolved references")
    args = parser.parse_args()
    try:
        data = snapshot(args.database)
        payload = json.dumps(data, ensure_ascii=True)
        if args.html:
            template = Path(__file__).with_name("schema.html").read_text(encoding="utf-8")
            with args.html.open("x", encoding="utf-8") as out:
                out.write(template.replace("/*MODEL*/", payload.replace("<", r"\u003c")))
        if args.json:
            print(payload)
        else:
            for table in data["tables"]:
                print(repr(table["name"]), f"{len(table['fields'])} 字段",
                      f"{len(table['indexes'])} 索引", f"{len(table['foreign_keys'])} 外键")
            print(f"{len(data['tables'])} 张表，{data['unresolved']} 条引用无法定位")
        return int(args.check and data["unresolved"] > 0)
    except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
        print("Tableweft:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

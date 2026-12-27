from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from examples.repair import create
from tableweft import metadata_only, snapshot


class SchemaTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "维修 #1?.db"

    def sql(self, ddl):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(ddl)

    def cli(self, *args):
        return subprocess.run([sys.executable, "tableweft.py", self.path, *args],
                              capture_output=True, timeout=10)

    def test_example(self):
        create(self.path)
        before = self.path.read_bytes()
        result = snapshot(self.path)
        self.assertEqual(result["unresolved"], 0)
        tables = {t["name"]: t for t in result["tables"]}
        self.assertEqual(len(tables), 5)
        self.assertTrue(tables["parts_used"]["without_rowid"])
        idx = next(i for i in tables["repairs"]["indexes"] if i["partial"])
        self.assertEqual(idx["keys"][1]["column"], "opened_at")
        self.assertTrue(idx["keys"][1]["descending"])
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_columns_order_and_recursion(self):
        self.sql("""
            CREATE TABLE Parent (a TEXT, b TEXT, PRIMARY KEY(b, a)) WITHOUT ROWID;
            CREATE TABLE child (x TEXT, y TEXT, FOREIGN KEY (x,y) REFERENCES PARENT);
            CREATE TABLE node(id INT PRIMARY KEY, parent INT REFERENCES node(ID));
            CREATE VIEW ignored AS SELECT * FROM node;
        """)
        data = snapshot(self.path)
        tables = {t["name"]: t for t in data["tables"]}
        self.assertNotIn("ignored", tables)
        foreign = tables["child"]["foreign_keys"][0]
        self.assertEqual(foreign["target"], "Parent")
        self.assertEqual([p["target"] for p in foreign["pairs"]], ["b", "a"])
        self.assertEqual(tables["node"]["foreign_keys"][0]["pairs"][0]["target"], "id")
        self.assertEqual(data["unresolved"], 0)

    def test_generated_and_expression_index(self):
        self.sql("""
            CREATE TABLE item (value TEXT, size INTEGER AS (length(value)) STORED);
            CREATE INDEX lower_value ON item(lower(value));
        """)
        item = snapshot(self.path)["tables"][0]
        self.assertEqual(item["fields"][1]["generated"], "stored")
        self.assertIsNone(item["indexes"][0]["keys"][0]["column"])

    def test_read_denied(self):
        self.sql("CREATE TABLE t (x TEXT); INSERT INTO t VALUES ('excluded');")
        with closing(sqlite3.connect(self.path)) as db:
            db.set_authorizer(metadata_only)
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("SELECT x FROM t")
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("DELETE FROM t")
        self.assertNotIn(b"excluded", self.cli("--json").stdout)

    def test_escaping_and_excluded_defaults(self):
        self.sql("""CREATE TABLE "o'hare</script>" (x TEXT DEFAULT 'excluded');""")
        path = self.path.parent / "out.html"
        self.assertEqual(self.cli("--html", path).returncode, 0)
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("excluded", text)
        self.assertNotIn("o'hare</script>", text)
        self.assertIn(r"o'hare\u003c/script>", text)
        self.assertEqual(self.cli("--html", path).returncode, 2)

    def test_unresolved(self):
        self.sql("""
            CREATE TABLE a(id INTEGER PRIMARY KEY);
            CREATE TABLE b(t INTEGER REFERENCES a(other), f TEXT REFERENCES missing);
        """)
        self.assertEqual(snapshot(self.path)["unresolved"], 2)
        self.assertEqual(self.cli("--check").returncode, 1)

    def test_missing_corrupt_and_wal(self):
        self.assertEqual(self.cli().returncode, 2)
        self.assertFalse(self.path.exists())
        create(self.path)
        Path(str(self.path)+"-wal").write_bytes(b"nonempty")
        self.assertEqual(self.cli().returncode, 2)
        invalid = self.path.parent / "invalid"
        invalid.write_bytes(b"no database")
        with self.assertRaises(sqlite3.DatabaseError):
            snapshot(invalid)

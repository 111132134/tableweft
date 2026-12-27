"""Make an empty repair-shop database from fixed example DDL."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys


def create(path):
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE devices (
                device_id INTEGER PRIMARY KEY,
                serial_no TEXT UNIQUE NOT NULL,
                model TEXT NOT NULL,
                received_at TEXT
            );
            CREATE TABLE technicians (
                tech_id INTEGER PRIMARY KEY,
                display_name TEXT NOT NULL,
                station TEXT
            );
            CREATE TABLE repairs (
                ticket INTEGER PRIMARY KEY,
                device_id INTEGER NOT NULL REFERENCES devices,
                lead_id INTEGER REFERENCES technicians(tech_id),
                fault TEXT NOT NULL,
                opened_at TEXT NOT NULL,
                closed_at TEXT
            );
            CREATE INDEX open_tasks ON repairs(lead_id, opened_at DESC) WHERE closed_at IS NULL;
            CREATE INDEX by_device ON repairs(device_id);
            CREATE TABLE parts_used (
                ticket INTEGER REFERENCES repairs ON DELETE CASCADE,
                sku TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                cost_cents INTEGER,
                PRIMARY KEY(ticket, sku)
            ) WITHOUT ROWID;
            CREATE TABLE inspections (
                report_id INTEGER PRIMARY KEY,
                ticket INTEGER NOT NULL REFERENCES repairs ON DELETE CASCADE,
                passed INTEGER NOT NULL,
                checked_at TEXT NOT NULL
            );
        """)


if __name__ == "__main__":
    create(Path(sys.argv[1]))

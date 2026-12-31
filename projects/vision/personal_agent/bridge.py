"""Single worker, durable one-shot watches. Store only semantic targets and delivery metadata."""

import sqlite3
import time
import uuid


class Bridge:
    def __init__(self, path, clock=time.time):
        self.clock = clock
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          PRAGMA journal_mode=WAL;
          PRAGMA synchronous=FULL;
          CREATE TABLE IF NOT EXISTS watches (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, request TEXT NOT NULL,
            state TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL,
            event TEXT UNIQUE, animal TEXT, matched REAL, reminder TEXT, delivered REAL,
            UNIQUE(owner,request));
          CREATE UNIQUE INDEX IF NOT EXISTS one_open ON watches(owner)
            WHERE state IN ('active','paused','matched','pending');
          UPDATE watches SET state='paused' WHERE state='active';
        """)

        if "target" not in {r[1] for r in self.db.execute("PRAGMA table_info(watches)")}:
            with self.db:
                self.db.execute("ALTER TABLE watches ADD COLUMN target TEXT")
                self.db.execute("ALTER TABLE watches ADD COLUMN style TEXT DEFAULT 'voice'")

    def current(self, owner):
        with self.db:
            self.db.execute(
                """UPDATE watches SET state='expired' WHERE owner=? AND
                state IN ('active','paused','matched','pending') AND expires<=?""",
                (owner, self.clock()),
            )
        return self.db.execute(
            "SELECT * FROM watches WHERE owner=? ORDER BY rowid DESC LIMIT 1", (owner,)
        ).fetchone()

    def create(self, owner, request, target=None, style="voice"):
        row = self.current(owner)
        if row and row["state"] in ("active", "paused", "matched", "pending"):
            return row
        now = self.clock()
        with self.db:
            self.db.execute(
                """INSERT OR IGNORE INTO watches(id,owner,request,state,created,expires,target,style)
                VALUES (?,?,?,'active',?,?,?,?)""",
                (uuid.uuid4().hex, owner, request, now, now + 300, target, style),
            )
        return self.current(owner)

    def change(self, owner, task, action, value=None):
        row = self.current(owner)
        if not row or row["id"] != task:
            return False
        states = {
            "pause": ("active",),
            "resume": ("paused",),
            "match": ("active",),
            "remind": ("matched",),
            "ack": ("pending",),
            "cancel": ("active", "paused", "matched", "pending"),
        }
        if row["state"] not in states[action]:
            return False
        if action == "ack" and row["event"] != value:
            return False
        if action == "match" and value not in (("YES",) if row["target"] else ("CAT", "DOG")):
            return False
        if action == "remind" and not value:
            return False
        assignments = {
            "pause": ("state='paused'", ()),
            "resume": ("state='active'", ()),
            "cancel": ("state='cancelled'", ()),
            "match": ("state='matched',event=?,animal=?,matched=?", (uuid.uuid4().hex, value, self.clock())),
            "remind": ("state='pending',reminder=?", (value,)),
            "ack": ("state='delivered',delivered=?", (self.clock(),)),
        }
        sql, params = assignments[action]
        with self.db:
            return (
                self.db.execute(
                    "UPDATE watches SET " + sql + " WHERE owner=? AND id=? AND state=? AND expires>?",
                    (*params, owner, task, row["state"], self.clock()),
                ).rowcount
                == 1
            )

    def close(self):
        self.db.close()

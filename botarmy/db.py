"""SQLite storage. Small and file-based: data/botarmy.db.

* `docs` holds JSON documents grouped in collections (personas, targets, scenarios, plans,
  schedules, webhooks, settings).
* `runs` holds every test run with its config, status and summary.
* `events` holds the live event stream of each run (replayed to the frontend).
"""

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from botarmy import config


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


def now() -> float:
    return time.time()


class Store:
    def __init__(self, path: Path | str | None = None):
        self.path = str(path or config.DB_PATH)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS docs (
                    coll TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,
                    created_at REAL NOT NULL, updated_at REAL NOT NULL,
                    PRIMARY KEY (coll, id));
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT, status TEXT NOT NULL,
                    config TEXT NOT NULL, summary TEXT, error TEXT,
                    created_at REAL NOT NULL, started_at REAL, finished_at REAL);
                CREATE TABLE IF NOT EXISTS events (
                    run_id TEXT NOT NULL, seq INTEGER NOT NULL, ts REAL NOT NULL,
                    type TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (run_id, seq));
                CREATE INDEX IF NOT EXISTS runs_created ON runs(created_at);
                """
            )
            self._conn.commit()
        self._seq: dict[str, int] = {}

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---------- documents ----------
    def put(self, coll: str, doc_id: str, data: dict) -> dict:
        ts = now()
        with self._lock:
            self._conn.execute(
                "INSERT INTO docs (coll, id, data, created_at, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(coll, id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                (coll, doc_id, json.dumps(data), ts, ts),
            )
            self._conn.commit()
        return data

    def get(self, coll: str, doc_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT data FROM docs WHERE coll=? AND id=?", (coll, doc_id)).fetchone()
        return json.loads(row["data"]) if row else None

    def list(self, coll: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT data FROM docs WHERE coll=? ORDER BY created_at", (coll,)).fetchall()
        return [json.loads(r["data"]) for r in rows]

    def delete(self, coll: str, doc_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM docs WHERE coll=? AND id=?", (coll, doc_id))
            self._conn.commit()
        return cur.rowcount > 0

    def count(self, coll: str) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM docs WHERE coll=?", (coll,)).fetchone()[0]

    # ---------- settings ----------
    def settings(self) -> dict:
        stored = self.get("settings", "global") or {}
        return {**config.DEFAULT_SETTINGS, **stored}

    def update_settings(self, changes: dict) -> dict:
        current = self.get("settings", "global") or {}
        for key, value in changes.items():
            if key in config.DEFAULT_SETTINGS:
                current[key] = value
        self.put("settings", "global", current)
        return self.settings()

    # ---------- runs ----------
    def create_run(self, run_id: str, kind: str, name: str, cfg: dict) -> dict:
        with self._lock:
            self._conn.execute(
                "INSERT INTO runs (id, kind, name, status, config, created_at) VALUES (?,?,?,?,?,?)",
                (run_id, kind, name, "queued", json.dumps(cfg), now()),
            )
            self._conn.commit()
        return self.get_run(run_id)

    def update_run(self, run_id: str, **fields: Any) -> None:
        cols, vals = [], []
        for k, v in fields.items():
            cols.append(f"{k}=?")
            vals.append(json.dumps(v) if k in ("summary", "config") else v)
        with self._lock:
            self._conn.execute(f"UPDATE runs SET {', '.join(cols)} WHERE id=?", (*vals, run_id))
            self._conn.commit()

    def _run_row(self, row: sqlite3.Row, full: bool) -> dict:
        d = dict(row)
        cfg = json.loads(d["config"])
        d["target"] = cfg.get("url") or (cfg.get("endpoint") or {}).get("url") or (cfg.get("explore") or {}).get("url")
        d["config"] = cfg if full else None
        d["summary"] = json.loads(d["summary"]) if d.get("summary") else None
        if not full and d["summary"]:
            d["summary"] = d["summary"].get("headline")
        return d

    def get_run(self, run_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return self._run_row(row, full=True) if row else None

    def list_runs(self, kind: str | None = None, status: str | None = None, limit: int = 100) -> list[dict]:
        q, args = "SELECT * FROM runs WHERE 1=1", []
        if kind:
            q += " AND kind=?"
            args.append(kind)
        if status:
            q += " AND status=?"
            args.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        return [self._run_row(r, full=False) for r in rows]

    def delete_run(self, run_id: str) -> bool:
        with self._lock:
            self._conn.execute("DELETE FROM events WHERE run_id=?", (run_id,))
            cur = self._conn.execute("DELETE FROM runs WHERE id=?", (run_id,))
            self._conn.commit()
        self._seq.pop(run_id, None)
        return cur.rowcount > 0

    # ---------- events ----------
    def add_event(self, run_id: str, type_: str, data: dict) -> dict:
        with self._lock:
            if run_id not in self._seq:
                row = self._conn.execute("SELECT MAX(seq) FROM events WHERE run_id=?", (run_id,)).fetchone()
                self._seq[run_id] = row[0] or 0
            self._seq[run_id] += 1
            event = {"run_id": run_id, "seq": self._seq[run_id], "ts": now(), "type": type_, "data": data}
            self._conn.execute(
                "INSERT INTO events (run_id, seq, ts, type, data) VALUES (?,?,?,?,?)",
                (run_id, event["seq"], event["ts"], type_, json.dumps(data)),
            )
            self._conn.commit()
        return event

    def events(self, run_id: str, after: int = 0, limit: int = 5000, types: list[str] | None = None) -> list[dict]:
        q, args = "SELECT * FROM events WHERE run_id=? AND seq>?", [run_id, after]
        if types:
            q += f" AND type IN ({','.join('?' * len(types))})"
            args += types
        q += " ORDER BY seq LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

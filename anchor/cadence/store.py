"""SQLite persistence. One file, six tables, stdlib only.

Tables
    blocks     calendar events + agent-scheduled work blocks
    tasks      the recursive task graph (atoms are leaves <= 25 min)
    memos      prospective memory: trigger -> spoken payload
    proposals  agent actions awaiting approval (trust L0) or logged (L1)
    trust      per-playbook autonomy ladder
    nudgelog   every signal fired + ack latency (the passive energy sensor)
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS blocks (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'task',          -- meeting | task | leave | rest
    location TEXT, energy TEXT DEFAULT 'shallow', source TEXT DEFAULT 'agent'
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, parent TEXT, title TEXT NOT NULL,
    minutes INTEGER, context TEXT DEFAULT '@desk', energy TEXT DEFAULT 'shallow',
    first_motion TEXT, status TEXT DEFAULT 'open',   -- open | scheduled | done | dropped
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS memos (
    id TEXT PRIMARY KEY, trigger_kind TEXT NOT NULL,  -- time | home | desk | after_event
    trigger_value TEXT, payload TEXT NOT NULL,
    status TEXT DEFAULT 'armed', created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY, playbook TEXT NOT NULL, summary TEXT NOT NULL,
    action TEXT NOT NULL,                              -- JSON
    status TEXT DEFAULT 'pending',                     -- pending | approved | edited | rejected | auto
    created_at REAL NOT NULL, resolved_at REAL
);
CREATE TABLE IF NOT EXISTS trust (
    playbook TEXT PRIMARY KEY, level INTEGER DEFAULT 0, streak INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS nudgelog (
    id INTEGER PRIMARY KEY AUTOINCREMENT, signal TEXT NOT NULL, block_id TEXT,
    fired_at REAL NOT NULL, acked_at REAL
);
"""


class Store:
    def __init__(self, path: str | Path = "cadence.db") -> None:
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def _rows(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    # -- blocks ------------------------------------------------------------
    def upsert_block(self, b: dict[str, Any]) -> None:
        b.setdefault("id", uuid.uuid4().hex[:12])
        self._exec(
            """INSERT INTO blocks(id,title,start,end,kind,location,energy,source)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET title=excluded.title,start=excluded.start,
                 end=excluded.end,kind=excluded.kind,location=excluded.location,
                 energy=excluded.energy""",
            (b["id"], b["title"], b["start"], b["end"], b.get("kind", "task"),
             b.get("location"), b.get("energy", "shallow"), b.get("source", "agent")),
        )

    def blocks_between(self, start_iso: str, end_iso: str) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT * FROM blocks WHERE start < ? AND end > ? ORDER BY start",
            (end_iso, start_iso),
        )

    def shift_block(self, block_id: str, minutes: int) -> None:
        # NB: shift in Python, not SQLite — sqlite's datetime() converts
        # tz-aware ISO strings to UTC and drops the offset, corrupting both
        # the format contract and the wall-clock time.
        rows = self._rows("SELECT start, end FROM blocks WHERE id=?", (block_id,))
        if not rows:
            return
        delta = timedelta(minutes=minutes)
        start = (datetime.fromisoformat(rows[0]["start"]) + delta).isoformat()
        end = (datetime.fromisoformat(rows[0]["end"]) + delta).isoformat()
        self._exec("UPDATE blocks SET start=?, end=? WHERE id=?",
                   (start, end, block_id))

    # -- tasks --------------------------------------------------------------
    def add_task(self, t: dict[str, Any]) -> str:
        t.setdefault("id", uuid.uuid4().hex[:12])
        self._exec(
            """INSERT INTO tasks(id,parent,title,minutes,context,energy,first_motion,status,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (t["id"], t.get("parent"), t["title"], t.get("minutes"),
             t.get("context", "@desk"), t.get("energy", "shallow"),
             t.get("first_motion"), t.get("status", "open"), time.time()),
        )
        return t["id"]

    def open_atoms(self) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT * FROM tasks WHERE status='open' AND minutes IS NOT NULL ORDER BY updated_at"
        )

    def stale_tasks(self, days: int = 7) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT * FROM tasks WHERE status='open' AND updated_at < ?",
            (time.time() - days * 86400,),
        )

    def set_task_status(self, task_id: str, status: str) -> None:
        self._exec("UPDATE tasks SET status=?, updated_at=? WHERE id=?",
                   (status, time.time(), task_id))

    # -- memos ----------------------------------------------------------------
    def add_memo(self, kind: str, value: str | None, payload: str) -> str:
        mid = uuid.uuid4().hex[:12]
        self._exec(
            "INSERT INTO memos(id,trigger_kind,trigger_value,payload,created_at) VALUES(?,?,?,?,?)",
            (mid, kind, value, payload, time.time()),
        )
        return mid

    def armed_memos(self, kind: str | None = None) -> list[dict[str, Any]]:
        if kind:
            return self._rows("SELECT * FROM memos WHERE status='armed' AND trigger_kind=?", (kind,))
        return self._rows("SELECT * FROM memos WHERE status='armed'")

    def resolve_memo(self, memo_id: str) -> None:
        self._exec("UPDATE memos SET status='fired' WHERE id=?", (memo_id,))

    # -- proposals --------------------------------------------------------------
    def add_proposal(self, playbook: str, summary: str, action: dict[str, Any],
                     auto: bool = False) -> str:
        pid = uuid.uuid4().hex[:12]
        self._exec(
            "INSERT INTO proposals(id,playbook,summary,action,status,created_at,resolved_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (pid, playbook, summary, json.dumps(action),
             "auto" if auto else "pending", time.time(), time.time() if auto else None),
        )
        return pid

    def pending_proposals(self) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM proposals WHERE status='pending' ORDER BY created_at")

    def resolve_proposal(self, pid: str, status: str) -> dict[str, Any] | None:
        self._exec("UPDATE proposals SET status=?, resolved_at=? WHERE id=?",
                   (status, time.time(), pid))
        rows = self._rows("SELECT * FROM proposals WHERE id=?", (pid,))
        return rows[0] if rows else None

    def recent_auto_actions(self, hours: int = 24) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT * FROM proposals WHERE status IN ('auto','approved') AND resolved_at > ?",
            (time.time() - hours * 3600,),
        )

    # -- trust ----------------------------------------------------------------
    def trust_row(self, playbook: str) -> dict[str, Any]:
        self._exec("INSERT OR IGNORE INTO trust(playbook) VALUES(?)", (playbook,))
        return self._rows("SELECT * FROM trust WHERE playbook=?", (playbook,))[0]

    def set_trust(self, playbook: str, level: int, streak: int) -> None:
        self._exec("UPDATE trust SET level=?, streak=? WHERE playbook=?",
                   (level, streak, playbook))

    # -- nudge log --------------------------------------------------------------
    def log_nudge(self, signal: str, block_id: str | None = None) -> int:
        cur = self._exec("INSERT INTO nudgelog(signal,block_id,fired_at) VALUES(?,?,?)",
                         (signal, block_id, time.time()))
        return int(cur.lastrowid)

    def ack_nudge(self, nudge_id: int) -> None:
        self._exec("UPDATE nudgelog SET acked_at=? WHERE id=? AND acked_at IS NULL",
                   (time.time(), nudge_id))

    def ack_latencies_by_hour(self, days: int = 14) -> list[tuple[int, float]]:
        rows = self._rows(
            """SELECT CAST(strftime('%H', fired_at, 'unixepoch', 'localtime') AS INT) AS hr,
                      AVG(acked_at - fired_at) AS lat
               FROM nudgelog WHERE acked_at IS NOT NULL AND fired_at > ?
               GROUP BY hr""",
            (time.time() - days * 86400,),
        )
        return [(r["hr"], r["lat"]) for r in rows]

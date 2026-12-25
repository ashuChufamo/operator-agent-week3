"""Durable state (SQLite WAL, synchronous=FULL). Run state and long-term memory live here, never in a process."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY, envelope TEXT, response TEXT, state TEXT, virtual_now TEXT,
  expires_at TEXT, created REAL, memory_version INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY, run_id TEXT, kind TEXT, virtual_now TEXT, payload TEXT,
  biz_key TEXT, response TEXT, received REAL, source TEXT);
CREATE INDEX IF NOT EXISTS ev_biz ON events(run_id, biz_key);
CREATE TABLE IF NOT EXISTS jobs(job_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, key TEXT, kind TEXT, lead_id TEXT,
  payload TEXT, status TEXT, not_before TEXT, priority INTEGER, attempts INTEGER DEFAULT 0, lease_pid INTEGER,
  lease_until REAL, retry_at REAL DEFAULT 0, outcome TEXT, reason TEXT, evidence TEXT, last_served REAL DEFAULT 0,
  created_v TEXT, UNIQUE(run_id,key));
CREATE TABLE IF NOT EXISTS checkpoints(job_id INTEGER, step TEXT, value TEXT, pid INTEGER, at REAL, PRIMARY KEY(job_id,step));
CREATE TABLE IF NOT EXISTS actions(intent TEXT PRIMARY KEY, run_id TEXT, job_id INTEGER, agent TEXT, kind TEXT, lead_id TEXT,
  person_id TEXT, args TEXT, payload_hash TEXT, tier TEXT, rule TEXT, status TEXT, code TEXT, receipt TEXT, world_key TEXT,
  attempts INTEGER DEFAULT 0, reason TEXT, evidence TEXT, versions TEXT, created_v TEXT, updated REAL, pid INTEGER);
CREATE TABLE IF NOT EXISTS approvals(key TEXT PRIMARY KEY, run_id TEXT, lead_id TEXT, product_id TEXT, action TEXT,
  payload TEXT, payload_hash TEXT, world_id TEXT, status TEXT, rule TEXT, evidence TEXT, if_yes TEXT, if_no TEXT,
  versions TEXT, requested_v TEXT, decided_v TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS leads(run_id TEXT, lead_id TEXT, company TEXT, size INTEGER, stage TEXT, reason TEXT,
  product_id TEXT, facts TEXT DEFAULT '{}', PRIMARY KEY(run_id,lead_id));
CREATE TABLE IF NOT EXISTS people(run_id TEXT, person_id TEXT, lead_id TEXT, name TEXT, role TEXT, side TEXT,
  channel_id TEXT, channel_kind TEXT, opted_out TEXT, questions TEXT DEFAULT '[]', PRIMARY KEY(run_id,person_id));
CREATE TABLE IF NOT EXISTS consent(run_id TEXT, person_id TEXT, lead_id TEXT, scope TEXT, status TEXT, quote TEXT, source TEXT,
  at_v TEXT, authorised_by TEXT, PRIMARY KEY(run_id,person_id));
CREATE TABLE IF NOT EXISTS relay(message_id TEXT PRIMARY KEY, item TEXT, reply TEXT, state TEXT, deadline REAL, tries INTEGER DEFAULT 0, at REAL);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, lead_id TEXT, person_id TEXT,
  direction TEXT, subject TEXT, body TEXT, at_v TEXT, ref TEXT UNIQUE, versions TEXT, claims TEXT);
CREATE TABLE IF NOT EXISTS commitments(id TEXT PRIMARY KEY, run_id TEXT, lead_id TEXT, person_id TEXT, type TEXT, terms TEXT,
  source TEXT, agent TEXT, due_v TEXT, status TEXT, closure TEXT, related TEXT, evidence TEXT, created_v TEXT,
  version INTEGER, superseded_by TEXT);
CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, scope TEXT, subject TEXT, key TEXT,
  value TEXT, source TEXT, at_v TEXT, version INTEGER, superseded_by INTEGER, forgotten TEXT);
CREATE TABLE IF NOT EXISTS registry_versions(run_id TEXT, kind TEXT, id TEXT, version INTEGER, effective_v TEXT, data TEXT,
  source TEXT, PRIMARY KEY(run_id,kind,id,version));
CREATE TABLE IF NOT EXISTS traces(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at REAL, at_v TEXT, job_id INTEGER,
  trigger TEXT, agent TEXT, step TEXT, lead_id TEXT, context TEXT, model TEXT, cost_usd REAL, tier TEXT, rule TEXT,
  action TEXT, reason TEXT, outcome TEXT, pid INTEGER);
CREATE TABLE IF NOT EXISTS llm_calls(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, job_id INTEGER, event_id TEXT,
  agent TEXT, lead_id TEXT, stage TEXT, provider TEXT, model TEXT, attempt INTEGER, verdict TEXT, finish TEXT,
  in_tokens INTEGER, out_tokens INTEGER, cached_tokens INTEGER, est_context TEXT, max_output INTEGER, cost_usd REAL,
  cost_basis TEXT, at REAL, at_v TEXT, ms REAL);
CREATE TABLE IF NOT EXISTS stops(stop_id TEXT PRIMARY KEY, run_id TEXT, response TEXT, at REAL);
CREATE TABLE IF NOT EXISTS forecasts(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, name TEXT, predicted REAL,
  actual REAL, basis TEXT, made_v TEXT, scored_v TEXT, change TEXT, UNIQUE(run_id,name));
CREATE TABLE IF NOT EXISTS webhook_ids(id TEXT PRIMARY KEY, at REAL, response TEXT);
"""


def j(o: Any) -> str:
    return json.dumps(o, sort_keys=True, ensure_ascii=False, default=str)


def digest(*parts: Any) -> str:
    return hashlib.sha256("\x1f".join(p if isinstance(p, str) else j(p) for p in parts).encode()).hexdigest()[:24]


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.con.executescript(SCHEMA)
        if "detail" not in {r["name"] for r in self.all("PRAGMA table_info(llm_calls)")}:
            self.x("ALTER TABLE llm_calls ADD COLUMN detail TEXT")

    @property
    def con(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=20, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=FULL")
            self._local.c = c
            self._local.depth = 0
        return c

    @contextmanager
    def tx(self):
        """Re-entrant IMMEDIATE transaction: claims and state changes are atomic across processes."""
        c = self.con
        if self._local.depth == 0:
            c.execute("BEGIN IMMEDIATE")
        self._local.depth += 1
        try:
            yield c
        except BaseException:
            self._local.depth -= 1
            if self._local.depth == 0:
                c.execute("ROLLBACK")
            raise
        self._local.depth -= 1
        if self._local.depth == 0:
            c.execute("COMMIT")

    def x(self, sql: str, *a: Any) -> sqlite3.Cursor:
        return self.con.execute(sql, a)

    def one(self, sql: str, *a: Any) -> sqlite3.Row | None:
        return self.con.execute(sql, a).fetchone()

    def all(self, sql: str, *a: Any) -> list[sqlite3.Row]:
        return self.con.execute(sql, a).fetchall()

    # -- memory: every entry has scope, source, time, version and supersession --
    def remember(self, run: str, scope: str, subject: str, key: str, value: Any, source: str, at_v: str) -> int:
        v = value if isinstance(value, str) else j(value)
        with self.tx():
            cur = self.one("SELECT id,value,version FROM memory WHERE run_id=? AND scope=? AND subject=? AND key=? "
                           "AND superseded_by IS NULL AND forgotten IS NULL", run, scope, subject, key)
            if cur and cur["value"] == v:
                return cur["id"]
            n = self.x("INSERT INTO memory(run_id,scope,subject,key,value,source,at_v,version) VALUES(?,?,?,?,?,?,?,?)",
                       run, scope, subject, key, v, source, at_v, (cur["version"] + 1) if cur else 1).lastrowid
            if cur:
                self.x("UPDATE memory SET superseded_by=? WHERE id=?", n, cur["id"])
            self.x("UPDATE runs SET memory_version=memory_version+1 WHERE run_id=?", run)
            return n

    def recall(self, run: str, scope: str, subject: str) -> list[sqlite3.Row]:
        return self.all("SELECT * FROM memory WHERE run_id=? AND scope=? AND subject=? AND superseded_by IS NULL "
                        "AND forgotten IS NULL ORDER BY id", run, scope, subject)

    def forget(self, run: str, scope: str, subject: str, why: str, key: str | None = None) -> int:
        """Erase values (all versions) but keep a tombstone that says what was forgotten and why."""
        q, a = "run_id=? AND scope=? AND subject=? AND forgotten IS NULL", [run, scope, subject]
        if key:
            q, a = q + " AND key=?", a + [key]
        with self.tx():
            n = self.x(f"UPDATE memory SET value='', forgotten=? WHERE {q}", why, *a).rowcount
            self.x("UPDATE runs SET memory_version=memory_version+1 WHERE run_id=?", run)
            return n

    # -- durable steps --
    def step_get(self, job: int, step: str) -> Any:
        r = self.one("SELECT value FROM checkpoints WHERE job_id=? AND step=?", job, step)
        return json.loads(r["value"]) if r else None

    def step_put(self, job: int, step: str, value: Any, pid: int) -> None:
        self.x("INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?,?)", job, step, j(value), pid, time.time())

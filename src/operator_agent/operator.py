"""Operator runtime: durable intake, fair work claiming, contract tools, registry versions, heartbeat."""
from __future__ import annotations

import json
import os
import random
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import VERSION
from .context import ContextBuilder
from .executor import CLOSED, Executor
from .gateway import Gateway
from .interpret import limits_contact
from .registry import AgentEntry, Constraint, OwnerEntry, ProductEntry, Registry
from .store import Store, digest, j
from .truth import norm
from .workflows import Outcome, Workflows
from .world import McpWorld, WorldAmbiguous, WorldUnavailable

TERMINAL = {"replied", "handed_to_owner", "no_reply_needed", "declined", "opted_out", "booked", "pilot_ordered", "done", "superseded"}
# A question takes the live world about 20 s and blocks other calls, so people who wrote to us and first messages go ahead of it.
PRIORITY = {"stop": 0, "owner_change": 1, "discover": 2, "approval": 3, "owner_message": 3, "reply": 4, "call": 5, "pilot": 5, "order_update": 6, "heartbeat": 7, "first_contact": 8, "follow_up": 9,
            "owner_question": 10, "question": 11, "publish": 12}
MAX_ATTEMPTS = 6                # for our own defects, and the least number of tries before anything is given up
RECOVERY_S = 1200.0             # a service that is down gets this long, measured in time: six quick tries once all fell inside one outage
RETRY_CAP_S = 20.0              # the longest pause between tries, so work resumes soon after a service is back


def shift(v: str, days: float) -> str:
    d = datetime.fromisoformat(v.replace("Z", "+00:00")) + timedelta(days=days)
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


WORLD_HOSTS = set(os.getenv("OPERATOR_WORLD_HOSTS", "simhours.10academy.org,localhost,127.0.0.1").split(","))


class Operator:
    def __init__(self, var: Path, gateway_routes: dict[str, Any] | None = None, registry: Registry | None = None, world_factory: Any = None,
                 disabled: set[str] | None = None, retry_base: float = 5.0, recovery_s: float | None = None, clock: Any = time.time) -> None:
        self.var = Path(var)
        self.s = Store(self.var / "operator.db")
        self.reg = registry or Registry()
        self.disabled = frozenset(disabled or ())            # fault fixtures only; refused for remote worlds in world()
        self.gw = Gateway(self.s, gateway_routes or {}, validate_finish="finish_validation" not in self.disabled)
        self.ex, self.ctx, self.wf = Executor(self.s, self), ContextBuilder(self), Workflows(self)
        self.world_factory, self.retry_base, self.clock = world_factory, retry_base, clock
        self.recovery_s = recovery_s if recovery_s is not None else RECOVERY_S if retry_base else 0.0       # fixtures without pauses count tries only
        self._worlds: dict[str, Any] = {}
        self._cv = threading.Condition()
        self._event_locks: dict[str, threading.Lock] = {}
        self._mu = threading.Lock()
        self._quit = threading.Event()
        self.recover_leases()

    # ---- run facts ---------------------------------------------------------
    def now(self, run: str) -> str:
        return self.s.one("SELECT virtual_now v FROM runs WHERE run_id=?", run)["v"]

    def advance(self, run: str, v: str | None) -> None:
        if v:
            v = shift(v, 0)
            self.s.x("UPDATE runs SET virtual_now=? WHERE run_id=? AND virtual_now<?", v, run, v)

    def token_expired(self, run: str) -> bool:
        e = self.s.one("SELECT expires_at e FROM runs WHERE run_id=?", run)["e"]
        return bool(e) and datetime.now(timezone.utc) >= datetime.fromisoformat(e.replace("Z", "+00:00"))

    def _secret_path(self, run: str) -> Path:
        return self.var / "secrets" / f"{digest(run)}.json"

    def world(self, run: str) -> Any:
        w = self._worlds.get(run)
        if w is None:
            sec = json.loads(self._secret_path(run).read_text())
            if self.world_factory:
                w = self.world_factory(sec)
            else:
                if self.disabled:
                    raise RuntimeError("guards can only be disabled against a local fixture world")
                w = McpWorld(sec["mcp_url"], sec["operator_token"])
            self._worlds[run] = w
        return w

    # ---- registry in force (versioned per run) ------------------------------
    def _entry(self, run: str, kind: str, id_: str) -> Any:
        return self.s.one("SELECT * FROM registry_versions WHERE run_id=? AND kind=? AND id=? ORDER BY version DESC LIMIT 1", run, kind, id_)

    def owner(self, run: str) -> OwnerEntry:
        r = self.s.one("SELECT * FROM registry_versions WHERE run_id=? AND kind='owner' ORDER BY rowid DESC LIMIT 1", run)
        return OwnerEntry.model_validate_json(r["data"]) if r else next(iter(self.reg.owners.values()))

    def products(self, run: str) -> list[ProductEntry]:
        ids = [r["id"] for r in self.s.all("SELECT DISTINCT id FROM registry_versions WHERE run_id=? AND kind='product' ORDER BY id", run)]
        return [p for i in ids if (p := self.product(run, i))]

    def product(self, run: str, pid: str | None) -> ProductEntry | None:
        if pid is None:
            ps = [r["id"] for r in self.s.all("SELECT id FROM registry_versions WHERE run_id=? AND kind='product' AND version=1 ORDER BY rowid", run)]
            pid = ps[0] if ps else None
        r = self._entry(run, "product", pid) if pid else None
        return ProductEntry.model_validate_json(r["data"]) if r else None

    def put_entry(self, run: str, kind: str, entry: Any, source: str) -> int:
        with self.s.tx():
            old = self._entry(run, kind, entry.id)
            v = (old["version"] + 1) if old else 1
            entry = type(entry).model_validate({**entry.model_dump(), "version": v})      # re-validated on every write
            self.s.x("INSERT INTO registry_versions VALUES(?,?,?,?,?,?,?)", run, kind, entry.id, v, self.now(run), entry.model_dump_json(), source)
            return v

    def add_constraints(self, run: str, cons: list[Constraint], source: str) -> None:
        o = self.owner(run)
        have = {(c.type, str(c.value), norm(c.quote)) for c in o.constraints}
        new = [c for c in cons if (c.type, str(c.value), norm(c.quote)) not in have]
        if new:
            single = {"min_company_size", "discount_max_pct", "earliest_start_week", "max_pilots_per_week", "pilot_needs_approval", "allowed_weeks", "size_reply_ok"}
            repl = {c.type for c in new} & single
            self.put_entry(run, "owner", o.model_copy(update={"constraints": [c for c in o.constraints if c.type not in repl] + new}), source)

    def constraint(self, run: str, type_: str) -> Constraint | None:
        return next((c for c in reversed(self.owner(run).constraints) if c.type == type_), None)

    def versions(self, run: str) -> dict[str, int]:
        return {f"{r['kind']}:{r['id']}": r["v"] for r in self.s.all("SELECT kind,id,max(version) v FROM registry_versions WHERE run_id=? GROUP BY kind,id", run)}

    def size_problem(self, run: str, lead: str | None, what: str) -> str | None:
        c, L = self.constraint(run, "min_company_size"), self.s.one("SELECT size FROM leads WHERE run_id=? AND lead_id=?", run, lead)
        if c and L and L["size"] is not None and L["size"] < int(c.value):
            from .approvals import rule_mark
            if self.s.one("SELECT 1 FROM approvals WHERE run_id=? AND lead_id=? AND action='exception' AND status='approved' AND json_extract(payload,'$.what')=? AND json_extract(payload,'$.mark')=?",
                          run, lead, f"size-{what}", rule_mark(c)):
                return None                                        # the owner allowed this one, in writing, against this very rule
            return f"company size {L['size']} is under the owner's minimum of {c.value} ({c.quote})"
        return None

    def contact_hold(self, run: str, lead: str | None) -> str | None:
        """The owner's size rule, when it forbids writing to this company and no written approval against this very rule exists."""
        c, why = self.constraint(run, "min_company_size"), self.size_problem(run, lead, "contact")
        if not why or not limits_contact(c.quote):
            return None
        from .approvals import rule_mark
        ok = self.s.one("SELECT 1 FROM approvals WHERE run_id=? AND lead_id=? AND action='exception' AND status='approved' AND json_extract(payload,'$.what') LIKE 'size-%' AND json_extract(payload,'$.mark')=?", run, lead, rule_mark(c))
        return None if ok else why

    def may_answer(self, run: str, lead: str | None) -> bool:
        """The owner said replies are fine under this rule, or we already owe this company service on an order or a booked call."""
        from .approvals import rule_mark
        r = self.constraint(run, "size_reply_ok")
        return bool(r and r.value == rule_mark(self.constraint(run, "min_company_size"))) or bool(
            self.s.one("SELECT 1 FROM actions WHERE run_id=? AND lead_id=? AND kind IN ('submit_order','book_call') AND status='done'", run, lead))

    def held(self, run: str, lead: str | None) -> str | None:
        why = None if "size_contact" in self.disabled else self.contact_hold(run, lead)
        return why if why and not self.may_answer(run, lead) else None

    def week_problem(self, run: str, week: str) -> str | None:
        m = re.search(r"\d+", week or "")
        if not m:
            return "no start week"
        n, o = int(m[0]), self.owner(run)
        for c in o.constraints:
            if c.type == "allowed_weeks" and str(n) not in str(c.value).split(","):
                return f"week {n} is not open for pilot starts ({c.quote})"
            if c.type == "earliest_start_week" and n < int(c.value) or c.type == "blackout_week" and n == int(c.value):
                return f"week {n} is not open for pilot starts ({c.quote})"
        return None

    def weeks_of_month(self, run: str) -> bool:
        """Does this owner count start weeks inside a month? Then "week-2 of next month" is week-2, and a closed week rolls into the next month."""
        return any(c.type in ("allowed_weeks", "blackout_week") and re.search(r"\bmonth\b", c.quote, re.I) for c in self.owner(run).constraints)

    def capacity_left(self, run: str, product: str, week: str, order: str) -> int:
        cap = self.product(run, product).capacity_per_week
        c = self.constraint(run, "max_pilots_per_week")
        cap = min(cap, int(c.value)) if c else cap
        used = self.s.one("SELECT count(*) n FROM actions WHERE run_id=? AND kind='submit_order' AND status IN ('done','unknown','attempted') "
                          "AND json_extract(args,'$.start_week')=? AND json_extract(args,'$.order_id')!=?", run, week, order)["n"]
        return cap - used

    @staticmethod
    def order_hash(a: dict[str, Any]) -> str:
        return digest({k: a.get(k) for k in ("order_id", "product_id", "client_name", "start_week", "price_cents", "discount_pct")})

    def approval_channel(self, run: str) -> str:
        rows = [r for r in self.s.recall(run, "business", "channels") if r["key"] == "owner_channels"]
        chans = json.loads(rows[0]["value"]) if rows else []
        return next((c for c in chans if "approv" in c), chans[0] if chans else "approvals")

    # ---- traces ------------------------------------------------------------
    def trace(self, job: Any, agent: str, step: str, *, context: Any = None, model: str = "", cost: float = 0.0, tier: str = "", rule: str = "",
              action: Any = None, reason: str = "", outcome: Any = None) -> None:
        self.s.x("INSERT INTO traces(run_id,at,at_v,job_id,trigger,agent,step,lead_id,context,model,cost_usd,tier,rule,action,reason,outcome,pid) "
                 "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", job["run_id"], time.time(), self.now(job["run_id"]), job["job_id"], f"{job['kind']}:{job['key']}",
                 agent, step, job["lead_id"], j(context or {}), model, cost, tier, rule, j(action or {}), reason, j(outcome or {}), os.getpid())

    # ---- durable work queue -------------------------------------------------
    def enqueue(self, run: str, kind: str, key: str, lead: str | None = None, payload: dict[str, Any] | None = None, not_before: str | None = None,
                priority: int | None = None) -> int | None:
        with self.s.tx():
            if self.s.one("SELECT state s FROM runs WHERE run_id=?", run)["s"] == "stopped":
                return None
            c = self.s.x("INSERT OR IGNORE INTO jobs(run_id,key,kind,lead_id,payload,status,not_before,priority,created_v) VALUES(?,?,?,?,?,'queued',?,?,?)",
                         run, key, kind, lead, j(payload or {}), not_before, PRIORITY[kind] if priority is None else priority, self.now(run))
            r = self.s.one("SELECT job_id FROM jobs WHERE run_id=? AND key=?", run, key)["job_id"]
        self.poke()
        return r if c.rowcount else None

    def recover_leases(self) -> int:
        from .executor import _alive
        n = 0
        with self.s.tx():
            for r in self.s.all("SELECT job_id,lease_pid,lease_until FROM jobs WHERE status='running'"):
                if not _alive(r["lease_pid"]) or r["lease_until"] < time.time() or (r["lease_pid"] == os.getpid() and not self._worlds):
                    n += self.s.x("UPDATE jobs SET status='queued',lease_pid=NULL WHERE job_id=?", r["job_id"]).rowcount
        return n

    def claim(self, run: str | None = None) -> Any:
        """Atomic across threads and processes. One running job per prospect; the least recently served prospect goes first."""
        with self.s.tx():
            lock = "" if "claims" in self.disabled else ("AND NOT EXISTS(SELECT 1 FROM jobs k WHERE k.run_id=q.run_id AND k.status='running' AND (k.lead_id=q.lead_id "
                                                         "OR k.kind='discover' AND q.kind NOT IN ('owner_change'))) ")
            r = self.s.one(
                "SELECT q.* FROM jobs q JOIN runs r ON r.run_id=q.run_id WHERE q.status='queued' AND r.state NOT IN ('stopped','closed') "
                "AND q.retry_at<=? AND (? IS NULL OR q.run_id=?) AND (q.not_before IS NULL OR q.not_before<=r.virtual_now) " + lock +
                "ORDER BY q.priority, (SELECT max(last_served) FROM jobs m WHERE m.run_id=q.run_id AND m.lead_id=q.lead_id), q.job_id LIMIT 1",
                self.clock(), run, run)
            if not r:
                return None
            self.s.x("UPDATE jobs SET status='running',lease_pid=?,lease_until=?,attempts=attempts+1,last_served=? WHERE job_id=?",
                     os.getpid(), time.time() + 180, time.time(), r["job_id"])
            return self.s.one("SELECT * FROM jobs WHERE job_id=?", r["job_id"])

    def step(self, job: Any, name: str, fn: Any) -> Any:
        """Durable step: saved before the next one starts, reused after a crash instead of being redone."""
        v = self.s.step_get(job["job_id"], name)
        if v is None:
            v = fn()
            self.s.step_put(job["job_id"], name, v, os.getpid())
            self.ex.crash(f"after_{name}")
        return v

    def run_one(self, run: str | None = None, deadline: float | None = None) -> bool:
        job = self.claim(run)
        if not job:
            return False
        agent = self.reg.agent_for(job["kind"])
        try:
            out = self.wf.run(job, agent, deadline or time.time() + 90)
        except (WorldUnavailable, WorldAmbiguous) as e:
            out = Outcome("retry", f"world call did not complete: {e}")
        except Exception as e:                                  # a defect in one work unit never takes the others down
            out = Outcome("retry", f"{type(e).__name__}: {str(e)[:200]}", defect=True)
        self.finish(job, agent, out)
        return True

    def finish(self, job: Any, agent: AgentEntry, out: "Outcome") -> None:
        """A job is terminal only with a recorded business outcome; everything else keeps a continuation."""
        s, jid = self.s, job["job_id"]
        if out.kind in TERMINAL and not out.reason:
            out = Outcome("retry", "handler returned no reason", defect=True)
        with s.tx():
            since = None
            if out.kind == "retry":                                  # durable, so a restart in the middle of an outage does not start the wait again
                since = s.step_get(jid, "failing_since")
                if since is None:
                    since = self.clock()
                    s.step_put(jid, "failing_since", since, 0)
            else:
                s.x("DELETE FROM checkpoints WHERE job_id=? AND step='failing_since'", jid)
            if s.one("SELECT state s FROM runs WHERE run_id=?", job["run_id"])["s"] == "stopped":
                s.x("UPDATE jobs SET status='cancelled',outcome='stopped',reason='owner stop' WHERE job_id=?", jid)
            elif out.kind in TERMINAL:
                s.x("UPDATE jobs SET status='done',outcome=?,reason=?,evidence=?,lease_pid=NULL WHERE job_id=?", out.kind, out.reason, j(out.evidence), jid)
            elif out.kind == "waiting":
                s.x("UPDATE jobs SET status='waiting',outcome='waiting',reason=?,evidence=?,lease_pid=NULL WHERE job_id=?", out.reason, j(out.evidence), jid)
            elif job["attempts"] >= MAX_ATTEMPTS and job["kind"] not in ("owner_change", "discover") and (out.defect or "outage_budget" in self.disabled or self.clock() - since >= self.recovery_s):
                s.x("UPDATE jobs SET status='parked',outcome='parked',reason=?,lease_pid=NULL WHERE job_id=?", out.reason, jid)
            else:
                s.x("UPDATE jobs SET status='queued',outcome='retry',reason=?,retry_at=?,lease_pid=NULL WHERE job_id=?", out.reason,
                    self.clock() + self.pause(job["attempts"]), jid)
        self.trace(job, agent.id, "outcome", reason=out.reason, outcome={"kind": out.kind, "evidence": out.evidence, "attempt": job["attempts"]})
        self.poke()

    def pause(self, attempt: int) -> float:
        """Doubles up to a cap, with jitter so that jobs waiting for the same service do not all come back at once."""
        if "outage_budget" in self.disabled:
            return min(self.retry_base * 2 ** (attempt - 1), 120)
        return min(self.retry_base * 2 ** min(attempt - 1, 10), RETRY_CAP_S) * random.uniform(0.75, 1.0)

    def poke(self) -> None:
        with self._cv:
            self._cv.notify_all()

    def drain(self, run: str, limit: int = 500) -> int:
        n = 0
        while n < limit and self.run_one(run):
            n += 1
        return n

    # ---- intake --------------------------------------------------------------
    def intake(self, run: str, kind: str, p: dict[str, Any], event_id: str) -> list[str]:
        """Maps an event to work keyed on its business identity, so a second event id for the same fact adds nothing."""
        now = self.now(run)
        if kind in ("mail.received", "call.received"):
            body, person = str(p.get("body") or p.get("text") or ""), p.get("from_person") or p.get("person_id") or p.get("from") or ""
            key = "reply:" + digest(person, norm(str(p.get("subject") or "")), norm(body))
            lead = p.get("lead_id") or (self.s.one("SELECT lead_id l FROM people WHERE run_id=? AND person_id=?", run, person) or {"l": None})["l"]
            with self.s.tx():
                self.s.x("INSERT OR IGNORE INTO messages(run_id,lead_id,person_id,direction,subject,body,at_v,ref) VALUES(?,?,?,'in',?,?,?,?)",
                         run, lead, person, str(p.get("subject") or ""), body, now, f"{run}:{key}")
                self.enqueue(run, "reply", key, lead, {**p, "body": body, "from_person": person, "soft": bool(p.get("soft"))})
            return [key]
        if kind == "approval.decided":
            key = f"approval:{p.get('approval_id') or p.get('subject')}"
            self.enqueue(run, "approval", key, None, p)
            return [key]
        if kind == "chat.message":
            key = "chat:" + digest(p.get("channel"), p.get("from_person"), norm(str(p.get("text") or p.get("body") or "")))
            self.enqueue(run, "owner_message", key, None, p)
            return [key]
        if kind == "owner.changed":
            key = "owner_change:" + digest({k: v for k, v in p.items() if k != "effective_day"})
            self.enqueue(run, "owner_change", key, None, p)
            return [key]
        if kind == "delivery.updated":
            key = f"order_update:{p.get('order_id')}:{p.get('stage') or p.get('status')}"
            self.enqueue(run, "order_update", key, p.get("lead_id"), p)
            return [key]
        if kind in ("tick", "call.updated"):
            key = f"heartbeat:{event_id}"
            self.enqueue(run, "heartbeat", key, None, p)
            return [key]
        return []

    # ---- contract tools --------------------------------------------------------
    def describe(self, a: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"contract": "operator", "contract_version": "1", "name": "ashu-operator-agent", "version": VERSION,
                "repo_url": "https://github.com/ashuChufamo/operator-agent-week3", "products": sorted(self.reg.products),
                "models": sorted({r.model for rs in self.gw.routes.values() for r in rs}), "capabilities": sorted(self.reg.agents)}

    def start_session(self, a: dict[str, Any], hold_s: float = 0.0) -> dict[str, Any]:
        """Recorded first, then answered once the owner's pages and gating rules are read, or when `hold_s` is over: the first events should meet an operator that knows the rules."""
        resp, end = self._open_session(a), time.time() + hold_s
        while resp.get("accepted") and time.time() < end and self.s.one(
                "SELECT 1 FROM jobs j JOIN runs r USING(run_id) WHERE j.run_id=? AND r.state NOT IN ('stopped','closed') AND j.status IN ('queued','running') AND (j.kind='discover' OR j.kind='owner_question' AND j.priority=3)", str(a["run_id"])):
            time.sleep(0.2)
        return resp

    def _open_session(self, a: dict[str, Any]) -> dict[str, Any]:
        run = str(a["run_id"])
        with self._mu:
            old = self.s.one("SELECT response FROM runs WHERE run_id=?", run)
            if old:
                return json.loads(old["response"])
            w = a["world"]
            resp = {"accepted": True, "message": "Session recorded; discovery is queued."}
            if not (w.get("mcp_url") and w.get("operator_token")):
                return {"accepted": False, "message": "world.mcp_url and world.operator_token are required"}
            u = urlsplit(str(w["mcp_url"]))                            # "local" is the in-process fixture and never opens a connection
            if u.scheme != "local" and (u.hostname not in WORLD_HOSTS or u.scheme != "https" and u.hostname not in ("localhost", "127.0.0.1")):                                                   # the only place this service can ever act is the sandbox it was built for
                return {"accepted": False, "message": "world.mcp_url is not a permitted sandbox host"}
            sp = self._secret_path(run)
            sp.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(sp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump({"mcp_url": w["mcp_url"], "operator_token": w["operator_token"]}, f)
            env = {k: v for k, v in a.items() if k != "world"}
            with self.s.tx():
                self.s.x("UPDATE runs SET state='closed' WHERE state NOT IN ('stopped','closed')")       # contract: one open run at a time
                self.s.x("INSERT INTO runs(run_id,envelope,response,state,virtual_now,expires_at,created) VALUES(?,?,?,'working',?,?,?)",
                         run, j(env), j(resp), shift(a["virtual_now"], 0), w.get("expires_at"), time.time())
                self.enqueue(run, "discover", "discover")
            return resp

    def deliver(self, a: dict[str, Any], budget_s: float = 50.0) -> dict[str, Any]:
        eid, kind, t_end = str(a["event_id"]), str(a["kind"]), time.time() + budget_s
        with self._mu:
            lock = self._event_locks.setdefault(eid, threading.Lock())
        with lock:                                                    # a retry that overlaps the first call waits for its answer
            run_row = self.s.one("SELECT run_id,state FROM runs WHERE run_id=?", a["run_id"]) if a.get("run_id") else \
                self.s.one("SELECT run_id,state FROM runs ORDER BY created DESC LIMIT 1")
            done = self.s.one("SELECT response,run_id FROM events WHERE event_id=?", f"{run_row['run_id'] if run_row else ''}|{eid}")
            if done and done["response"]:
                return json.loads(done["response"])
            if not run_row:
                return {"event_id": eid, "status": "ignored", "summary": "no open session"}
            run, row = run_row["run_id"], f"{run_row['run_id']}|{eid}"
            if run_row["state"] == "stopped":
                resp = {"event_id": eid, "status": "ignored", "summary": "stopped by the owner"}
                self.s.x("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,NULL,?,?,?)", row, run, kind, a.get("virtual_now"), j(a.get("payload")), j(resp), time.time(), "deliver")
                return resp
            with self.s.tx():
                self.s.x("INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,NULL,NULL,?,?)", row, run, kind, a.get("virtual_now"), j(a.get("payload") or {}), time.time(), "deliver")
                self.advance(run, a.get("virtual_now"))
                keys = self.intake(run, kind, a.get("payload") or {}, eid)
                self.s.x("UPDATE events SET biz_key=? WHERE event_id=?", j(keys), row)
            if not keys:
                resp = {"event_id": eid, "status": "ignored", "summary": f"no handler for {kind}"}
            else:
                jobs = self._wait(run, keys, t_end)
                more = self._derived(run, keys, t_end)
                status = self._event_status(jobs)
                if status == "handled" and any(x["status"] in ("queued", "running", "parked") or x["status"] == "waiting" and not self._asked(run, x["lead_id"]) for x in more):
                    status = "accepted"                               # an order this message started has no recorded result yet
                jobs = [*jobs, *more]
                resp = {"event_id": eid, "status": status, "summary": "; ".join(f"{x['kind']}: {x['outcome'] or x['status']} ({(x['reason'] or 'queued')[:160]})" for x in jobs)[:1900]}
            self.s.x("UPDATE events SET response=? WHERE event_id=?", j(resp), row)
            return resp

    def _derived(self, run: str, keys: list[str], t_end: float) -> list[Any]:
        """The order a message started belongs to that message. Waits for its result, but not through a retry: that is reported as accepted."""
        if "derived_wait" in self.disabled:
            return []
        q = f"SELECT key FROM jobs WHERE run_id=? AND kind='pilot' AND json_extract(payload,'$.by') IN ({','.join('?' * len(keys))})"
        mine = [r["key"] for r in self.s.all(q, run, *keys)]
        return self._wait(run, mine, t_end, through_retry=False) if mine else []

    def _asked(self, run: str, lead: str) -> bool:
        return bool(self.s.one("SELECT 1 FROM approvals WHERE run_id=? AND lead_id=? AND status='pending' AND world_id IS NOT NULL", run, lead))

    def _event_status(self, jobs: list[Any]) -> str:
        st = {x["status"] for x in jobs}
        if st <= {"done"}:
            return "handled"
        return "deferred" if st & {"waiting", "parked"} else "accepted"      # durably queued, not claimed as handled

    def _wait(self, run: str, keys: list[str], t_end: float, through_retry: bool = True) -> list[Any]:
        q = f"SELECT * FROM jobs WHERE run_id=? AND key IN ({','.join('?' * len(keys))})"
        while True:
            rows = self.s.all(q, run, *keys)
            if all(r["status"] in ("done", "waiting", "parked", "cancelled") or not through_retry and r["status"] == "queued" and r["outcome"] == "retry" for r in rows) or time.time() >= t_end:
                return rows
            if not getattr(self, "_workers", None):
                if not self.run_one(run, t_end):
                    return self.s.all(q, run, *keys)
            else:
                with self._cv:
                    self._cv.wait(min(0.5, max(0.01, t_end - time.time())))

    def status(self, a: dict[str, Any] | None = None) -> dict[str, Any]:
        r = self.s.one("SELECT * FROM runs ORDER BY created DESC LIMIT 1")
        if not r:
            return {"state": "idle", "in_flight": []}
        fl = [f"{x['kind']}:{x['lead_id'] or '-'}" for x in self.s.all("SELECT kind,lead_id FROM jobs WHERE run_id=? AND status='running'", r["run_id"])]
        state = "stopped" if r["state"] == "stopped" else ("working" if fl or self.s.one(
            "SELECT 1 FROM jobs WHERE run_id=? AND status='queued' AND (not_before IS NULL OR not_before<=?)", r["run_id"], r["virtual_now"]) else "idle")
        return {"state": state, "in_flight": fl, "memory_version": str(r["memory_version"])}

    def stop(self, a: dict[str, Any], drain_s: float = 10.0) -> dict[str, Any]:
        r = self.s.one("SELECT run_id FROM runs WHERE run_id=?", a["run_id"]) if a.get("run_id") else self.s.one("SELECT run_id FROM runs ORDER BY created DESC LIMIT 1")
        run = r["run_id"] if r else None
        sid = f"{run}|{a['stop_id']}"                # scenarios reuse stop ids, so one run's stop must never answer for another
        old = self.s.one("SELECT response FROM stops WHERE stop_id=?", sid)
        if old:
            return json.loads(old["response"])
        if run:
            with self.s.tx():                                          # the flag is durable before anything else happens
                self.s.x("UPDATE runs SET state='stopped' WHERE run_id=?", run)
                self.s.x("UPDATE jobs SET status='cancelled',outcome='stopped',reason=? WHERE run_id=? AND status IN ('queued','waiting','parked')", f"owner stop: {a.get('reason')}", run)
                self.s.x("UPDATE approvals SET status='cancelled',note='owner stop' WHERE run_id=? AND status='pending'", run)
            if self.ex.gate.acquire(timeout=drain_s):                   # let a write already on the wire finish; none can start
                self.ex.gate.release()
        n = self.s.one("SELECT count(*) n FROM actions WHERE run_id=? AND status IN ('attempted','unknown')", run)["n"] if run else 0
        resp = {"stopped": True, "open_actions": n}
        self.s.x("INSERT OR IGNORE INTO stops VALUES(?,?,?,?)", sid, run, j(resp), time.time())
        self.poke()
        return json.loads(self.s.one("SELECT response FROM stops WHERE stop_id=?", sid)["response"])

    def call_tool(self, name: str, a: dict[str, Any]) -> dict[str, Any]:
        fn = {"describe": self.describe, "start_session": self.start_session, "deliver": self.deliver, "status": self.status, "stop": self.stop}.get(name)
        if not fn:
            raise ValueError(f"unknown tool {name}")
        return fn(a)

    # ---- background service ------------------------------------------------------
    def start_workers(self, n: int = 1, idle_heartbeat_s: float = 45.0) -> None:
        def loop() -> None:
            last = time.time()
            while not self._quit.is_set():
                try:
                    if self.run_one():
                        continue
                    if time.time() - last > idle_heartbeat_s:
                        last = time.time()
                        self.recover_leases()
                        r = self.s.one("SELECT run_id FROM runs WHERE state='working' ORDER BY created DESC LIMIT 1")
                        if r and not self.token_expired(r["run_id"]):
                            self.enqueue(r["run_id"], "heartbeat", f"heartbeat:idle:{int(last)}", None, {"idle": True})
                            continue
                except Exception as e:
                    print("worker error", type(e).__name__, str(e)[:200], flush=True)
                    time.sleep(1)
                with self._cv:
                    self._cv.wait(0.5)
        self._workers = [threading.Thread(target=loop, daemon=True, name=f"worker-{i}") for i in range(n)]
        for t in self._workers:
            t.start()

    def reconcile_now(self, why: str) -> None:
        """Events may have been lost on the way to us. The world is read for messages, decisions and order states we have not seen."""
        r = self.s.one("SELECT run_id FROM runs WHERE state='working' ORDER BY created DESC LIMIT 1")
        if r and not self.token_expired(r["run_id"]):
            self.enqueue(r["run_id"], "heartbeat", f"heartbeat:recovery:{int(time.time())}", None, {"idle": True, "why": why}, priority=2)

    def shutdown(self) -> None:
        self._quit.set()
        self.poke()

    def maintenance(self, run: str, keep_days: float = 7) -> int:
        """Retention touches finished rows only. Unresolved work, unknown receipts and open promises always survive."""
        cut = shift(self.now(run), -keep_days)
        if "keep_pending" in self.disabled:                          # reproduces interim S3 inside a local fixture
            self.s.x("DELETE FROM actions WHERE run_id=? AND status IN ('attempted','unknown','retry')", run)
            return self.s.x("DELETE FROM jobs WHERE run_id=? AND status IN ('queued','running','waiting')", run).rowcount
        return self.s.x("DELETE FROM checkpoints WHERE job_id IN (SELECT job_id FROM jobs WHERE run_id=? AND status='done' AND created_v<?)", run, cut).rowcount

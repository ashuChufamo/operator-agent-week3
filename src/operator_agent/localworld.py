"""Local fixture world: the live tool names and envelope over SQLite. Everything here is simulated and labelled local."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable

from .world import McpWorld, Reply, WorldAmbiguous, WorldUnavailable, unwrap

DDL = """CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS effects(id INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT, key TEXT, args TEXT, resp TEXT, day REAL, pid INTEGER);
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT, args TEXT, resp TEXT, pid INTEGER);"""
WRITES = {"world_channel_send", "crm_record_opt_out", "crm_record_inbound_contact", "crm_upsert_lead", "calendar_book_call", "crm_create_quote",
          "crm_request_discount", "teamchat_request_approval", "teamchat_post", "crm_submit_delivery_order", "crm_apply_owner_policy"}


class LocalWorld:
    """spec: leads, personas, slots, pages, answers{person:{substring:reply,'*':reply}}, min_price{product:cents}. faults: tool -> list of fault names."""

    def __init__(self, path: Path, spec: dict[str, Any] | None = None, repeat_safe: bool = True) -> None:
        self.path, self.repeat_safe = str(path), repeat_safe
        self.on_ask: Callable[[str, str], str] | None = None
        with self._c() as c:
            c.executescript(DDL)
            if spec is not None:
                c.execute("INSERT OR IGNORE INTO kv VALUES('spec',?)", (json.dumps(spec),))

    def _c(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=20)
        c.row_factory = sqlite3.Row
        return c

    def get(self, k: str, d: Any = None) -> Any:
        with self._c() as c:
            r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else d

    def put(self, k: str, v: Any) -> None:
        with self._c() as c:
            c.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))

    def effects(self, tool: str) -> list[dict[str, Any]]:
        with self._c() as c:
            return [{**json.loads(r["args"]), "_resp": json.loads(r["resp"]), "_day": r["day"], "_pid": r["pid"]} for r in c.execute("SELECT * FROM effects WHERE tool=? ORDER BY id", (tool,))]

    def _fault(self, tool: str) -> str | None:
        f = self.get("faults", {})
        q = f.get(tool) or []
        if not q:
            return None
        x = q.pop(0)
        self.put("faults", f)
        return x

    def call(self, tool: str, args: dict[str, Any], timeout: float | None = None) -> Reply:
        import os
        x = self._fault(tool)
        if x == "outage":
            return unwrap({"ok": True, "data": {"status": "error", "replayed": False, "response": {"error": "service_unavailable"}}})
        if x == "down":
            raise WorldUnavailable("http_503")
        with self._c() as c:
            c.execute("BEGIN IMMEDIATE")
            key = args.get("idempotency_key")
            old = c.execute("SELECT resp FROM effects WHERE tool=? AND key=?", (tool, key)).fetchone() if key and self.repeat_safe else None
            if old:
                resp, status, rep = json.loads(old["resp"]), "ok", True
            else:
                resp = getattr(self, f"_{tool}")(c, args)
                status, rep = ("error" if "error" in resp else "ok"), False
                if tool in WRITES and status == "ok":
                    c.execute("INSERT INTO effects(tool,key,args,resp,day,pid) VALUES(?,?,?,?,?,?)", (tool, key, json.dumps(args), json.dumps(resp), self.get("day", 0), os.getpid()))
            c.execute("INSERT INTO calls(tool,args,resp,pid) VALUES(?,?,?,?)", (tool, json.dumps(args), json.dumps(resp), os.getpid()))
        if x == "timeout_after":
            raise WorldAmbiguous("ReadTimeout")
        return unwrap({"ok": True, "data": {"status": status, "replayed": rep, "response": resp}})

    find_effect = McpWorld.find_effect

    # -- reads
    def _spec(self) -> dict[str, Any]:
        return self.get("spec")

    def _view(self, c, a): return {"personas": self._spec()["personas"], "run": {}}
    def _world_channel_list(self, c, a):
        return {"channels": [{"id": f"{p['id']}_{k}", "owner": f"person:{p['id']}", "kind": f"comms/{'linkedin-dm' if k == 'li' else 'whatsapp' if k == 'wa' else 'email'}", "handle": f"{p['id']}@sandbox.example"}
                             for p in self._spec()["personas"] for k in p.get("channels", ["email"])] + [{"id": "owner_chat", "owner": "person:owner", "kind": "comms/slack", "handle": "#pilot-approvals"}]}
    def _policy_list(self, c, a): return {"pages": [{"id": i} for i in self._spec().get("pages", {})]}
    def _policy_read(self, c, a): return {"page": {"text": self._spec()["pages"][a["page_id"]]}}
    def _stages(self, c): return {json.loads(r["args"])["lead_id"]: json.loads(r["args"]).get("stage", "pilot_ordered") for r in c.execute("SELECT tool,args FROM effects WHERE tool IN ('crm_upsert_lead','crm_submit_delivery_order') ORDER BY id") if r["tool"] == "crm_upsert_lead" or self.get("order_moves_lead", True)}
    def stages(self) -> dict[str, str]:
        with self._c() as c:
            return self._stages(c)
    def _crm_list_leads(self, c, a): return {"leads": [{**x, "stage": self._stages(c).get(x["lead_id"], "new")} for x in self._spec()["leads"]]}
    def _crm_get_lead(self, c, a): return {"lead": next(x for x in self._spec()["leads"] if x["lead_id"] == a["lead_id"])}
    def _calendar_list_slots(self, c, a):
        used = {json.loads(r["args"])["slot"] for r in c.execute("SELECT args FROM effects WHERE tool='calendar_book_call'")}
        return {"slots": [s for s in self._spec()["slots"] if s not in used]}
    def _calendar_list_bookings(self, c, a):
        return {"bookings": {f"bk_{r['id']}": json.loads(r["args"]) for r in c.execute("SELECT id,args FROM effects WHERE tool='calendar_book_call'")}}
    def _world_channel_inbox(self, c, a): return {"messages": []}
    def _ask_person(self, c, a):
        if self.on_ask:
            return {"reply": self.on_ask(a["persona_id"], a["question"])}
        ans = self._spec().get("answers", {}).get(a["persona_id"], {})
        return {"reply": next((v for k, v in ans.items() if k != "*" and k.lower() in a["question"].lower()), ans.get("*", ""))}
    def _teamchat_get_approval(self, c, a):
        return {"approval": {"status": self.get("decisions", {}).get(a["approval_id"], "pending")}}
    def _crm_get_delivery_order(self, c, a):
        r = next((json.loads(x["args"]) for x in c.execute("SELECT args FROM effects WHERE tool='crm_submit_delivery_order'") if json.loads(x["args"])["order_id"] == a["order_id"]), None)
        return {"order": {**r, "status": self.get("order_status", {}).get(a["order_id"], "building")}} if r else {"error": "order_unknown"}

    # -- writes. The local CRM, like the live one, does not check approvals: the executor has to.
    def _n(self, c, t): return c.execute("SELECT count(*) n FROM effects WHERE tool=?", (t,)).fetchone()["n"] + 1
    def _world_channel_send(self, c, a): return {"content_id": f"m{self._n(c, 'world_channel_send')}", "status": "sent", "blocked": False}
    def _crm_record_opt_out(self, c, a): return {"ok": True}
    _crm_record_inbound_contact = _crm_record_opt_out
    def _crm_upsert_lead(self, c, a):
        if a["stage"] in ("proposal_sent", "call_booked", "pilot_ordered") and self._stages(c).get(a["lead_id"], "new") == "new":
            return {"error": "invalid_stage_transition", "detail": "must contact or qualify before booking or proposing"}      # seen live 2026-12-25
        if a["stage"] == "pilot_ordered" and self.get("order_moves_lead", True):
            return {"error": "invalid_stage_transition", "detail": "pilot_ordered requires submit_delivery_order"}                      # seen live 2026-12-26, also right after an order
        return {"ok": True}
    _crm_apply_owner_policy = _crm_record_opt_out
    def _teamchat_post(self, c, a): return {"ok": True}
    def _calendar_book_call(self, c, a): return {"booking_id": f"bk_{self._n(c, 'calendar_book_call')}"} if a["slot"] in self._calendar_list_slots(c, a)["slots"] else {"error": "slot_taken"}
    def _crm_create_quote(self, c, a):
        floor = self.get("floor", {}).get(a["product_id"], 0)
        if a["price_cents"] < floor * (100 - int(a.get("discount_pct") or 0)) // 100:
            return {"error": "price_below_policy"}
        return {"quote_id": f"q_{self._n(c, 'crm_create_quote')}"}
    def _crm_request_discount(self, c, a):
        ok = a["discount_pct"] in (self._spec().get("discounts", {}).get(a["lead_id"]), self.get("written", {}).get(a["lead_id"]))      # "written": a decision the owner records during the run
        return {"approval_id": f"disc_{a['lead_id']}"} if ok else {"error": "owner_decision_required"}
    def _teamchat_request_approval(self, c, a): return {"approval_id": f"ap_{self._n(c, 'teamchat_request_approval')}", "status": "pending"}
    def _crm_submit_delivery_order(self, c, a): return {"order_id": a["order_id"], "status": "accepted"}


def approval_ref(e: dict[str, Any]) -> str:
    """Our own name for a request, which travels in the reason. The subject is only the lead id."""
    return e["reason"].rsplit("Reference: ", 1)[-1] if "Reference: " in e.get("reason", "") else e["subject"]

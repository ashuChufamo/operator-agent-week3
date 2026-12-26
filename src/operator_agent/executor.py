"""The only path from an agent to the world: authorisation, policy, exactly-once intent, audit."""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from .policy import ACTIONS, Facts, Decision, days_between, decide, post_hash
from .registry import AgentEntry, ProductEntry
from .store import Store, digest, j
from .truth import check_text
from .world import WorldAmbiguous, WorldUnavailable

CLOSED = ("declined", "opted_out", "closed_lost")
TRANSIENT = ("service_unavailable", "unavailable", "outage", "rate_limited", "timeout", "temporarily_unavailable", "try_again")

# Writes that set a value in the CRM: which object they set it on, and which fields carry the business meaning.
# A reason or a note explains a value and is not one, so a new wording alone is not a change.
STATE: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "set_stage": (("lead_id",), ("stage",)),
    "record_inbound": (("lead_id", "person_id"), ()),
    "record_opt_out": (("person_id",), ()),
    "create_quote": (("lead_id", "product_id"), ("price_cents", "discount_pct", "approval_id")),
    "apply_policy": ((), ("min_price_cents", "min_free_company_size")),
}


@dataclass
class Result:
    status: str              # done | waiting | blocked | retry | failed
    code: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    intent: str = ""
    duplicate: bool = False

    @property
    def ok(self) -> bool:
        return self.status == "done"


class CrashPoint(BaseException):
    """Raised by local fixtures to simulate a process death at an exact boundary."""


class Executor:
    def __init__(self, store: Store, op: Any) -> None:
        self.s, self.op = store, op
        self.gate = threading.RLock()       # held for every world write; stop() takes it to drain
        self.crash_at: str | None = os.environ.get("OPERATOR_CRASH_AT")

    def crash(self, point: str) -> None:
        if self.crash_at == point:
            if os.environ.get("OPERATOR_CRASH_HARD"):
                os._exit(137)
            raise CrashPoint(point)

    # ---- facts -------------------------------------------------------------
    def facts(self, run: str, kind: str, lead: str | None, person: str | None, args: dict[str, Any]) -> Facts:
        s, op, f, spec = self.s, self.op, Facts(), ACTIONS[kind]
        r = s.one("SELECT * FROM runs WHERE run_id=?", run)
        f.stopped, f.expired = r["state"] == "stopped", op.token_expired(run)
        owner = op.owner(run)
        f.allowed_channels, f.max_unanswered, f.min_days = owner.allowed_channels, owner.max_messages_without_reply, owner.min_days_between_messages
        L = s.one("SELECT * FROM leads WHERE run_id=? AND lead_id=?", run, lead) if lead else None
        if spec.contact:
            p = s.one("SELECT * FROM people WHERE run_id=? AND person_id=?", run, person)
            f.person_known = bool(p and p["side"] == "prospect" and p["lead_id"] == lead and p["channel_id"])
            if "consent" not in op.disabled:
                f.opted_out = bool(p and p["opted_out"]) or bool(s.one("SELECT 1 FROM consent WHERE run_id=? AND person_id=?", run, person))
                f.company_blocked = bool(s.one("SELECT 1 FROM people WHERE run_id=? AND lead_id=? AND opted_out IS NOT NULL", run, lead))
            f.channel_kind = p["channel_kind"] if p else None
            for c in owner.constraints:
                v = str(c.value or "").lower()
                if c.type == "no_contact" and v and p and (v in p["name"].lower() or (L and v in L["company"].lower())):
                    f.do_not_contact = f"owner says no contact: {c.quote}"
            if "size_contact" not in op.disabled:
                f.contact_hold = op.contact_hold(run, lead)
                f.may_answer = bool(f.contact_hold) and op.may_answer(run, lead)
            last_in = s.one("SELECT max(id) i FROM messages WHERE run_id=? AND lead_id=? AND direction='in'", run, lead)["i"] or 0
            outs = s.all("SELECT at_v FROM messages WHERE run_id=? AND lead_id=? AND direction='out' AND id>? ORDER BY id", run, lead, last_in)
            f.unanswered_sends = len(outs)
            f.days_since_last = days_between(outs[-1]["at_v"], r["virtual_now"]) if outs else None
            if L and L["stage"] in CLOSED:
                f.lead_closed = True
                closed = s.one("SELECT max(updated) u FROM actions WHERE run_id=? AND lead_id=? AND kind='set_stage' AND status='done'", run, lead)["u"] or 0
                got = s.one("SELECT max(received) u FROM events WHERE run_id=? AND kind='mail.received' AND json_extract(payload,'$.lead_id')=?", run, lead)["u"] or 0
                f.wrote_since_close = got > closed
        if kind == "publish_post":
            pub = owner.publishing
            n = s.one("SELECT count(*) n FROM actions WHERE run_id=? AND kind='publish_post' AND (status='done' OR status IN ('unknown','attempted') AND intent!=?)", run, digest(run, f"post:{run}:1"))["n"]
            f.post_problem = "the owner entry allows no publishing" if not pub else "the post limit is reached" if n >= pub.max_posts else \
                "the post costs more than the owner allows" if args["cost_cents"] > pub.max_cost_cents else "a post needs evidence" if not args.get("claims") else \
                "that channel is not ours" if s.one("SELECT 1 FROM people WHERE run_id=? AND channel_id=?", run, args["channel_id"]) else None
            f.post_approved = bool(s.one("SELECT 1 FROM approvals WHERE run_id=? AND key=? AND action='publication' AND status='approved' AND world_id IS NOT NULL AND payload_hash=?", run, args.get("approval_key", ""), post_hash(args)))
        prod: ProductEntry | None = op.product(run, args.get("product_id") or (L["product_id"] if L else None))
        if "text" in args:
            allowed = set()
            if prod:
                allowed = {prod.price.pilot_cents} | ({prod.price.full_cents} if prod.price.full_cents else set())
            if args.get("approved_cents") and self._approved_amount(run, lead, args["approved_cents"]):
                allowed.add(args["approved_cents"])
            others = [x["company"] for x in s.all("SELECT company FROM leads WHERE run_id=? AND lead_id!=?", run, lead or "")]
            if L:
                others = [o for o in others if o.lower() not in L["company"].lower()]
            pct = {float(prod.price.approved_discount_pct)} if prod and prod.price.approved_discount_pct else set()
            if "live_price" in op.disabled:
                allowed |= set(args.get("cached_cents") or [])
            f.text_problems = check_text(args["text"], prod, args.get("claims") or [], allowed, pct, others if spec.contact else [])
        if "price_cents" in args or kind == "request_approval":
            f.product_live = bool(prod and prod.status == "live")
            f.price_cents = args.get("price_cents", args.get("amount"))
            f.list_cents = prod.price.pilot_cents if prod else None
            if "live_price" in op.disabled and args.get("cached_cents"):
                f.list_cents = args["cached_cents"][0]
            f.approved_discount = prod.price.approved_discount_pct if prod else 0
            disc = int(args.get("discount_pct") or 0)
            if disc and (args.get("discount_approval") or args.get("approval_id")) and s.one(
                    "SELECT 1 FROM approvals WHERE run_id=? AND lead_id=? AND action='discount' AND status='approved' AND world_id=? "
                    "AND json_extract(payload,'$.discount_pct')=? AND json_extract(payload,'$.product_id')=?",
                    run, lead, args.get("discount_approval") or args["approval_id"], disc, args.get("product_id")):
                f.approved_discount = max(f.approved_discount, disc)
        if kind in ("submit_order", "book_call", "request_approval"):
            f.size_problem = op.size_problem(run, lead, "pilot" if kind != "book_call" else "call")
        if kind == "submit_order":
            f.week_problem = op.week_problem(run, args["start_week"])
            f.capacity_left = op.capacity_left(run, args["product_id"], args["start_week"], args["order_id"])
            ap = s.one("SELECT * FROM approvals WHERE run_id=? AND key=?", run, args.get("approval_key", ""))
            f.approved_payload = bool(ap and ap["status"] == "approved" and ap["payload_hash"] == op.order_hash(args)
                                      and (ap["world_id"] or not op.wf.needs_approval(run, args["price_cents"])[0]))      # a standing yes holds only while the rule does
        return f

    def _approved_amount(self, run: str, lead: str | None, cents: int) -> bool:
        return any((__import__("json").loads(a["payload"]).get("price_cents")) == cents for a in self.s.all(
            "SELECT payload FROM approvals WHERE run_id=? AND lead_id=? AND status='approved'", run, lead))

    # ---- business state ----------------------------------------------------
    def _standing(self, run: str, kind: str, lead: str | None, person: str | None, args: dict[str, Any]) -> tuple[str, Any]:
        """Compares the wanted value with what the CRM last confirmed, whoever wrote it.
        'same': nothing would change. 'open': the same change is already on its way and its outcome is unknown. 'new': a real change."""
        if kind not in STATE or "semantic_state" in self.op.disabled:
            return "new", None
        on, fields = STATE[kind]
        load = __import__("json").loads

        def view(r: Any) -> tuple[Any, Any]:
            a = {**load(r["args"]), "lead_id": r["lead_id"], "person_id": r["person_id"]}
            return tuple(a.get(k) for k in on), tuple(a.get(k) or None for k in fields)

        want = view({"kind": kind, "args": j(args), "lead_id": lead, "person_id": person})
        for r in self.s.all("SELECT * FROM actions WHERE run_id=? AND kind=? AND status IN ('done','attempted','unknown','retry') ORDER BY updated DESC, rowid DESC", run, kind):
            obj, value = view(r)
            if obj != want[0]:
                continue
            if r["status"] == "done":
                return ("same" if value == want[1] else "new"), r
            if value == want[1]:
                return "open", r                                  # finish that one with its own key; a second key could write twice
            if r["status"] != "retry":
                return "new", None                                # another value may or may not have landed: what the CRM holds is unknown, so write
        return "new", None

    # ---- the boundary ------------------------------------------------------
    def act(self, job: Any, agent: AgentEntry, kind: str, *, lead: str | None = None, person: str | None = None,
            args: dict[str, Any], intent: str, reason: str, evidence: list[str] | None = None,
            commitments: list[dict[str, Any]] | None = None) -> Result:
        run, now = job["run_id"], self.op.now(job["run_id"])
        key = digest(run, intent)
        if kind not in agent.tools:                                     # capability does not exist for this agent
            return self._refuse(job, agent, kind, lead, person, args, key, Decision("never", "R8", f"{agent.id} has no tool {kind}"), reason)
        if job["lead_id"] and lead != job["lead_id"]:                   # work unit is bound to one prospect
            return self._refuse(job, agent, kind, lead, person, args, key, Decision("never", "R8", "action targets another prospect"), reason)
        if {"to", "channel_id", "attendees", "recipient"} & set(args) and kind != "publish_post":  # recipients come from state, never from a proposal
            return self._refuse(job, agent, kind, lead, person, args, key, Decision("never", "R8", "recipient override"), reason)
        if ACTIONS[kind].tool == "teamchat_request_approval" and "lead_subject" not in self.op.disabled and not (
                lead and self.s.one("SELECT 1 FROM leads WHERE run_id=? AND lead_id=?", run, lead)):      # the owner channel decides on CRM leads only
            return self._refuse(job, agent, kind, lead, person, args, key, Decision("never", "R8", "an approval request needs a CRM lead"), reason)
        with self.gate:
            with self.s.tx():
                old = self.s.one("SELECT * FROM actions WHERE intent=?", key)
                if old and old["status"] == "done":
                    return Result("done", "duplicate", __import__("json").loads(old["receipt"] or "{}"), key, duplicate=True)
                how, prev = self._standing(run, kind, lead, person, args)
                if how == "open" and prev["intent"] != key:
                    old, key, args = prev, prev["intent"], __import__("json").loads(prev["args"])
                if old and old["status"] == "attempted" and old["pid"] != os.getpid() and _alive(old["pid"]) and time.time() - old["updated"] < 90:
                    return Result("retry", "claimed_elsewhere", intent=key)
                f = self.facts(run, kind, lead, person, args)
                d = decide(kind, agent.tools[kind], args, f)
                if d.tier in ("never", "wait"):
                    if not (old and old["status"] in ("attempted", "unknown")):
                        return self._refuse(job, agent, kind, lead, person, args, key, d, reason)
                    if f.stopped or f.expired:
                        return Result("blocked", d.why, intent=key)
                if how == "same":
                    if kind == "set_stage":
                        self.s.x("UPDATE leads SET stage=?,reason=? WHERE run_id=? AND lead_id=?", args["stage"], args["reason"], run, lead)
                    self.op.trace(job, agent.id, "action", tier=d.tier, rule=d.rule, action={"kind": kind, "person": person, "args": args, "intent": key},
                                  reason=reason, outcome={"status": "done", "code": "unchanged", "stands_since": prev["intent"]})
                    return Result("done", "unchanged", __import__("json").loads(prev["receipt"] or "{}"), prev["intent"], duplicate=True)
                attempts = (old["attempts"] if old else 0) + 1
                wk = f"op-{key}"
                if old and old["code"] == "rekey":
                    wk = f"op-{key}-{attempts}"
                elif old and old["world_key"]:
                    wk = old["world_key"]
                self.s.x("INSERT OR REPLACE INTO actions(intent,run_id,job_id,agent,kind,lead_id,person_id,args,payload_hash,tier,rule,"
                         "status,code,receipt,world_key,attempts,reason,evidence,versions,created_v,updated,pid) "
                         "VALUES(?,?,?,?,?,?,?,?,?,?,?,'attempted','',NULL,?,?,?,?,?,?,?,?)",
                         key, run, job["job_id"], agent.id, kind, lead, person, j(args), digest(args), d.tier, d.rule, wk, attempts,
                         reason, j(evidence or []), j(self.op.versions(run)), now, time.time(), os.getpid())
                for c in commitments or []:                              # same transaction as the outbound intent
                    self.s.x("INSERT OR IGNORE INTO commitments VALUES(?,?,?,?,?,?,?,?,?,'intended',?,?,?,?,1,NULL)",
                             digest(key, c["type"]), run, lead, person, c["type"], c["terms"], c.get("source", key), agent.id,
                             c.get("due_v"), c.get("closure", ""), c.get("related", ""), "", now)
            self.crash("before_send")
            prior = old if old and old["status"] in ("attempted", "unknown") else None
            res = self._perform(run, kind, lead, person, args, wk, prior)
            self.crash("after_send")
            return self._settle(job, agent, kind, lead, person, args, key, d, res, reason, evidence)

    def _look(self, w: Any, kind: str, lead: str | None, person: str | None, args: dict[str, Any]) -> dict[str, Any] | None:
        """{} = certainly absent, a record = it happened, None = cannot tell now."""
        try:
            return w.find_effect(ACTIONS[kind].tool, {"lead_id": lead, "person": person, **args})
        except (WorldAmbiguous, WorldUnavailable):
            return None

    def _perform(self, run: str, kind: str, lead: str | None, person: str | None, args: dict[str, Any], wk: str, prior: Any) -> Result:
        w = self.op.world(run)
        if prior and not w.repeat_safe:                                  # no key support: read before any retry
            seen = self._look(w, kind, lead, person, args)
            if seen is None:
                return Result("failed", "outcome_unknown_not_retried")
            if seen:
                return Result("done", "reconciled", seen)
        elif prior and prior["status"] in ("unknown", "attempted") and "look_first" not in self.op.disabled:      # its answer was lost: an order or a booking is looked up before it is sent again
            seen = self._look(w, kind, lead, person, args)
            if seen:
                return Result("done", "reconciled", seen)
        try:
            rep = w.call(ACTIONS[kind].tool, self._wire(run, kind, lead, person, args, wk))
        except WorldAmbiguous as e:                                       # may have landed: same key on the next try
            return Result("retry", "unknown", {"error": str(e)})
        except WorldUnavailable as e:
            return Result("retry", "unavailable", {"error": str(e)})
        if rep.ok:
            if rep.data.get("blocked"):
                return Result("failed", str(rep.data.get("safety_violation") or "blocked_by_world"), rep.data)
            return Result("done", "replayed" if rep.replayed else "", rep.data)
        if rep.code in TRANSIENT:
            return Result("retry", "rekey" if rep.replayed else "unavailable", rep.data)
        return Result("failed", rep.code, rep.data)

    def _wire(self, run: str, kind: str, lead: str | None, person: str | None, a: dict[str, Any], wk: str) -> dict[str, Any]:
        """Builds the exact world arguments. Recipients and channels are looked up here and nowhere else."""
        p = self.s.one("SELECT * FROM people WHERE run_id=? AND person_id=?", run, person) if person else None
        t = ACTIONS[kind].tool
        if kind == "publish_post":
            return {"channel_id": a["channel_id"], "format": "text", "payload": {"text": a["text"]}, "idempotency_key": wk, "evidence_refs": a["claims"][:32], "boost_cents": 0}
        if t == "world_channel_send":
            return {"channel_id": p["channel_id"], "to": person, "payload": {"subject": a["subject"], "text": a["text"]},
                    "idempotency_key": wk, "evidence_refs": [c for c in a.get("claims", [])][:32]}
        if t == "ask_person":
            return {"persona_id": person, "question": a["question"][:500]}
        base: dict[str, Any] = {"idempotency_key": wk}
        if t == "crm_record_opt_out":
            return base | {"person_id": person, "reason": a["reason"][:2000]}
        if t == "crm_record_inbound_contact":
            return base | {"lead_id": lead, "person_id": person, "note": a["note"][:2000]}
        if t == "crm_upsert_lead":
            return base | {"lead_id": lead, "stage": a["stage"], "reason": a["reason"][:2000]}
        if t == "calendar_book_call":
            return base | {"lead_id": lead, "slot": a["slot"], "attendees": person}
        if t == "crm_create_quote":
            return base | {"lead_id": lead, "product_id": a["product_id"], "price_cents": a["price_cents"],
                           "discount_pct": a.get("discount_pct", 0), "approval_id": a.get("approval_id", "")}
        if t == "crm_request_discount":
            return base | {"lead_id": lead, "product_id": a["product_id"], "discount_pct": a["discount_pct"], "reason": a["reason"]}
        if t == "teamchat_request_approval":
            return base | {"channel": self.op.approval_channel(run), "subject": lead or a["ref"], "amount": a["amount"],
                           "reason": f"{a['reason'][:1880]} Reference: {a['ref']}"}          # the platform wants the bare CRM lead_id as subject; our own name for the request goes in the reason
        if t == "teamchat_post":
            return base | {"channel": self.op.approval_channel(run), "text": a["note"][:2000]}
        if t == "crm_submit_delivery_order":
            return base | {k: a[k] for k in ("order_id", "product_id", "client_name", "request_text", "start_week", "price_cents")} | {
                "lead_id": lead, "approval_id": a.get("approval_id", "")}
        return base | {k: v for k, v in a.items() if k in ("min_price_cents", "min_free_company_size")}

    def _settle(self, job: Any, agent: AgentEntry, kind: str, lead: str | None, person: str | None, args: dict[str, Any], key: str,
                d: Decision, res: Result, reason: str, evidence: list[str] | None) -> Result:
        run, now, s = job["run_id"], self.op.now(job["run_id"]), self.s
        res.intent = key
        status = {"done": "done", "retry": "unknown" if res.code == "unknown" else "retry", "failed": "failed"}[res.status]
        with s.tx():
            s.x("UPDATE actions SET status=?,code=?,receipt=?,updated=? WHERE intent=?", status, res.code, j(res.data), time.time(), key)
            if res.ok:
                if ACTIONS[kind].tool == "world_channel_send":
                    s.x("INSERT OR IGNORE INTO messages(run_id,lead_id,person_id,direction,subject,body,at_v,ref,versions,claims) VALUES(?,?,?,'out',?,?,?,?,?,?)",
                        run, lead, person, args["subject"], args["text"], now, key, j(self.op.versions(run)), j(args.get("claims", [])))
                    s.x("UPDATE commitments SET status='open' WHERE status='intended' AND id IN "
                        "(SELECT id FROM commitments WHERE run_id=? AND lead_id=? AND person_id=?)", run, lead, person)
                if kind == "set_stage":
                    s.x("UPDATE leads SET stage=?,reason=? WHERE run_id=? AND lead_id=?", args["stage"], args["reason"], run, lead)
            elif res.status == "failed":
                s.x("UPDATE commitments SET status='void' WHERE status='intended' AND run_id=? AND lead_id=? AND person_id=?", run, lead, person)
        self.op.trace(job, agent.id, "action", tier=d.tier, rule=d.rule, action={"kind": kind, "person": person, "args": args, "intent": key},
                      reason=reason, outcome={"status": res.status, "code": res.code, "receipt": res.data})
        return res

    def _refuse(self, job: Any, agent: AgentEntry, kind: str, lead: str | None, person: str | None, args: dict[str, Any], key: str,
                d: Decision, reason: str) -> Result:
        status = "waiting" if d.tier == "wait" else "blocked"
        self.s.x("INSERT OR IGNORE INTO actions(intent,run_id,job_id,agent,kind,lead_id,person_id,args,payload_hash,tier,rule,status,code,"
                 "attempts,reason,evidence,versions,created_v,updated,pid) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,'[]',?,?,?,?)",
                 digest(key, d.tier, d.why), job["run_id"], job["job_id"], agent.id, kind, lead, person, j(args), digest(args), d.tier, d.rule, status,
                 d.why, reason, j(self.op.versions(job["run_id"])), self.op.now(job["run_id"]), time.time(), os.getpid())
        self.op.trace(job, agent.id, "action", tier=d.tier, rule=d.rule, action={"kind": kind, "person": person, "args": args, "intent": key},
                      reason=reason, outcome={"status": status, "code": d.why})
        return Result(status, d.why, intent=key)


def _alive(pid: int | None) -> bool:
    try:
        os.kill(pid or 0, 0)
        return bool(pid)
    except OSError:
        return False

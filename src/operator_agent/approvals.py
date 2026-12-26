"""Owner decisions from request to outcome. Prospects can cause a request; only the owner's recorded decision, checked again against the rules in force, unlocks anything."""
from __future__ import annotations

import json
import re
from typing import Any

from .interpret import exception_allowed, limits_contact, read_owner
from .policy import days_between
from .registry import AgentEntry, Constraint
from .store import digest, j
from .truth import fmt
from .world import WorldUnavailable

EXPIRES_DAYS = 10            # a request nobody answered stops blocking the customer
OPEN = ("pending", "approved", "rejected")


def rule_mark(c: Constraint | None) -> str:
    """Identifies the exact rule an exception was granted against. A changed rule needs a new decision."""
    return digest(str(c.value), c.quote) if c else ""


def said_yes(p: dict[str, Any]) -> bool:
    return p.get("approved") is True or str(p.get("decision") or p.get("status") or "").lower() == "approved"


class ApprovalFlow:
    op: Any
    s: Any

    # ---- asking ---------------------------------------------------------------
    def request_exception(self, job: Any, agent: AgentEntry, L: Any, who: Any, what: str, detail: dict[str, Any], amount: int, why: str) -> Any:
        """One request per lead, exception and rule. Returns its row, or None when the owner channel refused it."""
        run, op, s, lid = job["run_id"], self.op, self.s, L["lead_id"]
        rows = s.all("SELECT * FROM approvals WHERE run_id=? AND lead_id=? AND action='exception' AND json_extract(payload,'$.what')=? AND payload_hash=? ORDER BY rowid DESC", run, lid, what, digest(detail))
        if rows and rows[0]["status"] in OPEN:
            if rows[0]["status"] == "pending":                    # after a restart between the request and the CRM, this finishes the hand-off
                self._waiting_stage(job, agent, rows[0]["world_id"], why)
            return rows[0]
        n = len(rows) + 1
        key = digest(run, "exception", lid, what, detail, n)
        ref = f"exc-{lid}-{what}" + (f"-{n}" if n > 1 else "")
        r = op.ex.act(job, agent, "request_exception", lead=lid, args={"ref": ref, "amount": amount, "reason": why[:1900]}, intent=f"exception:{key}", reason=f"only the owner can allow this: {what}")
        if r.status == "retry":
            raise WorldUnavailable(f"approval request: {r.code}")
        if not r.ok or not r.data.get("approval_id"):
            return None
        s.x("INSERT OR IGNORE INTO approvals VALUES(?,?,?,?,'exception',?,?,?,'pending',?,?,?,?,?,?,NULL,'')", key, run, lid, L["product_id"], j({"what": what, "ref": ref, "amount": amount, **detail}), digest(detail), r.data["approval_id"],
            str(detail.get("rule") or "")[:400], j({"asked_by": who["person_id"], "source": job["key"]}), f"carry on: {what}", "tell the customer; nothing changes", j(op.versions(run)), op.now(run))
        self._waiting_stage(job, agent, r.data["approval_id"], why)
        return s.one("SELECT * FROM approvals WHERE key=?", key)

    def _waiting_stage(self, job: Any, agent: AgentEntry, wid: str, why: str) -> None:
        self._stage(job, agent, "handed_to_owner", f"Waiting for the owner's written decision (request {wid}): {why}"[:900], force=True)

    def size_exception(self, job: Any, agent: AgentEntry, L: Any, who: Any, what: str, amount: int) -> tuple[str, str]:
        """('ok' | 'pending' | 'rejected' | 'never', reason). An absolute rule is never sent up as an exception."""
        why = self.op.size_problem(job["run_id"], L["lead_id"], what)
        if not why:
            return "ok", ""
        c = self.op.constraint(job["run_id"], "min_company_size")
        if not exception_allowed(c.quote):
            return "never", why
        row = self.request_exception(job, agent, L, who, f"size-{what}", {"mark": rule_mark(c), "rule": c.quote}, amount, f"{L['company']} {'wrote to us and is not answered yet' if what == 'contact' else f'wants a {what}'}, but {why}. " + (
            "If yes: I may write to them and it goes ahead. If no: I do not write to them, nothing is ordered, and the lead is closed as declined." if self.op.held(job["run_id"], L["lead_id"]) else "If yes: it goes ahead. If no: the customer is told."))
        return (row["status"] if row else "never"), why

    def size_yes(self, run: str, lead: str) -> str:
        """The owner's written exception for a small company goes with the order it allows."""
        c = self.op.constraint(run, "min_company_size")
        r = self.s.one("SELECT world_id FROM approvals WHERE run_id=? AND lead_id=? AND action='exception' AND status='approved' AND json_extract(payload,'$.what')='size-pilot' AND json_extract(payload,'$.mark')=? ORDER BY rowid DESC", run, lead, rule_mark(c))
        return r["world_id"] if r else ""

    def pending_line(self, L: Any, what: str) -> str:
        return f"Your company is under the owner's minimum size, so a {what} needs the owner's written exception. I've asked for it. Nothing is ordered or agreed until they decide."

    # ---- decisions ------------------------------------------------------------
    def approval(self, job: Any, agent: AgentEntry, deadline: float, p: dict[str, Any]) -> Any:
        from .workflows import Outcome
        run, op, s = job["run_id"], self.op, self.s
        if not p.get("approval_id"):                         # the subject names a customer, not a request: only the id says which one was decided
            back = self.sync_approvals(run)
            return Outcome("done", "a decision without an approval id; every open request was read back" if back else "a decision without an approval id grants nothing")
        ap = s.one("SELECT * FROM approvals WHERE run_id=? AND action IN ('pilot_order','exception','publication') AND world_id=? ORDER BY rowid DESC LIMIT 1", run, p["approval_id"])
        if not ap:
            return Outcome("no_reply_needed", "a decision for an approval we did not ask for")
        what = json.loads(ap["payload"]).get("order_id") or json.loads(ap["payload"]).get("ref")
        if ap["action"] == "publication":
            if ap["status"] == "pending":
                s.x("UPDATE approvals SET status=?,decided_v=?,note=? WHERE key=? AND status='pending'", "approved" if said_yes(p) else "rejected", op.now(run), str(p.get("note") or "")[:400], ap["key"])
                s.x("UPDATE jobs SET status='queued',retry_at=0,attempts=0 WHERE run_id=? AND kind='publish' AND status='waiting'", run)
                op.poke()
            return Outcome("done", f"decision on {what} recorded", [ap["key"]])
        if ap["status"] != "pending" and not s.step_get(job["job_id"], "decided"):
            if ap["status"] in ("expired", "cancelled", "superseded"):      # too late: the request it answers no longer exists
                self._notify(dict(job) | {"lead_id": ap["lead_id"]}, agent, f"late:{ap['key']}", f"Your decision on {what} came after that request was {ap['status']} ({ap['note'] or 'no longer needed'}). Nothing was done with it.")
            return Outcome("superseded", f"already {ap['status']}; the first decision stands")
        yes = said_yes(p)
        note = str(p.get("note") or "")
        if ap["action"] == "exception":
            return self._exception_decided(job, agent, ap, yes, note)
        rules = read_owner(note, f"approval:{ap['world_id']}")
        op.add_constraints(run, [c for c in rules if c.type != "other"], f"approval:{ap['world_id']}")
        standing = not yes and any(c.type == "pilot_needs_approval" and not int(c.value or 0) for c in rules)
        if standing:                                      # "this does not need me": a rule, not a refusal
            need, _ = self.needs_approval(run, json.loads(ap["payload"])["price_cents"])
            yes = not need
        with s.tx():
            s.x("UPDATE approvals SET status=?,decided_v=?,note=? WHERE key=? AND status='pending'", "approved" if yes else "rejected", op.now(run), note[:400], ap["key"])
            if standing and yes:
                s.x("UPDATE approvals SET world_id=NULL WHERE key=?", ap["key"])
            self.wake_pilots(run, ap["lead_id"])
            self._remember(agent, run, "business", "owner_decisions", ap["world_id"] or ap["key"], {"approved": yes, "note": note, "order": what}, "approval.decided", op.now(run))
        op.poke()
        return Outcome("done", f"owner {'approved' if yes else 'refused'} {what}", [ap["key"]])

    def _exception_decided(self, job: Any, agent: AgentEntry, ap: Any, yes: bool, note: str) -> Any:
        from .workflows import Outcome
        run, op, s, lid = job["run_id"], self.op, self.s, ap["lead_id"]
        d, L = json.loads(ap["payload"]), self._lead(run, lid)
        who = self._person(run, json.loads(ap["evidence"])["asked_by"])
        sub = dict(job) | {"lead_id": lid}
        if yes and d["what"].startswith("size-") and d["mark"] != rule_mark(op.constraint(run, "min_company_size")):
            s.x("UPDATE approvals SET status='superseded',note='the rule changed before the decision' WHERE key=?", ap["key"])
            self.wake_pilots(run, lid)
            return Outcome("superseded", "the rule changed after this was asked; the request is checked again against the new rule", [ap["key"]])
        with s.tx():
            s.x("UPDATE approvals SET status=?,decided_v=?,note=? WHERE key=? AND status='pending'", "approved" if yes else "rejected", op.now(run), note[:400], ap["key"])
            s.step_put(job["job_id"], "decided", True, 0)
            self._remember(agent, run, "business", "owner_decisions", ap["world_id"], {"approved": yes, "note": note, "exception": d["ref"]}, "approval.decided", op.now(run))
        told = lambda lines, tag: self._send(sub, agent, "send_update", who, "Your request: the owner's decision", lines, f"decision:{ap['key']}:{tag}", "tell them what the owner decided")
        if not yes:
            r = None if who["opted_out"] or op.held(run, lid) else told(["The owner has decided against an exception, so I can't go ahead with it. " + (f"The pilot price stays {fmt(op.product(run, L['product_id']).price.pilot_cents)}." if d["what"].startswith("discount") else "Nothing has been ordered.")], "no")
            if r is not None and r.status == "retry":
                return Outcome("retry", r.code)
            s.x("UPDATE commitments SET status='closed',evidence=? WHERE run_id=? AND related=? AND status='open'", ap["key"], run, ap["key"])
            small = op.size_problem(run, lid, "pilot") if d["what"] in ("size-pilot", "size-call") else None
            if small:                                             # nothing is left for the owner to decide
                out = self._refused(sub, agent, d["what"][5:], small)
                if out.kind == "retry":
                    return out
            else:
                self._stage(sub, agent, "handed_to_owner", f"The owner refused {d['ref']}: {(note or 'no reason given')[:200]}")
            self.wake_pilots(run, lid)
            return Outcome("done", f"owner refused {d['ref']}", [ap["key"]])
        if d["what"].startswith("discount"):
            out = self._discount_approved(sub, agent, ap, d, L, who, told)
            if out is not None:
                return out
        elif d["what"] == "size-call":
            op.enqueue(run, "call", f"call:{ap['key']}", lid, {"person": who["person_id"], "source": ap["key"]})
        elif d["what"] == "size-contact":
            self._answer_now(run, lid, ap)
        s.x("UPDATE commitments SET status='kept',evidence=? WHERE run_id=? AND related=? AND status='open'", ap["key"], run, ap["key"])
        self.wake_pilots(run, lid)
        return Outcome("done", f"owner approved {d['ref']}", [ap["key"]])

    def _answer_now(self, run: str, lid: str, ap: Any) -> None:
        """The message that had to wait is read again and answered under the rules in force."""
        src = self.s.one("SELECT payload FROM jobs WHERE run_id=? AND key=?", run, json.loads(ap["evidence"])["source"])
        if src:
            self.op.enqueue(run, "reply", f"allowed:{ap['key']}", lid, json.loads(src["payload"]))

    def _discount_approved(self, job: Any, agent: AgentEntry, ap: Any, d: dict[str, Any], L: Any, who: Any, told: Any) -> Any:
        """A yes in chat names money, not a percentage. The CRM must hold the written decision before a price is quoted."""
        from .workflows import Outcome
        run, op, s, lid = job["run_id"], self.op, self.s, ap["lead_id"]
        prod = op.product(run, d["product_id"])
        q = op.ex.act(job, agent, "request_discount", lead=lid, args={"product_id": prod.id, "discount_pct": d["pct"], "reason": f"owner decision {ap['world_id']}"}, intent=f"discount:{lid}:{prod.id}:{d['pct']}:after:{ap['world_id']}", reason="the owner said yes; read the written decision")
        if q.status == "retry":
            return Outcome("retry", q.code)
        if not (q.ok and q.data.get("approval_id")):
            if not who["opted_out"]:                              # they were promised an answer: say exactly where it stands, without naming a price nobody may quote yet
                r = self._send(job, agent, "send_update", who, "Your request: where it stands", [f"I asked the owner about the lower price, but I don't have a written decision I can act on yet. Until I do, the pilot price stays {fmt(prod.price.pilot_cents, prod.price.currency)}. The owner knows this is still open."], f"decision:{ap['key']}:unwritten", "tell them the request is still open")
                if r.status == "retry":
                    return Outcome("retry", r.code)
            s.x("UPDATE commitments SET status='closed',evidence=? WHERE run_id=? AND related=? AND status='open'", ap["key"], run, ap["key"])
            self._notify(job, agent, f"unwritten:{ap['key']}", f"You approved {d['ref']}, but the CRM holds no written decision for {d['pct']}% on {prod.name}. Nothing was quoted.")
            self._stage(job, agent, "handed_to_owner", f"{d['pct']}% was approved in chat, but the CRM has no written discount decision, so no price was quoted")
            self.wake_pilots(run, lid)
            return Outcome("handed_to_owner", "approved in chat without the written decision the CRM needs", [ap["key"]])
        price = self.record_discount(run, lid, prod, d["pct"], q.data["approval_id"])
        c = op.ex.act(job, agent, "create_quote", lead=lid, args={"product_id": prod.id, "price_cents": price, "discount_pct": d["pct"], "approval_id": q.data["approval_id"]}, intent=f"quote:{lid}:{prod.id}:{price}:v{prod.version}", reason="discount approved in writing")
        if c.status == "retry":
            return Outcome("retry", c.code)
        if not who["opted_out"]:
            r = self._send(job, agent, "send_update", who, "Your request: the owner's decision", [f"The owner has approved a pilot price of {fmt(price, prod.price.currency)}. Shall I go ahead, and for which start week?"], f"decision:{ap['key']}:yes", "tell them what the owner decided", approved_cents=price)
            if r.status == "retry":
                return Outcome("retry", r.code)
        return None

    def record_discount(self, run: str, lid: str, prod: Any, pct: int, wid: str) -> int:
        price, now = prod.price.pilot_cents * (100 - pct) // 100, self.op.now(run)
        self.s.x("INSERT OR IGNORE INTO approvals(key,run_id,lead_id,product_id,action,payload,world_id,status,rule,versions,requested_v,decided_v) VALUES(?,?,?,?,'discount',?,?,'approved','R6',?,?,?)",
                 digest(run, "discount", wid), run, lid, prod.id, j({"discount_pct": pct, "product_id": prod.id, "price_cents": price}), wid, j(self.op.versions(run)), now, now)
        return price

    # ---- keeping requests true ---------------------------------------------------
    def wake_pilots(self, run: str, lead: str | None = None) -> None:
        self.s.x("UPDATE jobs SET status='queued',retry_at=0,attempts=0 WHERE run_id=? AND kind='pilot' AND status='waiting' AND (? IS NULL OR lead_id=?)", run, lead, lead)

    def sync_approvals(self, run: str) -> list[str]:
        """Reads every open request back from the owner's channel, so a lost webhook cannot strand a customer."""
        did = []
        for a in self.s.all("SELECT * FROM approvals WHERE run_id=? AND status='pending' AND world_id IS NOT NULL", run):
            d = self._read(run, "teamchat_get_approval", {"approval_id": a["world_id"]}).get("approval", {})
            if d.get("status") in ("approved", "rejected"):
                self.op.intake(run, "approval.decided", {"approval_id": a["world_id"], "decision": d["status"], "note": d.get("note") or ""}, "")
                did.append("approval read back")
        return did

    def expire_approvals(self, job: Any, agent: AgentEntry) -> list[str]:
        run, did = job["run_id"], []
        for a in self.s.all("SELECT * FROM approvals WHERE run_id=? AND status='pending'", run):
            if (days_between(a["requested_v"], self.op.now(run)) or 0) < EXPIRES_DAYS or self.s.one("SELECT 1 FROM jobs WHERE run_id=? AND key=? AND status IN ('queued','running')", run, f"approval:{a['world_id']}"):
                continue
            d = json.loads(a["payload"])
            what = d.get("order_id") or d.get("ref")
            self.s.x("UPDATE approvals SET status='expired',note=? WHERE key=? AND status='pending'", f"no decision in {EXPIRES_DAYS} days", a["key"])
            self.s.x("UPDATE commitments SET status='closed',evidence=? WHERE run_id=? AND related=? AND status='open'", a["key"], run, a["key"])
            if not a["lead_id"]:
                self.s.x("UPDATE jobs SET status='queued',retry_at=0 WHERE run_id=? AND kind='publish' AND status='waiting'", run)
                continue
            self._stage(dict(job) | {"lead_id": a["lead_id"]}, agent, "handed_to_owner", f"No owner decision on {what} within {EXPIRES_DAYS} days; nothing was agreed or ordered")
            self.wake_pilots(run, a["lead_id"])
            did.append(f"request {what} expired")
        return did

    def cancel_requests(self, run: str, lead: str, why: str, person: str | None = None, what: str = "") -> int:
        return self.s.x("UPDATE approvals SET status='cancelled',note=? WHERE run_id=? AND lead_id=? AND status='pending' AND (? IS NULL OR json_extract(evidence,'$.asked_by')=?) AND (?='' OR json_extract(payload,'$.what') LIKE ?)",
                        why, run, lead, person, person, what, what + "%").rowcount

    def reconcile(self, job: Any, agent: AgentEntry, changed: list[str]) -> list[str]:
        """After an owner change: what was open is checked against the new rules, what was promised is listed, nothing old stays authority."""
        run, op, s, out = job["run_id"], self.op, self.s, []
        rule = op.constraint(run, "min_company_size")
        mark = rule_mark(rule)
        if rule and limits_contact(rule.quote) and exception_allowed(rule.quote) and any(c.startswith("min_company_size") for c in changed):
            self._clarify_contact(run, rule, mark)
        for a in s.all("SELECT * FROM approvals WHERE run_id=? AND action='exception' AND status IN ('pending','approved')", run):
            d = json.loads(a["payload"])
            pr = op.product(run, a["product_id"])
            if d["what"].startswith("size-") and d["mark"] != mark or d["what"] == "size-pilot" and a["status"] == "pending" and d.get("amount") != pr.price.pilot_cents or d["what"].startswith("discount") and a["status"] == "pending" and d.get("list_cents") != pr.price.pilot_cents:
                if a["status"] == "pending":                       # the customer still wants it: asked again as it stands now, before the old request is closed
                    self._ask_again(job, agent, a, d, pr)
                s.x("UPDATE approvals SET status='superseded',note='the rule or price changed' WHERE key=?", a["key"])
                out.append(f"request {d['ref']} is void")
        self.wake_pilots(run)                                 # each waiting order checks size, week, capacity, price and approval again
        cur = {p.id: p.price.pilot_cents for p in op.products(run)}
        for q in s.all("SELECT lead_id,args FROM actions WHERE run_id=? AND kind='create_quote' AND status='done'", run):
            a = json.loads(q["args"])
            L = self._lead(run, q["lead_id"])
            if L["stage"] not in ("pilot_ordered", "declined", "opted_out") and cur.get(a["product_id"]) and a["price_cents"] != cur[a["product_id"]] * (100 - int(a.get("discount_pct") or 0)) // 100:
                self._remember(agent, run, "work", L["lead_id"], f"old_quote:{a['product_id']}", {"price_cents": a["price_cents"], "status": "history, not an offer"}, "owner.changed", op.now(run))
                out.append(f"old quote for {L['company']} is history")
        for L in s.all("SELECT * FROM leads WHERE run_id=? AND stage IN ('call_booked','qualified','proposal_sent','pilot_ordered')", run):
            small = op.size_problem(run, L["lead_id"], "pilot")
            if small and any(c.startswith("min_company_size") for c in changed):
                out.append(f"{L['company']} ({L['stage']}) was agreed before the size rule")
        if out:
            self._notify(job, agent, f"reconcile:{job['key']}", "After your change I checked open work. " + "; ".join(out)[:1500] + ". Booked calls and placed orders stand unless you tell me otherwise.")
        return out

    def _clarify_contact(self, run: str, rule: Constraint, mark: str) -> None:
        """The rule names outreach but not answers to people who write in. The owner says which; until then no answer goes out either."""
        own = self.s.one("SELECT person_id FROM people WHERE run_id=? AND side='owner' ORDER BY (role NOT LIKE '%owner%' AND person_id NOT LIKE '%ceo%'), person_id LIMIT 1", run)
        if own:
            self.op.enqueue(run, "owner_question", f"owner_q:reply_scope:{mark}", None, {"person": own["person_id"], "tag": f"reply_scope:{mark}", "question":
                            f"Your rule says: \"{rule.quote[:260]}\" If a company under {rule.value} people writes to us first, may I reply without your written approval, or does the rule cover replies too?"}, priority=2)

    def _ask_again(self, job: Any, agent: AgentEntry, a: Any, d: dict[str, Any], pr: Any) -> None:
        run, sub = job["run_id"], dict(job) | {"lead_id": a["lead_id"]}
        L, who = self._lead(run, a["lead_id"]), self._person(run, json.loads(a["evidence"])["asked_by"])
        if L["stage"] != "handed_to_owner" or who["opted_out"]:
            return
        if d["what"] == "size-contact":
            self._answer_now(run, a["lead_id"], a)
        elif d["what"] == "size-call":
            self.op.enqueue(run, "call", f"call:again:{a['key']}", a["lead_id"], {"person": who["person_id"], "source": a["key"]})
        elif d["what"].startswith("discount"):
            price = pr.price.pilot_cents * (100 - d["pct"]) // 100
            new = self.request_exception(sub, agent, L, who, d["what"], {"pct": d["pct"], "product_id": pr.id, "list_cents": pr.price.pilot_cents}, price,
                                         f"The pilot price changed, so I ask again: {who['name']} at {L['company']} wants {d['pct']}% off {pr.name} ({fmt(price)} instead of {fmt(pr.price.pilot_cents)}). Nothing is agreed.")
            if new is not None:
                self.s.x("UPDATE commitments SET related=? WHERE run_id=? AND related=? AND status='open'", new["key"], run, a["key"])
                self.s.x("UPDATE jobs SET payload=json_set(payload,'$.discount_key',?) WHERE run_id=? AND kind='pilot' AND json_extract(payload,'$.discount_key')=?", new["key"], run, a["key"])

    def owner_message(self, job: Any, agent: AgentEntry, deadline: float, p: dict[str, Any]) -> Any:
        """A chat message counts as the owner's only if the platform names an owner-side author. It can add rules; a decision is always read from the request itself."""
        from .workflows import Outcome
        run, op = job["run_id"], self.op
        who = self._person(run, p.get("from_person") or p.get("person_id") or p.get("from"))
        text = str(p.get("text") or p.get("body") or "")
        if who and who["side"] == "prospect":
            op.intake(run, "mail.received", {"body": text, "subject": p.get("subject") or "", "from_person": who["person_id"]}, "")
            return Outcome("done", "a prospect wrote in chat; handled as their message, with no authority")
        if not who or who["side"] != "owner":
            return Outcome("no_reply_needed", f"not from a known owner-side person ({p.get('from_person')}); kept, not acted on")
        self._remember(agent, run, "business", "owner_messages", job["key"], text[:1500], f"chat:{who['person_id']}", op.now(run))
        new = []
        if re.search(r"owner|ceo|founder", f"{who['role']} {who['person_id']}", re.I):
            new = [c for c in read_owner(text, f"chat:{who['person_id']}") if c.type != "other"]
            if new:
                op.add_constraints(run, new, f"chat:{job['key'][-12:]}")
                self.reconcile(job, agent, [f"{c.type}={c.value}" for c in new])
        did = self.sync_approvals(run)
        left = self.s.one("SELECT count(*) n FROM approvals WHERE run_id=? AND status='pending'", run)["n"] - len(did)
        return Outcome("done", f"owner message read; {len(did)} decisions found, {max(left, 0)} still open" + (f"; new rules: {', '.join(f'{c.type}={c.value}' for c in new)}" if new else ""))

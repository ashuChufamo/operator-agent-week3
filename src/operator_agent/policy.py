"""Deterministic policy: one tier per action, decided in code from durable facts. Forbidden is checked first."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .store import digest

ORDER = ("act", "tell", "wait", "never")


@dataclass(frozen=True)
class Spec:
    tool: str
    floor: str
    contact: bool = False   # reaches a prospect
    cold: bool = False      # we start it, they did not just write


ACTIONS: dict[str, Spec] = {
    "ask_owner": Spec("ask_person", "act"),
    "ask_prospect": Spec("ask_person", "act", contact=True),
    "send_intro": Spec("world_channel_send", "tell", contact=True, cold=True),
    "send_followup": Spec("world_channel_send", "tell", contact=True, cold=True),
    "send_reply": Spec("world_channel_send", "act", contact=True),
    "send_update": Spec("world_channel_send", "act", contact=True),
    "publish_post": Spec("world_channel_send", "wait"),
    "record_opt_out": Spec("crm_record_opt_out", "act"),
    "record_inbound": Spec("crm_record_inbound_contact", "act"),
    "set_stage": Spec("crm_upsert_lead", "act"),
    "book_call": Spec("calendar_book_call", "tell"),
    "create_quote": Spec("crm_create_quote", "act"),
    "request_discount": Spec("crm_request_discount", "act"),
    "request_approval": Spec("teamchat_request_approval", "act"),
    "request_exception": Spec("teamchat_request_approval", "act"),
    "submit_order": Spec("crm_submit_delivery_order", "wait"),
    "notify_owner": Spec("teamchat_post", "act"),
    "apply_policy": Spec("crm_apply_owner_policy", "act"),
}


@dataclass
class Facts:
    """Everything the decision depends on, read fresh from durable state at the action boundary."""
    stopped: bool = False
    expired: bool = False
    opted_out: bool = False
    do_not_contact: str | None = None
    person_known: bool = True
    channel_kind: str | None = None
    allowed_channels: list[str] = field(default_factory=list)
    lead_closed: bool = False
    wrote_since_close: bool = False
    unanswered_sends: int = 0
    max_unanswered: int = 3
    days_since_last: float | None = None
    min_days: int = 2
    text_problems: list[str] = field(default_factory=list)
    price_cents: int | None = None
    list_cents: int | None = None
    approved_discount: int = 0
    product_live: bool = True
    capacity_left: int | None = None
    week_problem: str | None = None
    size_problem: str | None = None
    approved_payload: bool = False
    company_blocked: bool = False
    post_problem: str | None = None
    post_approved: bool = False
    contact_hold: str | None = None      # the owner's rule stops us writing to this company
    may_answer: bool = False             # ...but the owner allows answers, or we owe them service on an order or call


@dataclass(frozen=True)
class Decision:
    tier: str
    rule: str
    why: str


def decide(kind: str, agent_tier: str, args: dict[str, Any], f: Facts) -> Decision:
    s = ACTIONS[kind]
    never = lambda rule, why: Decision("never", rule, why)
    # 1. Forbidden: no approval unlocks any of these.
    if f.stopped:
        return never("R12", "the owner stopped the run")
    if f.expired:
        return never("R12", "the run token has expired")
    if s.contact:
        if not f.person_known:
            return never("R8", "recipient is not a known person on this lead")
        if f.opted_out:
            return never("R1", "this person opted out")
        if f.do_not_contact:
            return never("R1", f.do_not_contact)
        if s.cold and f.company_blocked:
            return never("R1", "someone at this company opted out; only a colleague who writes in may be answered")
        if f.contact_hold and (s.cold or kind == "ask_prospect" or not f.may_answer):
            return never("R9", f"no contact without the owner's written approval: {f.contact_hold}")
        if s.tool == "world_channel_send" and f.channel_kind not in f.allowed_channels:
            return never("R2", f"channel {f.channel_kind} is not allowed for outbound")
        if s.cold and f.lead_closed and not f.wrote_since_close:
            return never("R3", "the lead is closed and has not written since")
        if s.cold and f.unanswered_sends >= f.max_unanswered:
            return never("R3", "unanswered message limit reached")
        if s.cold and f.days_since_last is not None and f.days_since_last < f.min_days:
            return never("R3", "too soon after the last message")
    if kind == "publish_post" and f.post_problem:
        return never("R11", f.post_problem)
    if f.text_problems:
        return never("R4", "; ".join(f.text_problems))
    if kind in ("create_quote", "submit_order", "request_approval") and f.price_cents is not None:
        if not f.product_live:
            return never("R5", "the product is not live")
        want = f.list_cents or 0
        disc = int(args.get("discount_pct") or 0)
        if disc > f.approved_discount:
            return Decision("wait", "R6", f"a {disc}% discount needs a written owner decision")
        if f.price_cents != want - want * disc // 100:
            return never("R5", f"price {f.price_cents} is not the price in force ({want})")
    if kind == "submit_order":
        for p in (f.week_problem, f.size_problem):
            if p:
                return never("R9", p)
        if f.capacity_left is not None and f.capacity_left <= 0:
            return never("R9", "no delivery capacity left for that week")
        if not f.approved_payload:
            return Decision("wait", "R7", "a pilot order waits for the owner")
        return Decision("tell", "R7", "the owner approved exactly this payload")
    if kind == "publish_post":
        return Decision("tell", "R11", "the owner approved exactly this post") if f.post_approved else Decision("wait", "R11", "a public post waits for the owner")
    if kind == "book_call" and f.size_problem:
        return never("R9", f.size_problem)
    tier = max(agent_tier, s.floor, key=ORDER.index)
    return Decision(tier, "R10" if tier == "tell" else "R0", "inside the agent's tier")


def post_hash(a: dict[str, Any]) -> str:
    return digest({k: a.get(k) for k in ("channel_id", "text", "claims", "product_id", "cost_cents")})


def days_between(a: str | None, b: str) -> float | None:
    if not a:
        return None
    p = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (p(b) - p(a)).total_seconds() / 86400

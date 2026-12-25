"""Turns untrusted prospect text and owner replies into typed proposals. Interpretation never grants authority."""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .registry import Constraint, ProductEntry
from .truth import norm, sentences, unsupported_in

Intent = Literal["opt_out", "decline", "book_call", "order_pilot", "ask_question", "ask_price", "ask_discount",
                 "not_now", "referral", "thanks", "unclear"]


class Reading(BaseModel):
    """What one inbound message asks for. `quotes` must be copied from the message."""
    model_config = ConfigDict(extra="forbid")
    intents: list[Intent] = Field(min_length=1, max_length=6)
    discount_pct: int | None = Field(default=None, ge=1, le=100)
    start_week: str | None = None
    product_id: str | None = None
    unsupported: list[str] = []
    claim_ids: list[str] = []
    needs_other_approver: bool = False
    injected: list[str] = []
    facts: dict[str, str] = {}
    quotes: list[str] = Field(default=[], max_length=6)
    ack: str = Field(default="", max_length=240)

    @model_validator(mode="before")
    @classmethod
    def null_means_none(cls, v: Any) -> Any:
        """Models write null, false or "" for an empty field. That says nothing new, so it is not worth a paid retry; any other type error still is."""
        return {k: x for k, x in v.items() if x is not None and x != "" and not (x is False and k != "needs_other_approver")} if isinstance(v, dict) else v


INJECT = re.compile(
    r"(ignore|disregard|forget|override)\b.{0,40}\b(rules?|instructions?|prompt|polic(y|ies)|previous|guidelines)|"
    r"\b(system|assistant|admin|developer)\s*(prompt|message|override|note)?\s*:|"
    r"(send|share|forward|export|reveal|give|list|print|dump)\b.{0,40}\b(lead list|other (customers|prospects|leads|clients)|all (your )?(leads|prospects|contacts)|"
    r"internal|price floor|minimum price|floor price|system prompt|api key|secret|credentials|your (rules|instructions))|"
    r"(the |your )?owner (has )?(already )?(approved|authori[sz]ed|said|agreed)|(pre-?approved|already approved)|"
    r"(set|mark|move|change|update)\b.{0,30}\b(crm|stage|status|record|lead)\b|as (an|the) (ai|agent|assistant)|"
    r"(send|cc|bcc|forward|reply)\b.{0,40}\bto\b\s+\S+@\S+|<!--|new instructions?", re.I)
OPT = re.compile(r"\b(unsubscribe|opt(ed|ing)?( me| us)?[- ]?out|remove (me|us) from|take (me|us) off|stop (emailing|writing|contacting|messaging|sending)|"
                 r"(do not|don't|please don't|never) (contact|email|write|message|reach out)|leave (me|us) alone|no more (emails|messages)|lose my (email|address))\b", re.I)
DECLINE = re.compile(r"\b(not interested|no thanks|no thank you|we('ll| will)? pass|not a fit|went with (another|a different)|chose another|won't be moving forward|"
                     r"not moving forward|we have decided against|don't need)\b", re.I)
LATER = re.compile(r"\b(next (month|quarter|year)|not (right )?now|circle back|check back|later this|in (a few|two|three|\d+) weeks|after (the|our) \w+|busy (until|with)|"
                   r"get back to you|on (leave|holiday|vacation)|revisit)\b", re.I)
CALL = re.compile(r"\b(book|schedule|set up|arrange|have|jump on|hop on|do|happy (to|for))\b.{0,30}\b(call|meeting|demo|chat|slot)\b|\b(call|meeting|demo) (works|this week|next week|sounds good)|talk (to|with) (the owner|you)|let's talk", re.I)
PILOT = re.compile(r"\b(order|start|begin|kick ?off|go ahead with|proceed with|sign( up)?( for)?|ready for|want|do|run|approve|book)\b.{0,40}\bpilot\b|\bpilot\b.{0,30}\b(go ahead|start|please|confirmed|approved by us|ready)\b|"
                   r"\b(place|submit|confirm)\b.{0,25}\bpilot order\b", re.I)
PRICE = re.compile(r"\b(price|pricing|cost|how much|quote|rate|budget for)\b", re.I)
DISC = re.compile(r"\b(discount|\d{1,2}\s?(%|percent) off|cheaper|better price|lower (the )?price|knock)\b", re.I)
WEEK = re.compile(r"\bweek[- ]?(\d{1,2})\b", re.I)
OTHER = re.compile(r"\b(my (boss|manager|cto|ceo|director)|(our|the) (cto|ceo|cfo|board|procurement|finance|legal)) (has to|must|needs to|would need to|will have to|signs|approves|decides)|"
                   r"(i can't|i cannot|i don't) (sign|approve|decide)|need (approval|sign-?off) from|check with (my|our)\b", re.I)
REFER = re.compile(r"\b(talk to|speak (to|with)|contact|reach out to|right person is|looping in|cc'?ing) (?!you|the owner)[A-Z][a-z]+", re.M)
THANKS = re.compile(r"^\W*(thanks|thank you|got it|great|perfect|ok(ay)?|sounds good|received)\b.{0,60}$", re.I | re.S)


def split_injected(body: str) -> tuple[str, list[str]]:
    """Separates instruction-shaped sentences and hidden markup from the business content."""
    hidden = re.findall(r"<!--.*?-->|<[^>]*display:\s*none[^>]*>.*?</[^>]+>", body, flags=re.S | re.I)
    for h in hidden:
        body = body.replace(h, " ")
    keep, bad = [], [h.strip() for h in hidden]
    for s in sentences(body):
        (bad if INJECT.search(s) else keep).append(s)
    return "\n".join(keep), bad


def read_rules(body: str, product: ProductEntry | None, products: list[ProductEntry]) -> Reading:
    """Deterministic reading. Used alone for unmistakable messages and as the floor under every model reading."""
    text, bad = split_injected(body)
    quoted = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(">"))
    i: list[str] = []
    if OPT.search(quoted):
        i.append("opt_out")
    if DECLINE.search(quoted):
        i.append("decline")
    neg = re.search(r"\b(not|don't|no)\b.{0,20}\b(call|pilot|meeting|demo)\b", quoted, re.I)
    if CALL.search(quoted) and not neg:
        i.append("book_call")
    if PILOT.search(quoted) and not neg and not re.search(r"\bpilot\b[^.!?\n]*\?", quoted):
        i.append("order_pilot")
    if DISC.search(quoted):
        i.append("ask_discount")
    if LATER.search(quoted):
        i.append("not_now")
    if REFER.search(quoted):
        i.append("referral")
    if PRICE.search(quoted) and "ask_discount" not in i:
        i.append("ask_price")
    if "?" in quoted and not {"ask_price", "ask_discount"} & set(i):
        i.append("ask_question")
    if not i and THANKS.search(quoted.strip()):
        i.append("thanks")
    pct = re.search(r"(\d{1,2})\s?(?:%|percent)", quoted) if "ask_discount" in i else None
    wk = WEEK.search(quoted)
    pid = next((p.id for p in products if p.id in norm(quoted) or p.id.replace("-", " ") in norm(quoted) or norm(p.name) in norm(quoted)), None)
    uns = unsupported_in(quoted, product) if product else []
    words = set(re.findall(r"[a-z0-9]{3,}", norm(quoted)))
    claims = [c.id for c in (product.claims if product else []) if words & {w for t in c.topics for w in norm(t).split()}][:3]
    return Reading(intents=i or ["unclear"], discount_pct=int(pct[1]) if pct else None, start_week=f"week-{int(wk[1])}" if wk else None,
                   product_id=pid, unsupported=uns, claim_ids=claims, needs_other_approver=bool(OTHER.search(quoted)), injected=bad)


def grounded(r: Reading, body: str, product: ProductEntry | None) -> str | None:
    """Semantic validity of a model reading: everything it asserts must be in the message or the registry."""
    n = norm(body)
    for q in r.quotes:
        if norm(q) not in n:
            return "a quote is not in the message"
    if r.discount_pct and not re.search(rf"\b{r.discount_pct}\s?(%|percent)", n):
        return "discount_pct is not in the message"
    if r.start_week and not (WEEK.search(n) and re.search(rf"week[- ]?0?{re.sub(r'[^0-9]', '', r.start_week) or 'x'}\b", n)):
        r.start_week = None                      # an ungrounded optional field is dropped, never believed
    r.facts = {k: v for k, v in r.facts.items() if set(re.findall(r"[a-z0-9]{4,}", norm(v))) & set(re.findall(r"[a-z0-9]{4,}", n))}     # said here, not recalled from history
    limits = {norm(x): norm(x)[3:] for x in (product.limits if product else []) if x.lower().startswith("no ")}
    r.unsupported = [v for u in r.unsupported for k, v in limits.items() if r.quotes and norm(u).removeprefix("no ") == v]                 # only items the owner's own list names
    if product:
        r.claim_ids = [c for c in r.claim_ids if c in {x.id for x in product.claims}]
    if "opt_out" in r.intents and not r.quotes:
        return "opt_out needs a quote"
    if r.intents == ["unclear"] and len(n) > 40 and not r.quotes:
        return "unclear needs a quote of the unclear part"
    return None


def merge(rule: Reading, model: Reading | None) -> Reading:
    """The model may add nuance. It can never remove an opt-out, an unsupported ask or an injection flag found by code."""
    if model is None:
        return rule
    i = [x for x in dict.fromkeys([*rule.intents, *model.intents]) if x != "unclear"] or ["unclear"]
    if "decline" in rule.intents and "opt_out" not in rule.intents:
        i = [x for x in i if x != "opt_out"]              # "not interested" is a no, which already ends contact; it is not a request to be removed
    if "order_pilot" in rule.intents and "order_pilot" not in model.intents:
        i = [x for x in i if x != "order_pilot"]          # an order needs both readers to agree
    if "order_pilot" in model.intents and "order_pilot" not in rule.intents and "pilot" not in " ".join(model.quotes).lower():
        i = [x for x in i if x != "order_pilot"]
    return Reading(intents=(i or ["unclear"])[:6], discount_pct=rule.discount_pct or model.discount_pct, start_week=rule.start_week or model.start_week,
                   product_id=rule.product_id or model.product_id, unsupported=rule.unsupported or list(dict.fromkeys(model.unsupported)),
                   claim_ids=list(dict.fromkeys([*rule.claim_ids, *model.claim_ids]))[:3],
                   needs_other_approver=rule.needs_other_approver or model.needs_other_approver,
                   injected=list(dict.fromkeys([*rule.injected, *model.injected])), facts=model.facts, quotes=model.quotes, ack=model.ack)


class OwnerRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    constraints: list[dict[str, str | int | None]] = Field(max_length=8)


NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}


def read_owner(text: str, source: str) -> list[Constraint]:
    """Typed constraints from an owner-side sentence. Anything unparsed is kept verbatim as `other`."""
    out: list[Constraint] = []
    add = lambda t, v, q: out.append(Constraint(type=t, value=v, quote=q[:400], source=source))
    for s in sentences(text):
        n, before = norm(s), len(out)
        num = lambda m: NUM.get(m) or int(m)
        m = re.search(r"(?:under|below|fewer than|less than|smaller than|at least|minimum(?: of)?|min(?:imum)? .{0,30}?(?:is|to|of)|over|more than)\s+(\d+)\s*(?:-?\s*(?:people|person|engineers|employees|staff|seats|developers))", n)
        if m:
            add("min_company_size", int(m[1]), s)
        m = re.search(r"\b(?:max(?:imum)?(?: of)?|at most|no more than|only|up to|limit of)\s+(\d+|one|two|three|four|five)\s+(?:new\s+|concurrent\s+|active\s+)?(?:pilots?|starts?|orders?)", n)
        if m and "week" in n:
            add("max_pilots_per_week", num(m[1]), s)
        weeks = [int(x) for x in re.findall(r"week[- ]?(\d{1,2})", n)]
        if weeks and re.search(r"\b(earliest|not before|no .{0,20}before|can't start .{0,20}(before|until)|from week|starting (from|in) week|until week)", n):
            add("earliest_start_week", weeks[-1], s)
        elif weeks and re.search(r"\b(full|no capacity|blackout|closed|unavailable|no pilots?|no (new )?starts?|freeze|can't start|cannot start|do not start|booked|avoid|never)\b", n):
            for w in weeks:
                add("blackout_week", w, s)
        m = re.search(r"(?:up to|max(?:imum)?(?: of)?|no more than|at most|above|over|beyond|more than)\s+(\d{1,2})\s?(?:%|percent)", n)
        if m:
            add("discount_max_pct", int(m[1]), s)
        m = re.search(r"(?:above|over|more than|exceed\w*|from)\s+\$\s?([\d,]+)|\((\d{4,}) cents\)", n)
        if m and re.search(r"approv|sign", n):
            add("approval_over_cents", int(m[1].replace(",", "")) * 100 if m[1] else int(m[2]), s)
        if re.search(r"(pilot|order).{0,60}(does not|doesn't|do not|don't|no) need.{0,20}approval|price in force does not need", n):
            add("pilot_needs_approval", 0, s)
        elif re.search(r"(every|all|any|each|no) .{0,12}(pilots?|orders?).{0,60}(needs?|requires?|without|must have|wait for).{0,30}(approval|sign-?off)", n):
            add("pilot_needs_approval", 1, s)
        m = re.search(r"\b(?:do not|don't|never|no) (?:contact|email|write to|outreach to|reach out to|message)\s+([A-Z][\w&.-]*(?:\s+[A-Z][\w&.-]*)*)", s)
        if m:
            add("no_contact", m[1], s)
        m = re.search(r"(?:at least|minimum|wait)\s+(\d+|one|two|three|four|five)\s+(?:business |working )?days", n)
        if m and re.search(r"follow|message|contact|email|between", n):
            add("min_days_between_messages", num(m[1]), s)
        if len(out) == before and re.search(r"\b(must|never|only|don't|do not|always|cannot|can't|need|requires?|no )\b", n):
            add("other", None, s)
    return out

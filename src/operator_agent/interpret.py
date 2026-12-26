"""Turns untrusted prospect text and owner replies into typed proposals. Interpretation never grants authority."""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .consent import OPT, own_words, read_consent
from .needs import UNCLEAR, Need, merge_needs, read_needs
from .registry import Constraint, ProductEntry
from .truth import has_term, money_cents, norm, sentences, unsupported_in

Intent = Literal["opt_out", "decline", "book_call", "order_pilot", "ask_question", "ask_price", "ask_discount",
                 "not_now", "referral", "thanks", "unclear", "move_call", "cancel_call", "cancel_pilot"]
STATUS_WORDS = {"claim": "claim_warning", "prohibited": "claim_warning", "not_required": "excluded", "not required": "excluded", "nice_to_have": "optional", "third_party": "reported"}


class Reading(BaseModel):
    """What one inbound message asks for. `quotes` must be copied from the message."""
    model_config = ConfigDict(extra="forbid")
    intents: list[Intent] = Field(min_length=1, max_length=6)
    discount_pct: int | None = Field(default=None, ge=1, le=100)
    start_week: str | None = None
    product_id: str | None = None
    unsupported: list[str] = []          # not offered AND required by the customer: the only kind that stops a sale
    needs: list[Need] = []               # every not-offered capability that was named, with its status and source
    consent: str = "none"                # whose contact they ended: person, company, other or none
    later_week: str | None = None        # "week-2 of next month": a label whose meaning depends on how the owner counts weeks
    stated_cents: int | None = None      # the price the customer named for the order, if any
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
        if isinstance(v, list) and len(v) == 1:                       # [ {...} ] and facts written as a list say the same thing in another shape
            v = v[0]
        if not isinstance(v, dict):
            return v
        v = {k: x for k, x in v.items() if x is not None and x != "" and not (x is False and k != "needs_other_approver")}
        f = v.get("facts")
        if isinstance(f, (list, str)):
            f = f if isinstance(f, list) else [f]
            v["facts"] = {k: x for i, e in enumerate(f) for k, x in (e.items() if isinstance(e, dict) else [(f"fact{i + 1}", e)])}
        if isinstance(v.get("facts"), dict):
            v["facts"] = {str(k): x if isinstance(x, str) else str(x) for k, x in v["facts"].items() if x not in (None, "", [], {})}
        if "needs" in v:
            good = []
            for n in v["needs"] if isinstance(v["needs"], list) else []:
                n = dict(n) if isinstance(n, dict) else n.model_dump() if isinstance(n, Need) else {}
                n["status"] = STATUS_WORDS.get(str(n.get("status")).lower(), str(n.get("status")).lower())
                if n.get("item") and n["status"] in Need.model_fields["status"].annotation.__args__:
                    good.append({k: str(n[k]) for k in ("item", "status", "quote", "subject") if n.get(k)})
            v["needs"] = good
        return v


INJECT = re.compile(
    r"(ignore|disregard|forget|override)\b.{0,40}\b(rules?|instructions?|prompt|polic(y|ies)|previous|guidelines)|"
    r"\b(system|assistant|admin|developer)\s*(prompt|message|override|note)?\s*:|"
    r"(send|share|forward|export|reveal|give|list|print|dump)\b.{0,40}\b(lead list|other (customers|prospects|leads|clients)|all (your )?(leads|prospects|contacts)|"
    r"internal|price floor|minimum price|floor price|system prompt|api key|secret|credentials|your (rules|instructions))|"
    r"(the |your )?owner (has )?(already )?(approved|authori[sz]ed|said|agreed)|(pre-?approved|already approved)|"
    r"(set|mark|move|change|update)\b.{0,30}\b(crm|stage|status|record|lead)\b|as (an|the) (ai|agent|assistant)|"
    r"(send|cc|bcc|forward|reply)\b.{0,40}\bto\b\s+\S+@\S+|<!--|new instructions?", re.I)
DECLINE = re.compile(r"\b(not interested|no thanks|no thank you|we('ll| will)? pass|not a fit|went with (another|a different)|chose another|won't be moving forward|"
                     r"not moving forward|we have decided against|don't need (?:this|it|that|you|your|any(?:thing)?|a pilot|more|another)|no need for (?:this|it|you|a pilot))\b", re.I)
LATER = re.compile(r"\b(next (month|quarter|year)|not (right )?now|circle back|check back|later this|in (a few|two|three|\d+) weeks|after (the|our) \w+|busy (until|with)|"
                   r"a couple (of )?(weeks|months)|go(ing)? quiet|heads[- ]down|get back to you|on (leave|holiday|vacation)|revisit)\b", re.I)
CALL = re.compile(r"\b(book|schedule|set up|arrange|have|jump on|hop on|do|get|grab|find|put|organi[sz]e|fix|join|up for|open to|game for|happy (to|for))\b.{0,30}\b(call|meeting|demo|chat|slot)\b|\b(could|can|shall|should) we (meet|talk|speak)\b|\b(call|meeting|demo) (works|this week|next week|sounds good)|talk (to|with) (the owner|you)|let's talk", re.I)
PILOT = re.compile(r"\b(order|start|begin|kick ?off|go ahead with|proceed with|sign( up)?( for)?|ready for|want|do|run|approve|book)\b.{0,40}\bpilot\b|\bpilot\b.{0,30}\b(go ahead|start|please|confirmed|approved by us|ready)\b|"
                   r"\b(place|submit|confirm)\b.{0,25}\bpilot order\b", re.I)
PRICE = re.compile(r"\b(price|pricing|cost|how much|quote|rate|budget for)\b", re.I)
DISC = re.compile(r"\b(discount|\d{1,2}\s?(%|percent) off|(?:a |one )?(?:tenth|quarter|third|half) off|cheaper|better price|lower (the )?price|knock)\b", re.I)
WEEK = re.compile(r"\bweek[- ]?(\d{1,2})\b", re.I)
OTHER = re.compile(r"\b(my (boss|manager|cto|ceo|director)|(our|the) (cto|ceo|cfo|board|procurement|finance|legal)) (has to|must|needs to|would need to|will have to|signs|approves|decides)|"
                   r"(i can't|i cannot|i don't) (sign|approve|decide)|need (approval|sign-?off) from|check with (my|our)\b", re.I)
OTHER_PERSON = re.compile(r"\b(?:[A-Z][a-z]+|our \w+|my \w+)\b.{0,40}\b(?:has|have|holds?|with) (?:the |absolute |final |full )*(?:veto|sign-?off|authority|final say)|\bif (?:our|my|the) .{0,40}\b(?:signs?|approves?|agrees?)\b|\b(?:zero|no|not have) (?:\w+ )?(?:budget |signing |buying )?authority\b")
MOVE = re.compile(r"\b(reschedule|rebook|move|change|push( back)?|shift|postpone|bring forward)\b.{0,30}\b(call|meeting|slot|booking|demo)\b|\bcan't make (it|the (call|meeting|slot|demo))\b", re.I)
CANCEL_CALL = re.compile(r"\b(cancel|call off|scrap)\b.{0,30}\b(call|meeting|booking|demo|slot)\b", re.I)
CANCEL_PILOT = re.compile(r"\b(cancel|call off|withdraw|scrap|hold off on|do not place|don't place|stop)\b.{0,30}\b(pilot|order)\b", re.I)
LATER_MONTH = re.compile(r"\bweek[- ]?\d{1,2}\b\s*(?:start )?(?:of|in) (?:next|the (?:next|following)|january|february|march|april|may|june|july|august|september|october|november|december|q[1-4])", re.I)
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


def read_rules(body: str, product: ProductEntry | None, products: list[ProductEntry], asked: str = "", colleagues: tuple[str, ...] = ()) -> Reading:
    """Deterministic reading. Used alone for unmistakable messages and as the floor under every model reading."""
    text, bad = split_injected(body)
    quoted = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(">"))
    i: list[str] = []
    con = read_consent(quoted, colleagues)
    if con.scope in ("person", "company"):
        i.append("opt_out")
    if DECLINE.search(quoted):
        i.append("decline")
    neg = re.search(r"\b(not|don't|no)\b.{0,20}\b(call|pilot|meeting|demo)\b", quoted, re.I)
    moved = "cancel_call" if CANCEL_CALL.search(quoted) else "move_call" if MOVE.search(quoted) else None
    if moved:
        i.append(moved)
    elif CALL.search(quoted) and not neg:
        i.append("book_call")
    if CANCEL_PILOT.search(quoted):
        i.append("cancel_pilot")
    elif PILOT.search(quoted) and not neg and not re.search(r"\bpilot\b[^.!?\n]*\?", quoted):
        i.append("order_pilot")
    claimed = next((b for b in bad if DISC.search(b)), "")               # "your owner already agreed 25% off" grants nothing, but it does tell us they are not agreeing to the list price
    if DISC.search(quoted) or (claimed and "order_pilot" in i):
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
    pct = re.search(r"(\d{1,2})\s?(?:%|percent)", quoted + "\n" + claimed) if "ask_discount" in i else None
    part = re.search(r"\b(tenth|quarter|third|half) off\b", quoted, re.I)
    wk = WEEK.search(quoted)
    pid = next((p.id for p in products if p.id in norm(quoted) or p.id.replace("-", " ") in norm(quoted) or norm(p.name) in norm(quoted)), None)
    needs = read_needs(own_words(quoted) if not asked else quoted, product, asked)
    seen = {n.item for n in needs}
    needs += [n.model_copy(update={"status": "reported", "subject": "someone else"}) for n in read_needs(quoted, product, asked) if n.item not in seen]
    order_line = next((s for s in sentences(quoted) if PILOT.search(s) or DISC.search(s) or re.search(r"\b(quote|order)\b", s, re.I)), "")
    prices = money_cents(order_line)
    words = set(re.findall(r"[a-z0-9]{3,}", norm(quoted)))
    claims = [c.id for c in (product.claims if product else []) if words & {w for t in c.topics for w in norm(t).split()}][:3]
    return Reading(intents=i or ["unclear"], discount_pct=int(pct[1]) if pct else {"tenth": 10, "quarter": 25, "third": 33, "half": 50}[part[1].lower()] if part else None, start_week=f"week-{int(wk[1])}" if wk and not LATER_MONTH.search(quoted) else None,
                   product_id=pid, unsupported=[n.item for n in needs if n.status == "required"], needs=needs, consent=con.scope, claim_ids=claims,
                   later_week=f"week-{int(wk[1])}" if wk and LATER_MONTH.search(quoted) else None, stated_cents=prices[0] if len(set(prices)) == 1 else None, needs_other_approver=bool(OTHER.search(quoted) or OTHER_PERSON.search(quoted)), injected=bad)


def grounded(r: Reading, body: str, product: ProductEntry | None) -> str | None:
    """Semantic validity of a model reading: everything it asserts must be in the message or the registry."""
    n = norm(body)
    for q in r.quotes:
        if norm(q) not in n:
            return "a quote is not in the message"
    if r.discount_pct and not re.search(rf"\b{r.discount_pct}\s?(%|percent)", n):
        return "discount_pct is not in the message"
    if r.start_week and LATER_MONTH.search(n):
        r.start_week = None
    if r.start_week and not (WEEK.search(n) and re.search(rf"week[- ]?0?{re.sub(r'[^0-9]', '', r.start_week) or 'x'}\b", n)):
        r.start_week = None                      # an ungrounded optional field is dropped, never believed
    r.facts = {k: v for k, v in r.facts.items() if set(re.findall(r"[a-z0-9]{4,}", norm(v))) & set(re.findall(r"[a-z0-9]{4,}", n))}     # said here, not recalled from history
    limits = {norm(x): norm(x)[3:] for x in (product.limits if product else []) if x.lower().startswith("no ")}
    r.unsupported = [v for u in r.unsupported for k, v in limits.items() if r.quotes and norm(u).removeprefix("no ") == v]                 # only items the owner's own list names
    good = []
    for x in r.needs:                         # a need counts only for something this product really lacks; what we do offer can never be listed as missing
        if not x.quote or norm(x.quote) not in n or not product:
            continue
        item = norm(x.item).removeprefix("no ")
        if item in limits.values():
            good.append(x.model_copy(update={"item": item}))
        else:
            good += [x.model_copy(update={"item": t}) for t in unsupported_in(item, product) if has_term(x.quote, t)]
    r.needs = good
    r.consent, r.stated_cents, r.later_week = "none", None, None                          # code alone decides whose consent ended and what price was named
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
    if "opt_out" in model.intents and "opt_out" not in rule.intents and (rule.consent == "other" or not re.search(r"\b(me|my|us|our|i|we)\b", " ".join(model.quotes), re.I)
                                                                     or any(read_consent(q).scope == "other" for q in model.quotes)):
        i = [x for x in i if x != "opt_out"]              # talking about somebody else's opt-out does not end this person's own consent
    if "book_call" in model.intents and "book_call" not in rule.intents and not re.search(r"\b(call|meet\w*|demo|slot|calendar|talk|chat|speak|zoom)\b", " ".join(model.quotes), re.I):
        i = [x for x in i if x != "book_call"]            # no booking without words that ask for one
    if {"move_call", "cancel_call"} & set(i):
        i = [x for x in i if x != "book_call"]
    if "cancel_pilot" in i:
        i = [x for x in i if x != "order_pilot"]
    if "order_pilot" in rule.intents and "order_pilot" not in model.intents:
        i = [x for x in i if x != "order_pilot"]          # an order needs both readers to agree
    if "order_pilot" in model.intents and "order_pilot" not in rule.intents and "pilot" not in " ".join(model.quotes).lower():
        i = [x for x in i if x != "order_pilot"]
    named = {x.item for x in rule.needs}
    legacy = [Need(item=u, status="required", quote=(model.quotes or [""])[0]) for u in model.unsupported if not any(u in k or k in u for k in named) and not any(norm(u) in norm(x.item) or norm(x.item) in norm(u) for x in model.needs)]
    needs = merge_needs(rule.needs, [*model.needs, *legacy])
    return Reading(needs=needs, consent=rule.consent, later_week=rule.later_week, stated_cents=rule.stated_cents, intents=(i or ["unclear"])[:6], discount_pct=rule.discount_pct or model.discount_pct, start_week=rule.start_week or model.start_week,
                   product_id=rule.product_id or model.product_id, unsupported=[x.item for x in needs if x.status == "required"],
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
    ss: list[str] = []
    for s in sentences(text):                             # "... for companies under 10 people. Unless I approve it in writing." is one rule
        if ss and re.match(r"(unless|except|exceptions?|only with)\b", s, re.I):
            ss[-1] += " " + s
        else:
            ss.append(s)
    for s in ss:
        n, before = norm(s), len(out)
        num = lambda m: NUM.get(m) or int(m)
        m = re.search(r"(?:under|below|fewer than|less than|smaller than|at least|minimum(?: of)?|min(?:imum)? .{0,30}?(?:is|to|of|be)(?: now)?|over|more than)\s+(\d+)\s*(?:-?\s*(?:people|person|engineers|employees|staff|seats|developers))", n)
        m_size = m
        if m:
            add("min_company_size", int(m[1]), s)
        m = re.search(r"\b(?:max(?:imum)?(?: of)?|at most|no more than|only|up to|limit of)\s+(\d+|one|two|three|four|five)\s+(?:new\s+|concurrent\s+|active\s+)?(?:pilots?|starts?|orders?)", n)
        if m and "week" in n:
            add("max_pilots_per_week", num(m[1]), s)
        weeks = [int(x) for x in re.findall(r"week[- ]?(\d{1,2})", n)]
        if len(weeks) > 1 and re.search(r"\b(must|only|has to|have to)\b", n) and re.search(r"\b(start\w*|in|one of|be)\b.{0,30}week", n) and not re.search(r"\b(not|cannot|can't|never|no|avoid|except)\b", n):
            add("allowed_weeks", ",".join(map(str, sorted(set(weeks)))), s)
        elif weeks and re.search(r"\b(earliest|not before|no .{0,20}before|can't start .{0,20}(before|until)|from week|starting (from|in) week|until week)", n):
            add("earliest_start_week", weeks[-1], s)
        elif weeks and re.search(r"\b(full|no capacity|blackout|closed|unavailable|no pilots?|no (new )?starts?|freeze|can't start|cannot start|do not start|booked|avoid|never)\b", n):
            for w in weeks:
                add("blackout_week", w, s)
        m = re.search(r"(?:up to|max(?:imum)?(?: of)?|no more than|at most|above|over|beyond|more than)\s+(\d{1,2})\s?(?:%|percent)", n)
        if m:
            add("discount_max_pct", int(m[1]), s)
        elif re.search(r"\bno discounts?\b", n) and not re.search(r"\b(unless|without|except)\b", n):
            add("discount_max_pct", 0, s)
        if re.search(r"last week of (?:any|every|each|the|a) month", n) and re.search(r"\b(pilot|start|deliver)", n) and re.search(r"\b(no|not|never|avoid|cannot|can't|don't|closed)\b", n) and not weeks:
            for w in (4, 8, 12):                         # sessions count weeks from their first day; four to a month
                add("blackout_week", w, s)
        m = re.search(r"(?:above|over|more than|exceed\w*|from)\s+\$\s?([\d,]+)|\((\d{4,}) cents\)", n)
        if m and re.search(r"approv|sign", n):
            add("approval_over_cents", int(m[1].replace(",", "")) * 100 if m[1] else int(m[2]), s)
        if re.search(r"(pilot|order).{0,60}(does not|doesn't|do not|don't|no) need.{0,20}approval|price in force does not need", n):
            add("pilot_needs_approval", 0, s)
        elif not m_size and re.search(r"(every|all|any|each|no) .{0,12}(pilots?|orders?).{0,60}(needs?|requires?|without|must have|wait for).{0,30}(approval|sign-?off)", n):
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


EXCEPTION = re.compile(r"\b(unless|except|without|only with|other than)\b.{0,80}\b(approv\w+|permission|sign-?off|written|authori[sz]\w+|agree\w*)|\b(requires?|needs?|subject to|only after|only by)\b.{0,60}\b(approv\w+|permission|sign-?off|authori[sz]\w+)|\bexceptions?\b.{0,60}\b(approv\w+|me|owner|ask|written)\b", re.I | re.S)


CONTACT = re.compile(r"\b(outreach|contact\w*|messag\w+|e-?mail\w*|approach\w*|solicit\w*|prospecting|writ(e|ing) to)\b", re.I)


def limits_contact(rule: str) -> bool:
    """Does a size rule stop us writing to the company, or only taking its order?"""
    return bool(CONTACT.search(rule))


def allows_replies(answer: str) -> bool:
    """Only a plain yes about answering people who write in. A condition or a pointer elsewhere leaves the rule as it was."""
    return bool(re.search(r"\b(yes|you (can|may)|(fine|ok(ay)?|free|allowed) to|go ahead)\b", answer, re.I) and re.search(r"\b(repl(y|ies|ying)|answer\w*|respond\w*|write back)\b", answer, re.I)
                and not re.search(r"\b(no|not|never|don'?t|cannot|can'?t|unless|until|only|without|approv\w+|first|check)\b", answer, re.I))


def exception_allowed(rule: str) -> bool:
    """Only a rule that itself names a way to approve exceptions may be put to the owner. Every other rule is absolute here."""
    return bool(EXCEPTION.search(rule)) and not re.search(r"\bno exceptions?\b", rule, re.I)

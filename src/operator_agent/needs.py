"""What a customer says about a capability we do not offer. A mention is not a requirement: polarity, subject and source are read before anyone is turned away."""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel

from .registry import ProductEntry
from .truth import has_term, norm, unsupported_in

# required: they cannot buy without it. excluded: they say they do not need it. claim_warning: they tell us not to claim it. reported: someone else said we have it.
# question / mention / conflict: it is not clear whether they need it, so they are asked before anything is refused.
Status = Literal["required", "excluded", "optional", "conditional", "claim_warning", "reported", "question", "mention", "conflict"]
UNCLEAR = ("question", "mention", "reported", "conflict")


class Need(BaseModel):
    item: str
    status: Status
    quote: str = ""
    subject: str = "customer"       # who the statement is about or attributed to


NEG = r"(?:not|n't|never|no longer|cannot|nor|neither|hardly)"
NEEDS = re.compile(r"\b(needs?|needed|requires?|required|requirements?|must(?:-haves?)?|mandatory|mandates?|ha(?:s|ve) to|essential|necessary|insists?|non-?negotiable|deal-?breakers?|prerequisite|oblig\w+|compulsory|conditional on|"
                   r"only (?:buy|sign|work|proceed|go ahead|consider)|(?:can|could|will|would) only)\b|\bbefore\b.{0,40}\b(?:proceed|start|sign|go ahead|move|begin)|\bor (?:else )?we (?:can't|cannot|walk|won't)|\botherwise we\b", re.I)
DOUBLE = re.compile(rf"\b(?:can't|cannot|can not|could not|couldn't|won't|will not|would not|wouldn't|unable to|never|impossible to|not able to|no way (?:we|to))\b.{{0,50}}\b(?:without|unless|skip|waive|do without|drop)\b|"
                    r"\bunless\b.{0,60}\b(?:can't|cannot|won't|no deal|not)\b|\bnot (?:optional|negotiable|something we can (?:skip|waive|drop))\b|\bno way around\b|\bnothing (?:moves|happens|starts) without\b|"
                    r"\b(?:isn't|is not|not) (?:un\w+|something we don't need)\b|\bwithout\b.{3,60}\b(?:won't|can't|cannot|will not|not able|unable|impossible|no deal)\b|(?:not true|wrong|incorrect|untrue) that we (?:don't|do not) (?:need|require)", re.I)
EXCLUDED = re.compile(rf"{NEG}\W+(?:\w+\W+){{0,3}}?(?:need|require|care|asking|ask|insist|looking for|expect|want|depend|matter|use)\w*|\bno need\b|\bno (?:requirement|obligation|interest)\b|"
                      rf"{NEG}\W+(?:\w+\W+){{0,2}}?(?:required|needed|necessary|requirement|mandatory|relevant|applicable|important|in scope|deal-?breaker|subject to|covered by|regulated|must-have|essential)\b|"
                      r"\bmeans? (?:nothing|little) to\b|\bcouldn't care less\b|\b(?:irrelevant|out of scope|unnecessary|overkill|waived|dropped)\b|\b(?:fine|ok|okay|happy|comfortable|do|live|manage|go ahead|proceed|start|good) without\b|\bnever mind\b|\bskip (?:the|all|any|that)\b|\bforget (?:about )?(?:the )?|\binstead of\b|\brather than\b", re.I)
OPTIONAL = re.compile(r"\b(nice[- ]to[- ]have|bonus|optional|preferabl[ey]|preferred|would be (?:good|nice|great|lovely|a plus)|ideally|a plus|eventually|some ?day|one day|in (?:the )?future|down the (?:road|line)|wish ?list)\b", re.I)
CLAIM = re.compile(r"\b(claim(?:s|ing|ed)?|pretend\w*|advertis\w*|assert\w*|promis\w*|suggest\w*|imply|implies|boast\w*|(?:put|list|print|show|write|mention) .{0,40}\bon your|say(?:s|ing)? (?:you|they|it)|tell(?:s|ing)? (?:us|me) (?:you|they))\b", re.I)
AGAINST = re.compile(r"\b(reject|refuse|disqualif\w*|do not|don't|never|avoid|won't|will not|stop|unless|without|walk away|only when|if they only|careful)\b", re.I)
HEARSAY = re.compile(r"\b(told|heard|read somewhere|sa(?:ys?|id)|claim(?:s|ed)|mentioned|according to|apparently|rumou?r|wrote|reckons?|thinks?|believes?)\b", re.I)
ABOUT_US = re.compile(r"\b(you|your|yours|the product|the vendor|verified)\b", re.I)
OURSELVES = re.compile(r"\b(we|our|us|i)\b", re.I)
IF = re.compile(r"\b(if|should we|in case|once|when(?:ever)?|as soon as|depending)\b", re.I)
TAKEBACK = re.compile(r"\b(scratch that|strike that|ignore that|forget (?:that|it)|never mind(?: that)?|(?:that|this|it)(?: requirement| one)?(?:'s| is| was| has been)? (?:no longer|not) (?:needed|required|necessary|a requirement|the case|applicable)|"
                      r"(?:that|this|the) requirement (?:is|was|has been) (?:dropped|waived|removed|lifted)|(?:we|i) (?:no longer|don't|do not) (?:actually )?need (?:it|that|them|either|any of (?:it|that|those))|no longer (?:need|require)s? (?:it|that|them)|neither (?:is|one is) (?:needed|required))\b|^\W*not (?:needed|required|necessary)\b", re.I)
QUOTED = re.compile(r"[\"“]([^\"”]{8,})[\"”]")
SPLIT = re.compile(r";|(?<=\)),\s*|\s+[-–—]+\s+|,?\s+(?:but|however|although|though|whereas|yet|while)\s+|,\s*(?:just|only|rather|instead)\s+|(?:,\s*|\s+)and\s+(?=(?:we|it|i|they|you)?\s*(?:do not|don't|does not|doesn't|no longer|never|will|would|must|also need|need|require|can|have|has)\b)", re.I)


def _status(clause: str, term: str, sentence: str, asked: str) -> tuple[Status, str]:
    n = norm(clause).replace("’", "'")
    at = n.find(norm(term))
    pre = n[:at] if at >= 0 else n
    said = next((q for q in QUOTED.findall(sentence) if has_term(q, term)), None)
    if (CLAIM.search(pre) or re.search(r"\bon your (?:web ?site|page|deck|brochure|slides)\b", n)) and AGAINST.search(n):
        return "claim_warning", "us"
    if said and HEARSAY.search(sentence):
        return "reported", "someone else"
    if HEARSAY.search(pre) and ABOUT_US.search(pre[HEARSAY.search(pre).end():] if HEARSAY.search(pre) else "") and not (NEEDS.search(n) and OURSELVES.search(n)):
        return "reported", "someone else"
    if DOUBLE.search(n):
        return "required", "customer"
    if re.search(r"\bnot\s+(?:a |an |the |any )?$", pre) or EXCLUDED.search(n):
        return "excluded", "customer"
    if OPTIONAL.search(n):
        return "optional", "customer"
    need = NEEDS.search(n)
    if IF.search(pre) and not re.search(r"\bonly\b.{0,40}\bif\b", n) and (need or not sentence.rstrip().endswith("?")):
        return "conditional", "customer"
    if need or re.search(r"\bonly\b.{0,40}\bif\b", n):
        return "required", "customer"
    if sentence.rstrip().endswith("?"):
        return ("required", "customer") if NEEDS.search(sentence) and OURSELVES.search(sentence) else ("question", "customer")
    if asked and re.search(r"\b(need|requir|must|mandatory|deploy|security|artifact|sign off|before)", asked, re.I):
        return "required", "customer"               # a bare list given as the answer to "what do you require?"
    if re.search(r"\bconfirm\b", n):
        return "question", "customer"
    return "mention", "customer"


def read_needs(text: str, product: ProductEntry | None, asked: str = "", extra: tuple[str, ...] = ()) -> list[Need]:
    """Every capability on the not-offered side that the text names, with the last statement about it winning."""
    if not product:
        return []
    out: dict[str, Need] = {}
    for s in [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text) if x.strip()]:
        parts = [c for c in SPLIT.split(s) if c and c.strip()]
        for c in parts:
            if TAKEBACK.search(c) and not unsupported_in(c, product):       # "scratch that" takes back what was just said to be needed
                for k, v in out.items():
                    if v.status in ("required", "question", "mention"):
                        out[k] = Need(item=k, status="excluded", quote=s[:300])
                continue
            for t in [*unsupported_in(c, product), *[x for x in extra if has_term(c, x)]]:
                st, who = _status(c, t, s, asked)
                if st == "mention" and re.search(r"\b(?:does|do|is|are)\W*(?::.*)?$", c.strip(), re.I) and any(v.status == "excluded" and v.quote == s[:300] for v in out.values()):
                    st = "required"                   # "X doesn't matter, but Y does"
                old = out.get(t)
                if old and old.status == "required" and st in ("question", "mention", "optional", "conditional"):
                    continue                          # "we need X. Do you have X?" is one requirement, not a doubt about it
                out[t] = Need(item=t, status=st, quote=s[:300], subject=who)
    return list(out.values())


def merge_needs(rule: list[Need], model: list[Need]) -> list[Need]:
    """Code and model read separately. A clear disagreement about need is kept as a conflict and put to the customer; the model alone cannot clear a stated requirement."""
    out = {n.item: n for n in rule}
    for m in model:
        k = next((t for t in out if has_term(m.item, t) or has_term(t, m.item)), None)
        if k is None and m.quote:                          # the model used the owner's umbrella phrase for it; the customer's own word is kept, once
            said = [t for t in out if has_term(m.quote, t)]
            if any(out[t].status == m.status for t in said):
                continue
            k = next((t for t in said if out[t].status in UNCLEAR), None)
        if k is None:
            out[norm(m.item)] = m
        elif out[k].status in UNCLEAR and m.status not in UNCLEAR:
            out[k] = m.model_copy(update={"item": k})
        elif {out[k].status, m.status} == {"required", "excluded"}:
            out[k] = out[k].model_copy(update={"status": "conflict"})
    return list(out.values())


MUST = re.compile(r"\b(yes|must|mandatory|required?|need|essential|deal-?breaker|non-?negotiable|can't (?:go|proceed|buy|move)|cannot (?:go|proceed|buy|move))\b", re.I)
SKIP = re.compile(r"\b(no|not (?:a must|required|needed|essential|necessary|a deal-?breaker)|(?:don't|do not) need|without it|go ahead|nice[- ]to[- ]have|optional|fine)\b", re.I)


def settle(answer: str | None, items: list[str], product: ProductEntry) -> Status:
    """Their answer to "is this a must-have?". Anything that is not plainly one or the other stays a question."""
    if not answer:
        return "question"
    got = {n.status for n in read_needs(answer, product, asked="is it a must") if any(has_term(n.item, i) or has_term(i, n.item) for i in items)}
    if "required" in got:
        return "required"
    if got and got <= {"excluded", "optional", "claim_warning"}:
        return "excluded"
    if got:
        return "question"
    a = norm(answer).replace("’", "'")
    if DOUBLE.search(a):
        return "required"
    no, yes = SKIP.search(a), MUST.search(a)
    return "excluded" if no and not (yes and yes.start() < no.start()) else "required" if yes and not no else "question"


def as_facts(ns: list[Need], person: str, source: str) -> list[tuple[str, dict[str, Any]]]:
    return [(f"need:{n.item}:{person}", {"status": n.status, "subject": n.subject, "quote": n.quote[:200], "said_by": person, "from": source}) for n in ns]

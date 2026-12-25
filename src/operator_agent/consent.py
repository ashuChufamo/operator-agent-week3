"""Who asked not to be contacted: the writer, their whole company, or somebody else being talked about."""
from __future__ import annotations

import re
from dataclasses import dataclass

OPT = re.compile(r"\b(remov(?:e|ing) (?:all|both|every one|any) of us\b|unsubscribed?|opt(?:ed|ing)?( me| us)?[- ]?out|remov(?:e|ing) (me|us|my|our)\b|tak(?:e|ing) (me|us|my|our)\b.{0,20}\boff|(?:strike|drop|delete|scrub) me from|(?:want|like) (?:to be )?(?:off|out of|removed from) (?:this|your|the) (?:mailing )?list|stop (emailing|writing|contacting|messaging|sending)|"
                 r"(do not|don't|please don't|never) (contact|e-?mail|write|message|call|reach out)|leave (me|us) alone|no more (e-?mails|messages|contact)|(lose|delete|erase) (my|our) (e-?mail|address|details|contact))", re.I)
NOUN = re.compile(r"\bopt[- ]?out (process|polic\w+|mechanism|option|clause|link|period|rate|rules?|flow|feature|handling|of (the )?(telemetry|training|analytics|data))\b", re.I)
DENIED = re.compile(r"\b(have not|haven't|has not|hasn't|did not|didn't|never|not) (yet )?(actually )?(opted[- ]out|unsubscribed|asked to be removed)|\b(do not|don't|please don't) (unsubscribe|remove|opt|take) (me|us)|\bby mistake\b|\bno need to (unsubscribe|remove)", re.I)
NOBODY = re.compile(r"\b(?:no(?:body| one)|none of us) (?:at|in|from|here)\b.{0,60}\b(?:contacted|e-?mailed|messaged|called|written to)\b", re.I)
COMPANY = re.compile(r"\b(any(one|body) (at|in|from|here|else)|no(body| one) (at|in|from|here)|every(one|body) (at|in|here)|all of us|any of us|(whole|entire) (company|team|organi[sz]ation|firm|business)|"
                     r"(our|the|this) (company|organi[sz]ation|firm|business)|company[- ]wide|organi[sz]ation[- ]wide|any of our (staff|people|team|employees))\b", re.I)
DID = r"(?:opted[- ]out|unsubscribed|(?:has |have )?asked (?:you |us )?(?:not to be|to be (?:removed|left)|to stop)|do(?:es)?(?: not|n't) want (?:to be|any|your|more)|wants (?:out|to be (?:left|removed))|(?:has |have )?said (?:no more|to stop))"
OTHERS = re.compile(rf"\b(?:(?!(?:I|We|Please|Also|And|But|So|Just)\b)[A-Z][\w'-]+(?: [A-Z][\w'-]+)?|[Ss]he|[Hh]e|[Tt]hey|[Mm]y (?:colleague|boss|manager|\w+ lead)|[Oo]ur \w+|[Aa] colleague)(?: \w+){{0,2}}? {DID}")
OBJECT = re.compile(r"\b(?:contact|e-?mail|write to|message|call|reach out to|remove|unsubscribe|emailing|contacting|messaging)\s+((?!Me|Us|You|Anyone)[A-Z][a-z'-]+)")
SELF = re.compile(r"\b(?:contact|e-?mail|write(?: to)?|message|call|reach out to|remove(?: all of| both of)?|take|unsubscribe|stop|emailing|contacting|messaging|leave|opt)\s+(?:me|us|my|our)\b", re.I)
ELSEWHERE = re.compile(r"\b(?:people|customers|users|subscribers|clients|they|someone|folks|readers)\b.{0,30}\b(?:unsubscrib\w+|opt\w*[ -]out)|\b(?:unsubscrib\w+|opt\w*[ -]out)\b.{0,20}\b(?:from|of) (?:our|my)\b", re.I)
BACK = re.compile(r"\b(opt|sign|add|subscribe) me (back )?(in|up)\b|\bresubscribe\b|\byou (can|may) (contact|email|write to) me again\b", re.I)


@dataclass(frozen=True)
class Consent:
    scope: str = "none"         # none | person | company | other
    quote: str = ""
    name: str = ""              # whose opt-out was mentioned, when it is not the writer's


def own_words(body: str) -> str:
    """The writer's own text: replies quoted below, forwarded parts and quoted speech are somebody else's."""
    body = re.split(r"\n\s*(?:On .{4,80} wrote:|-{2,}\s*(?:Original|Forwarded) [Mm]essage|From: )", body)[0]
    lines = [l for l in body.splitlines() if not l.lstrip().startswith(">")]
    return re.sub(r"[\"“][^\"”]{12,}[\"”]", " ", "\n".join(lines))


def read_consent(body: str, colleagues: tuple[str, ...] = ()) -> Consent:
    other = Consent()
    for s in [x.strip() for x in re.split(r"(?<=[.!?;])\s+|\n+|\s+[-–—]+\s+", own_words(body)) if x.strip()]:
        t = s.replace("’", "'")
        if not OPT.search(t) and not OTHERS.search(t) and not NOBODY.search(t) or DENIED.search(t):
            continue
        if NOUN.search(t) and not re.search(r"\b(me|us)\b", t, re.I):
            continue
        if ELSEWHERE.search(t) and not SELF.search(t):          # talking about their own newsletter or users
            continue
        m = OTHERS.search(t)
        obj = OBJECT.search(t)
        if m or (obj and not SELF.search(t)):
            who = next((c for c in colleagues if re.search(rf"\b{re.escape(c.split()[0])}\b", t)), obj[1] if obj else m[0].split()[0] if m else "")
            rest = t[:m.start()] + t[m.end():] if m else ""
            if not (rest and re.search(r"\b(me|us|I|we)\b", rest) and OPT.search(rest)):       # "She opted out, and please remove me too" is both
                other = Consent("other", s[:300], who)
                continue
        return Consent("company" if COMPANY.search(t) else "person", s[:300])
    return other

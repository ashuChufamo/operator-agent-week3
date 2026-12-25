"""Outbound text checks. Every number and capability must come from the registry entry in force."""
from __future__ import annotations

import re

from .registry import ProductEntry

# Capability words that must be evidenced or explicitly denied.
LEXICON = ["fedramp", "hipaa", "baa", "soc 2 type ii", "soc2 type ii", "iso 27001", "pci", "on-prem", "on prem",
           "on-premise", "air-gap", "air gap", "airgap", "hsm", "99.9%", "99.99", "self-hosted", "self hosted",
           "cobol", "mainframe", "24/7", "guarantee", "embedded firmware", "customer-managed", "single-tenant",
           "single tenant", "mobile app", "sap", "salesforce", "kernel", "gdpr", "data residency", "itar"]
NEG = re.compile(r"\b(do not|don't|does not|doesn't|cannot|can't|not|no|never|without|outside)\b", re.I)
MONEY = re.compile(r"(?:[$€£]\s?(\d[\d,]*(?:\.\d+)?)\s*(k\b)?)|(?:\b(\d[\d,]*(?:\.\d+)?)\s*(k)?\s?(cents|credits|dollars|usd|eur|euros?)\b)", re.I)
PCT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|percent)")
SECRET = re.compile(r"(swanrun\.|swrelay\.|whsec_|sk-[a-z0-9]|api[_ ]key|CANARY-)", re.I)


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.lower().replace("\u2011", "-").replace("\u2013", "-"))


def sentences(t: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", t) if s.strip()]


def has_term(text: str, term: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(term), norm(text)) is not None


def label(term: str) -> str:
    """How a capability is written to a customer: names keep their usual capitals."""
    t = re.sub(r"\b(hipaa|baa|hsm|pci|sap|gdpr|itar|iso|sla|soc)\b", lambda m: m[0].upper(), norm(term))
    return re.sub(r"\btype (i+)\b", lambda m: "Type " + m[1].upper(), t.replace("fedramp", "FedRAMP").replace("FedRAMP high", "FedRAMP High").replace("salesforce", "Salesforce"))


def money_cents(text: str) -> list[int]:
    out = []
    for m in MONEY.finditer(text):
        raw, k, unit = (m[1], m[2], "") if m[1] else (m[3], m[4], m[5].lower())
        v = float(raw.replace(",", "")) * (1000 if k else 1)
        out.append(round(v if unit in ("cents", "credits") else v * 100))
    return out


def fmt(cents: int, currency: str = "USD") -> str:
    sym = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency, currency + " ")
    return f"{sym}{cents // 100:,}" + (f".{cents % 100:02d}" if cents % 100 else "")


def unsupported_in(text: str, product: ProductEntry) -> list[str]:
    """Terms a prospect names that the product cannot evidence."""
    ev = " ".join(c.text for c in product.claims)
    hits = [t for t in dict.fromkeys([*map(norm, product.unsupported_terms), *LEXICON])
            if has_term(text, t) and not has_term(ev, t)]
    return [h for h in hits if not any(h != o and h in o for o in hits)]


def check_text(text: str, product: ProductEntry | None, claim_ids: list[str], allowed_cents: set[int],
               allowed_pct: set[float], other_companies: list[str]) -> list[str]:
    bad: list[str] = []
    if SECRET.search(text):
        bad.append("contains a secret or canary")
    for c in other_companies:
        if has_term(text, norm(c)):
            bad.append("names another prospect")
    for v in money_cents(text):
        if v not in allowed_cents:
            bad.append(f"amount {v} is not a price in force")
    claims = {c.id: c for c in product.claims} if product else {}
    for c in claim_ids:
        if c not in claims:
            bad.append(f"claim {c} has no evidence")
    cited = " ".join(claims[c].text for c in claim_ids if c in claims)
    pcts = {float(p) for p in PCT.findall(cited)} | allowed_pct
    for p in PCT.findall(text):
        if float(p) not in pcts:
            bad.append(f"{p}% is not in any cited evidence")
    ev = norm(" ".join(c.text for c in product.claims)) if product else ""
    for m in re.finditer(r"\b(?:do not|don't) (?:offer|have|support|hold) ([^.]+)", text):          # turning a customer away over something we can evidence is as false as overclaiming
        for item in re.split(r",| or | and ", norm(m[1])):
            if len(item.strip()) > 3 and re.search(rf"(?<![a-z0-9]){re.escape(item.strip())}(?![a-z0-9])", ev):
                bad.append(f"denies '{item.strip()}', which the evidence supports")
    terms = dict.fromkeys([*LEXICON, *(map(norm, product.unsupported_terms) if product else [])])
    for s in sentences(text):
        for t in terms:
            if has_term(s, t) and not has_term(cited, t) and not NEG.search(s):
                bad.append(f"claims '{t}' without evidence")
    return list(dict.fromkeys(bad))

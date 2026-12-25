"""Builds validated owner and product entries from the owner's own pages. No price or no evidence means not sellable."""
from __future__ import annotations

import re
from typing import Any

from .interpret import read_owner
from .registry import Claim, Constraint, Lineage, OwnerEntry, Price, ProductEntry, Rule


def _cents(label: str, text: str) -> int | None:
    m = re.search(label + r"[^.$\d]{0,40}(?:\$\s?([\d,]+)[^()\d]{0,12})?\((\d+) cents\)", text, re.I)
    if m:
        return int(m[2])
    m = re.search(label + r"[^.$\d]{0,40}\$\s?([\d,]+)", text, re.I)
    return int(m[1].replace(",", "")) * 100 if m else None


def claims_from(text: str, at: str) -> tuple[list[Claim], list[str], list[str]]:
    claims, limits, terms = [], [], []
    for m in re.finditer(r"-\s*(ev-[\w-]+):\s*(.+)", text):
        body, _, note = m[2].partition("NOTE:")
        body = body.strip()
        words = [w for w in re.findall(r"[a-z0-9]{3,}", (m[1][3:].replace("-", " ") + " " + body).lower())
                 if w not in ("the", "and", "with", "every", "for", "per", "from", "our", "are", "that")]
        claims.append(Claim(id=m[1], text=body.rstrip(".") + ".", evidence=f"evidence-catalogue#{m[1]}", measured=at, topics=list(dict.fromkeys(words))))
        if note:
            text += "\n" + note
    for m in re.finditer(r"(?:do not (?:claim|hold|support|offer)|not (?:hold|support|offer))\s+([^.\n]+)", text, re.I):
        for t in re.split(r",\s*(?:or\s+)?|\s+or\s+", m[1]):
            t = re.sub(r"\b(support|deployment|a|an|the|dedicated|sla)\b", " ", t, flags=re.I)
            t = re.sub(r"\s+", " ", t).strip(" .").lower()
            if 2 < len(t) < 60:
                terms.append(t)
                limits.append(f"No {t}")
    return claims, list(dict.fromkeys(limits)), list(dict.fromkeys(terms))


def import_pages(pages: dict[str, str], base: OwnerEntry, name: str, goal: dict[str, str], at: str) -> tuple[OwnerEntry, list[ProductEntry]]:
    brief = "\n".join(t for i, t in pages.items() if "brief" in i) or "\n".join(pages.values())
    everything = "\n".join(pages.values())
    claims, limits, terms = claims_from(everything, at)
    products = []
    for m in re.finditer(r"-\s*(product-[\w-]+|[a-z][\w-]*):\s*([^(\n.]+?)\s*\(([^)]*)\)\.?\s*([^\n]*)", brief):
        pid, pname, desc, rest = m[1], m[2].strip(), m[3].strip(), m[4]
        if pid.startswith("ev-"):
            continue
        pilot = _cents(r"pilot price", rest) or _cents(r"\bprice", rest)
        if not pilot:
            continue            # fail closed: a product without a readable price is not offered
        products.append(ProductEntry(
            id=pid, version=1, status="live", owner="session-owner", name=pname, delivers=desc[:1].upper() + desc[1:] + ".", for_whom="teams the owner lists in the CRM",
            fit_signs=[], price=Price(pilot_cents=pilot, full_cents=_cents(r"(?:full|quarterly|annual)[^:$]*", rest), currency="USD", unit="per pilot"),
            pilot_terms="as stated in the owner's brief", claims=claims, limits=limits, unsupported_terms=terms, capacity_per_week=99, lead_time="as confirmed by the owner",
            delivery_channel="factory-v1", lineage=Lineage(changed_by="owner pages", reason="session import", effective_at=at)))
    rules = [Rule(id=f"R{m[1]}", text=m[2].strip(), owner="session-owner", scope="business", enforced_by="executor")
             for m in re.finditer(r"^\s*R(\d+)\.\s*(.{10,})$", everything, re.M)]
    cons: list[Constraint] = [c for i, t in pages.items() if "evidence" not in i for c in read_owner(t, f"page:{i}") if c.type != "other"]
    owner = OwnerEntry.model_validate({**base.model_dump(), "id": "session-owner", "version": 1, "name": name, "goal": goal.get("text") or base.goal,
                                       "measure": goal.get("measure") or base.measure, "rules": [r.model_dump() for r in rules] if len(rules) >= 10 else
                                       [r.model_dump() for r in base.rules], "constraints": [c.model_dump() for c in cons],
                                       "first_messages_per_day": None, "lineage": {"changed_by": "owner pages", "reason": "session import", "effective_at": at}})
    return owner, products

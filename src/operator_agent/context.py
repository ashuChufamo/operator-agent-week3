"""Rebuilds each agent's context from its registry recipe. Pinned facts are never summarised or silently dropped."""
from __future__ import annotations

import json
from typing import Any

from .gateway import est_tokens
from .registry import AgentEntry
from .truth import fmt


class ContextOverflow(RuntimeError):
    """Pinned facts do not fit: the task must be segmented or handed to a person, never truncated."""


def clip(text: str, tokens: int) -> str:
    return text if est_tokens(text) <= tokens else text[: tokens * 4 - 24].rsplit(" ", 1)[0] + " […cut, stored]"


def segments(text: str, tokens: int) -> list[str]:
    """Lossless split of a long inbound message; every segment is read."""
    n, out, cur = tokens * 4, [], ""
    for para in text.replace("\r", "").split("\n"):
        while len(para) > n:
            out, cur, para = out + ([cur] if cur else []) + [para[:n]], "", para[n:]
        if len(cur) + len(para) + 1 > n:
            out.append(cur)
            cur = para
        else:
            cur = f"{cur}\n{para}" if cur else para
    return [s for s in out + [cur] if s.strip()] or [""]


class ContextBuilder:
    def __init__(self, op: Any) -> None:
        self.op, self.s = op, op.s

    def build(self, run: str, agent: AgentEntry, lead: str | None, person: str | None, inbound: str = "") -> tuple[list[tuple[str, str]], dict[str, int]]:
        blocks, sizes = [], {}
        if any(b.source == "memory" for b in agent.context) and "prospect" not in agent.memory_read:
            raise PermissionError(f"{agent.id} may not read prospect memory")
        for b in agent.context:
            text = getattr(self, f"_{b.source}")(run, lead, person, inbound, b.budget_tokens)
            if est_tokens(text) > b.budget_tokens:
                if b.pinned:
                    raise ContextOverflow(f"{b.source}: {est_tokens(text)} > {b.budget_tokens}")
                text = clip(text, b.budget_tokens)
            blocks.append((b.source, text))
            sizes[b.source] = est_tokens(text)
        return blocks, sizes

    def _owner_rules(self, run, lead, person, inbound, n):
        o = self.op.owner(run)
        return "\n".join(f"{r.id} {r.text}" for r in o.rules) + "".join(f"\n[{c.type}={c.value}] {c.quote}" for c in o.constraints)

    def _terms(self, run, lead, person, inbound, n):
        """The pilot agent's view of the owner's rules: only the machine-enforced constraints."""
        return "\n".join(f"{c.type}={c.value}: {c.quote}" for c in self.op.owner(run).constraints) or "no extra constraints"

    def _product(self, run, lead, person, inbound, n):
        L = self.s.one("SELECT product_id FROM leads WHERE run_id=? AND lead_id=?", run, lead) if lead else None
        ps = [self.op.product(run, L["product_id"])] if L and L["product_id"] else self.op.products(run)
        return "\n".join(f"{p.id} v{p.version} ({p.status}): {p.name}. {p.delivers} Pilot {fmt(p.price.pilot_cents, p.price.currency)} {p.price.unit}. "
                         f"Terms: {p.pilot_terms}" for p in ps if p)

    def _claims(self, run, lead, person, inbound, n):
        L = self.s.one("SELECT product_id FROM leads WHERE run_id=? AND lead_id=?", run, lead) if lead else None
        p = self.op.product(run, L["product_id"] if L else None)
        return ("\n".join(f"{c.id}: {c.text}" for c in p.claims) + "\nNOT offered: " + "; ".join(p.limits)) if p else ""

    def _lead(self, run, lead, person, inbound, n):
        L = self.s.one("SELECT * FROM leads WHERE run_id=? AND lead_id=?", run, lead)
        return f"{L['company']}, {L['size']} people, stage {L['stage']}" if L else ""

    def _person(self, run, lead, person, inbound, n):
        p = self.s.one("SELECT * FROM people WHERE run_id=? AND person_id=? AND lead_id=?", run, person, lead)
        return f"{p['name']} ({p['role']})" if p else ""

    def _commitments(self, run, lead, person, inbound, n):
        rows = self.s.all("SELECT * FROM commitments WHERE run_id=? AND lead_id=? AND status IN ('open','intended') ORDER BY created_v,id", run, lead)
        full = "\n".join(f"{c['id']} [{c['type']}] {c['terms']} | due {c['due_v'] or 'none'} | by {c['agent']}" for c in rows)
        if est_tokens(full) <= n:
            return full
        # Tighter packing keeps every obligation: id, type, due. Full terms stay in the store.
        return "\n".join(f"{c['id'][:8]} {c['type']} {clip(c['terms'], 12)} due {(c['due_v'] or '-')[:10]}" for c in rows)

    def _recent_messages(self, run, lead, person, inbound, n):
        """Newest first until the budget is spent; older ones survive as source-linked facts in memory."""
        if "history" in self.op.disabled:
            return ""
        out, used = [], 0
        for m in self.s.all("SELECT * FROM messages WHERE run_id=? AND lead_id=? ORDER BY id DESC LIMIT 40", run, lead):
            line = f"#{m['id']} {m['at_v'][:10]} {'them' if m['direction'] == 'in' else 'us'} ({m['person_id']}): {m['body']}"
            if used + est_tokens(line) > n:
                break
            out.append(line)
            used += est_tokens(line) + 1
        return "\n".join(reversed(out))

    def _memory(self, run, lead, person, inbound, n):
        if "memory" in self.op.disabled:
            return ""
        rows, out, used = self.s.recall(run, "prospect", lead or ""), [], 0
        for m in reversed(rows):
            line = f"{m['key']}: {clip(m['value'], 60)} [{m['source']}]"
            if used + est_tokens(line) > n:
                break
            out.append(line)
            used += est_tokens(line) + 1
        return "\n".join(reversed(out))

    def _inbound(self, run, lead, person, inbound, n):
        return inbound

    _owner_reply = _inbound

    def _pipeline_counts(self, run, lead, person, inbound, n):
        return json.dumps({r["stage"]: r["n"] for r in self.s.all("SELECT stage,count(*) n FROM leads WHERE run_id=? GROUP BY stage", run)})

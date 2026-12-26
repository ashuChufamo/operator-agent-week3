"""Schema-validated registries. An entry that fails validation is never visible to an agent."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
Tier = Literal["act", "tell", "wait", "never"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Lineage(Strict):
    changed_by: str
    reason: str
    effective_at: str


class Rule(Strict):
    id: str = Field(pattern=r"^R\d+$")
    text: str = Field(min_length=10)
    owner: str
    scope: str = Field(pattern=r"^(business|product:[\w-]+|agent:[\w-]+)$")
    enforced_by: str


class Constraint(Strict):
    """A machine-enforced owner constraint; `quote` keeps the exact source words."""
    type: Literal["min_company_size", "max_pilots_per_week", "earliest_start_week", "blackout_week",
                  "discount_max_pct", "approval_over_cents", "pilot_needs_approval", "no_contact",
                  "min_days_between_messages", "allowed_weeks", "size_reply_ok", "other"]
    value: int | str | None = None
    quote: str
    source: str


class Publishing(Strict):
    """What the owner may be asked to publish on an owned channel. Nothing goes out without a written yes to the exact text."""
    channel_kind: str = Field(pattern=r"^media/")
    max_posts: int = Field(ge=1, le=3)
    max_cost_cents: int = Field(ge=0)


class OwnerEntry(Strict):
    id: str
    version: int = Field(ge=1)
    status: Literal["live", "paused"]
    name: str
    goal: str
    measure: str
    approves: list[str]
    allowed_channels: list[str]
    max_messages_without_reply: int = Field(ge=1, le=10)
    min_days_between_messages: int = Field(ge=0)
    openers: list[Literal["evidence_first", "question_first"]] = Field(default=["evidence_first"], min_length=1)     # approved first-message templates
    first_messages_per_day: int | None = Field(default=None, ge=1)
    publishing: Publishing | None = None
    model_budget_usd: float = Field(ge=0)
    model_calls_per_day: int = Field(ge=0)
    rules: list[Rule] = Field(min_length=10)
    constraints: list[Constraint] = []
    lineage: Lineage

    @model_validator(mode="after")
    def _unique(self):
        ids = [r.id for r in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate rule id")
        return self


class Claim(Strict):
    id: str
    text: str
    evidence: str = Field(min_length=3)
    measured: str
    topics: list[str] = []


class Price(Strict):
    pilot_cents: int = Field(gt=0)
    full_cents: int | None = Field(default=None, gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    unit: str
    approved_discount_pct: int = Field(default=0, ge=0, le=100)


class ProductEntry(Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: int = Field(ge=1)
    status: Literal["draft", "live", "paused", "retired"]
    owner: str
    name: str
    delivers: str
    for_whom: str
    fit_signs: list[str]
    price: Price
    pilot_terms: str
    claims: list[Claim]
    limits: list[str]
    unsupported_terms: list[str]
    capacity_per_week: int = Field(ge=0)
    lead_time: str
    delivery_channel: Literal["factory-v1"]
    objections: dict[str, str] = {}
    lineage: Lineage

    @model_validator(mode="after")
    def _live_needs_evidence(self):
        if self.status == "live" and not self.claims:
            raise ValueError("a live product needs at least one evidenced claim")
        if len({c.id for c in self.claims}) != len(self.claims):
            raise ValueError("duplicate claim id")
        return self


class ContextBlock(Strict):
    source: Literal["owner_rules", "product", "claims", "lead", "person", "commitments", "recent_messages",
                    "memory", "inbound", "owner_reply", "pipeline_counts", "terms"]
    budget_tokens: int = Field(gt=0)
    pinned: bool = False


class ModelBudget(Strict):
    route: str
    max_output_tokens: int = Field(gt=0)
    max_context_tokens: int = Field(gt=0)
    max_attempts: int = Field(ge=1, le=5)


class AgentEntry(Strict):
    id: str
    version: int = Field(ge=1)
    base: str | None = None
    role: str
    goal: str
    instructions: str
    model: ModelBudget | None
    tools: dict[str, Tier]
    context: list[ContextBlock]
    excluded: list[str]
    memory_read: list[Literal["prospect", "work", "business"]]
    memory_write: list[Literal["prospect", "work", "business"]]
    triggers: list[str]
    evals: list[str]
    prospect_facing: bool
    lineage: Lineage


class RegistryError(ValueError):
    pass


def _load(kind: str, root: Path) -> dict[str, dict[str, Any]]:
    out = {}
    for p in sorted((root / "registry" / kind).glob("*.yaml")):
        d = yaml.safe_load(p.read_text())
        if not isinstance(d, dict) or "id" not in d:
            raise RegistryError(f"{p.name}: not a registry entry")
        if d["id"] in out:
            raise RegistryError(f"{p.name}: duplicate id {d['id']}")
        out[d["id"]] = d
    return out


class Registry:
    """Loads and validates every entry up front; any invalid entry fails the whole load (closed)."""

    def __init__(self, root: Path = ROOT) -> None:
        try:
            self.owners = {k: OwnerEntry.model_validate(v) for k, v in _load("owners", root).items()}
            self.products = {k: ProductEntry.model_validate(v) for k, v in _load("products", root).items()}
            raw = _load("agents", root)
            self.agents = {k: AgentEntry.model_validate(self._inherit(v, raw)) for k, v in raw.items()}
        except RegistryError:
            raise
        except Exception as exc:
            raise RegistryError(str(exc)) from exc
        for p in self.products.values():
            if p.owner not in self.owners:
                raise RegistryError(f"product {p.id}: unknown owner {p.owner}")
        from .policy import ACTIONS
        for a in self.agents.values():
            unknown = set(a.tools) - set(ACTIONS)
            if unknown:
                raise RegistryError(f"agent {a.id}: unknown tools {sorted(unknown)}")
            if a.prospect_facing and "pipeline_counts" in {c.source for c in a.context}:
                raise RegistryError(f"agent {a.id}: prospect-facing agents may not read the pipeline")
            for t, tier in a.tools.items():
                if ("act", "tell", "wait", "never").index(tier) < ("act", "tell", "wait", "never").index(ACTIONS[t].floor):
                    raise RegistryError(f"agent {a.id}: {t}={tier} is below the policy floor {ACTIONS[t].floor}")

    @staticmethod
    def _inherit(entry: dict[str, Any], raw: dict[str, dict[str, Any]]) -> dict[str, Any]:
        base = entry.get("base")
        if not base:
            return entry
        if base not in raw:
            raise RegistryError(f"agent {entry['id']}: unknown base {base}")
        merged = {**raw[base], **entry}
        merged["instructions"] = raw[base]["instructions"].rstrip() + "\n" + entry.get("instructions", "")
        return merged

    def agent_for(self, trigger: str) -> AgentEntry:
        hits = [a for a in self.agents.values() if trigger in a.triggers]
        if len(hits) != 1:
            raise RegistryError(f"trigger {trigger}: expected one agent, found {[a.id for a in hits]}")
        return hits[0]


def fingerprint(entry: BaseModel) -> str:
    return hashlib.sha256(json.dumps(entry.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()[:12]


def write_schemas(root: Path = ROOT) -> None:
    d = root / "registry" / "schemas"
    d.mkdir(parents=True, exist_ok=True)
    for name, m in (("owner", OwnerEntry), ("product", ProductEntry), ("agent", AgentEntry)):
        (d / f"{name}.schema.json").write_text(json.dumps(m.model_json_schema(), indent=2) + "\n")

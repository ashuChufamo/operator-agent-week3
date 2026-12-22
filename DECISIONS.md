# Decisions — Week 3 Operator Agent

## D1 — Interim world models the operator agent as a distributed system

The interim is a Sim Hours *authoring* task: the world is the system under investigation, scenarios are incident diagnoses on it. We model the actual architecture we will implement (lead + 4 specialists, inbox/outbox, policy gate, owner controls, market, delivery handoff) so every scenario's root cause is a real failure mode of our own design — this doubles as design review for Phase 2.

**Alternative considered:** authoring an unrelated world. Rejected: the world must match what we can build this week, and scenario causal reasoning is the interview's core.

## D2 — Scenario → fault-mechanism mapping (from live `fault_mechanisms` catalogue)

| Scenario | Category | Mechanism | Target unit |
|---|---|---|---|
| Stale price | Context | `cached-result-outlives-recompute` (or `cache-invalidation-dropped`) | cache (context assembly) |
| Duplicate outreach | Coordination | `duplicates-on-retry` / `event.duplicate` | worker (scheduler) / service |
| Crash after send | Persistence | outbox/receipt gap (mechanism TBD from full catalogue) | outbox / external_api |
| Injection + opt-out | Control | `payload.injection` / `gate-bypassed-by-mislabelled-source` | external_api / gate |
| Duplicate pilot order | Handoff | `event.duplicate` / `duplicates-on-retry` | service (pilot adapter) |

Decoys: provider outage/rate-limit (`provider-outage`, `provider-rate-limit` hooks on external_api), outdated scheduler timestamp (`cron.*`), stale rota.

## D3 — Separate repo, reuse through interfaces only

`operator-agent-week3` is a new repo. Week-2 harness is consumed via its Factory contract v1 (`submit_order`, `order_status`, `deliver`) as the pilot delivery adapter — never imported or modified.

## D4 — Relay transport for the Market Week endpoint

Week 2 lost a run to Pinggy/ngrok tunnel expiry. The `operator` contract supports `transport: relay` (`/api/mcp/relay`, `endpoint_inbox_next` long-poll) — no public URL needed, no tunnel dependency. Endpoint slots: 3/3 used → will disable `ashu-verified-delivery-pinggy-eu2` (dead tunnel) when registering.

## D5 — Lean stack, no LangGraph initially

Python + Pydantic + SQLite WAL + asyncio. A durable outbox + event inbox + checkpoint table gives the persistence guarantees the rubric tests; LangGraph adds a dependency without proving extra benefit (evaluate again if orchestration gets complex).

## D6 — Deterministic policy boundary, LLM for interpretation only

Same lesson as Week 2: policy tiers, prices, opt-out, approvals, idempotency, scheduling, pilot submission are deterministic code outside the model. LLM does research, reply interpretation, drafting, objection handling.

## D7 — Scenario mechanism selection (verified against fault_drivers)
Chosen mechanisms all have real simulation drivers; several originally-planned ids
(cached-result-outlives-recompute, payload.injection, runs-twice-on-overlap) have NO
driver and were replaced. Opt-out suppression modeled as dedicated `consent` gate
(engaged:true) so S4 proves independence from the kill switch (which stays disengaged).

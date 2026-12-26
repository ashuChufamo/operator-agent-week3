# TRP2 Week 3 — The Operator Agent — Task Plan

Deadlines:
- Interim (Sim Hours world + scenarios): Wed 2026-12-23 20:00 UTC / 11 PM EAT
- Final Market Week opens: Fri 2026-12-25 06:00 UTC
- Final submission: Sat 2026-12-26 20:00 UTC

## Phase 1 — Interim (PRIORITY)

- [x] Audit swan MCP authoring surface (57 bound tools, project REST API, world.v3/schema constraints)
- [ ] Re-bind MCP to Week-3 project assignment (current binding closed) — needs user to re-connect from assignment page
- [ ] Design world `operator-market`: ~30 components across 5 groups (A orchestration / B state / C owner-controls / D market / E observability)
- [ ] Write world.yaml (schema world.v3, domain pin, builtin units + channels + connectors)
- [ ] Scenario 1 stale-price (context) — mechanism: cached-result-outlives-recompute / cache-invalidation-dropped
- [ ] Scenario 2 duplicate outreach (coordination) — mechanism: duplicates-on-retry / event.duplicate
- [ ] Scenario 3 crash after send (persistence) — mechanism: outbox/receipt gap
- [ ] Scenario 4 prompt injection + opt-out (control/market) — mechanism: payload.injection / gate-bypassed-by-mislabelled-source
- [ ] Scenario 5 duplicate pilot order (handoff) — mechanism: event.duplicate
- [ ] Admission: schema_lints, oracle_5x, noop_no_drift, baselines_fail, browser_headless_match, leakage
- [ ] INTERIM_RUBRIC_AUDIT.md + interview notes + readiness — STOP before submit

## Phase 2 — Operator agent implementation

- [ ] Agent registry (versioned, schema-validated) + shared executor
- [ ] Lead + 4 specialists (research, outreach, conversation, pilot delivery)
- [ ] Owner + product registries (product 1 = Week-2 harness; product 2 = readiness assessment)
- [ ] Context budgets + 3-scope memory + protected records + compaction
- [ ] Event inbox + action outbox + checkpoints + heartbeat
- [ ] Policy tiers ACT/ACT_AND_NOTIFY/WAIT_OWNER/NEVER + 12 RULES.md rules + kill switch
- [ ] Model gateway (Gemini/NVIDIA/OpenRouter) + claim validation
- [ ] Factory contract v1 adapter → Week-2 harness (local) / Sim Hours delivery service (market)
- [ ] Evals, 4-week local simulation (30 prospect teams), market endpoint (relay transport)

## Lessons applied from Weeks 1–2

- Provenance/status on every claim; claim validator before dispatch
- Business-idempotency on all side effects; stable logical IDs
- Deterministic money/policy path; LLM only for interpretation/drafting
- Relay transport > tunnels for endpoints (Week 2: ngrok/pinggy died mid-run)
- Preserve baseline evidence; label post-evaluation fixes

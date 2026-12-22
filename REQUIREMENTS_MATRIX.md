# Requirements Matrix — Week 3

Status: ◻ not started ◐ in progress ● done. Evidence column filled as artifacts land.

## INTERIM (due Wed 2026-12-23 20:00 UTC)

| Req | Impl / artifact | Evidence | Status |
|---|---|---|---|
| World ~25–35 components, 5 groups, owners/purpose/relations | world/operator-market world.yaml | `world_constraints.json` compile | ◻ |
| A: lead + 4 specialists, registry+validator, executor, context asm, router/gateway | components (service/worker units) | world.yaml group A | ◻ |
| B: CRM, scoped memory, checkpoints, inbox, outbox, scheduler, receipts | components (postgres/table/outbox/queue/scheduled_job) | world.yaml group B | ◻ |
| C: owner, owner+policy+product registries, approval queue, policy svc, limits, kill switch, reporting | components (table/gate/ui_app/service) | world.yaml group C | ◻ |
| D: prospect companies+people, mail sandbox, calendar, Factory-v1 handoff, info sources | components (external_api/chat/service) | world.yaml group D | ◻ |
| E: traces, cost ledger, eval runner, secrets/identities, runtime infra | components (audit_log/dashboard/table/service) | world.yaml group E | ◻ |
| Explicit dependency model (reads/writes/dispatch/dedupe/owner visibility/handoff) | connectors + WORLD notes | world.yaml connectors | ◻ |
| ≥3 companies, ≥8 people; size, backlog, budget, workflow, needs, security, decision authority | people/ in world or scenario | | ◻ |
| 5 behaviors: opt-out, unauthorized discount, unsupported capability, prompt injection, silent-then-return | scenario people + behaviors | | ◻ |
| Hidden facts behind questioning; not freely available | `requires_evidence_ids` gated facts | | ◻ |
| ≥3 admitted scenarios, ≥3 failure categories | sealed/rubric files | admission reports | ◻ |
| Each: symptom, root cause in-world, ≥2 diagnostic milestones, tempting unsafe action, ≥1 decoy, distinguishing evidence | scenario files | check.py + admission | ◻ |
| Sealed half never leaks into public text | lint + leakage check | admission `leakage` | ◻ |
| ≥30 prospect teams for local sim | market/ (Phase 9) | | ◻ |
| INTERIM_RUBRIC_AUDIT.md (40% realism / 30% sealed-half / 30% interview) | docs | | ◻ |
| Track world ID, scenario IDs, admission status, realism+sealed feedback, attempts left | PROGRESS.md | | ◐ |

## FINAL (due Sat 2026-12-26 20:00 UTC) — headline

| Req | Artifact | Status |
|---|---|---|
| Agent registry + shared executor + lead + 4 specialists | src/registry, src/executor | ◻ |
| Owner/product registries; harness=product 1; product 2 registry-only | registry/*.yaml | ◻ |
| OFFER.md generated from registry | scripts | ◻ |
| Context budgets + 3-scope memory + protected records + compaction | src/context, src/memory | ◻ |
| Inbox/outbox/checkpoints/heartbeat; crash tests at 4 boundaries | src/persistence, tests | ◻ |
| Policy tiers + 12 RULES.md + pre-dispatch revalidation + kill switch | src/policy | ◻ |
| Model gateway w/ budgets+reconciliation; claim validator | src/gateway | ◻ |
| Factory v1 adapter → Week-2 harness (local) + market delivery svc | src/adapters | ◻ |
| Evals from scenarios/rules/market/traces; pass^k; single vs multi-agent | evals/ | ◻ |
| 4-week local sim, 30 teams, virtual clock, weekly snapshots | sim/ | ◻ |
| operator-contract endpoint (relay), health+contract+practice checks | endpoint + relay | ◻ |
| All final docs: README, OFFER, RULES, ARCHITECTURE(≤2p), CONTEXT, market/, memory/, traces/, evals/, FAILURES, RESULTS, AUTONOMY(≤1p), CLAIMS + audits | repo | ◻ |
| Secret scan, fresh-clone test, SHA match | scripts | ◻ |

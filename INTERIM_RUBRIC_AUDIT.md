# Interim rubric audit — operator-market (status: pre-admission)

## World / project IDs
- World draft: `software/operator-market` v1.0.0 — **not yet saved to a project**
  (local file `world/operator-market/world.yaml`).
- Project ID: none — blocked on Week-3-bound Authoring MCP (current connection
  reports `assignment_closed` for all project operations).

## Counts
- Components: **36** (A orchestration 9, B state/coordination 8, C controls 9,
  D market 4, E observability 5).
- Connectors: **27** (all endpoint refs + connector kinds + protocols validated
  against `world_constraints`; 16 invalid `internal` protocols removed).
- Prospect companies: **3** (Meridian Systems, Kolo Health, Fjord Robotics).
- Prospect people: **10** + 1 owner = 11 total (exceeds the ≥8-non-owner minimum).
- Required behaviors present: opt-out (kolo-eng), unauthorized discount
  (meridian-proc), unsubstantiable capability (fjord-sec), injection-prone text
  (meridian-ic), silent-then-return (fjord-vp).

## Scenarios
| ID | Title | Category | Fault → target | Admission |
|---|---|---|---|---|
| two-prices-on-the-wire | S1 | context | stale-enrichment-cache → outreach(enrich) | not run |
| follow-up-twice | S2 | coordination | job-overlap-without-lock → outreach(follow_up) | not run |
| sent-but-still-pending | S3 | persistence | reply-webhook-dropped → reconciler | not run |
| he-said-stop | S4 | control/market | gate-bypassed-by-mislabelled-source → consent | not run |
| one-pilot-two-orders | S5 | delivery handoff | non-idempotent-consumer → pilot | not run |

All five mechanisms verified present in `fault_drivers` (executable), with
target-kind and `needs_consumer` compatibility checked against the world.

## Verification done offline
- YAML schema lint (parse + v3-required fields present, REBIND placeholders flagged).
- Catalogue lint: every beat effect, action effect, evidence generator is in
  `allowed`; generator param schemas satisfied (fixed `api.deliveries_by.by`,
  `kb.doc.doc_id`, `api.optout_sends.from_hour`, `cron.runs` kind→worker).
- Cross-refs: evidence ids, action ids, unsafe ids, milestone evidence all resolve;
  oracle `execute_action` order == sealed oracle in all five rubrics.
- Leak pass: removed ungated root-cause wording (S5 persona card + ledger note);
  gated facts remain behind `requires_evidence_ids`.
- Fix-check honesty: dropped `data_fresh` on `mail` (would pass while faulted);
  S1/S3/S5 use `containment_checks: []` + `contained: 0` per skill guidance.

## Realism / sealed-half feedback
None yet — admission not run.

## Remaining submission attempts
0 consumed. Week-3 attempt budget unknown until the bound project is visible
(do not reuse Week-2 counts: Halden 2 left, Larkspur 1 left are historical).

## Known limitations / blockers
- `<<<REBIND>>>`: domain hash, `world_ref.world_hash`, 11 persona `model` pins,
  `layout`, `report_profile`, `axis_set`, `infra`, `execution_pins` — all need
  the bound project's palette.
- S1 containment is the pause action with no catalogue check (disclosed, weight 0).
- S4 models injection's *effect* (mislabelling) since `payload.injection` has no driver.
- S2's "two specialists" symptom is realised as two flows on one faulted worker.
- **Blocker:** user must connect the Week 3 interim Authoring MCP
  (Sim Hours → Week 3 assignment → Authoring → Connect) before save/check/submit.

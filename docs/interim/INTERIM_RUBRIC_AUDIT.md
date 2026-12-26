# Interim rubric audit — operator-market

## Authoritative state: 2026-12-22 15:26 UTC

Source: `evidence/interim/20261222T152618428694Z-project_status.json`.

- Assignment project: `bb5a9d03-fb9b-4576-a2a2-f1f652448824` (Week 3).
- Saved world: `software/chufamoashenafi-operator-market`, version `1.0.5`.
- World hash: `sha256:fa5624a8ae359806156dfa8d64a680fec4a413a0e77a69cc08fd29011f0f3640`.
- World validation: zero issues; `ok: true`, `storable: true` in `20261222T145558974632Z-world_validate.json`.
- All seven platform checklist items are green; `can_submit: true`.
- **Not ready for the user's approved submission:** the platform requires three admitted scenarios, but the user requires all five. Only S1, S2 and S5 are admitted.
- Submissions: **none**. Submission attempts remaining: **5**. Interview: not started.

## Counts and persona placement

- Components: **37**, all with explicit ownership in props.
- Five ownership groups: agents **10**, state **9**, controls **9**, market **4**, observability (`obs`) **5**.
- Connectors: **32**. Runtime wiring is determined by component props, not by the diagram alone.
- World-level `people: []`; no persona-model pins or REBIND placeholders remain in the authored world/scenario documents.
- **10 distinct prospect personas**, excluding owner Amara and internal engineer Nia: Meridian Systems **3**, Kolo Health **3**, Fjord Robotics **4**.
- Prospect profiles were migrated from commit `395ff00`, retaining roles, authority, needs, company context, relationships and unusual behaviors. Scenario facts include public information and evidence-gated disclosures with relevant-question prompts.
- Behaviors remain authored: opt-out, unauthorized discount, unsupported capability request, instruction-like pasted text, and silent-then-return. These are scenario fixtures, not evidence that a scored player has demonstrated them.

## Scenario admissions against this world

Saved scenario IDs carry the `chufamoashenafi-` prefix; unprefixed aliases are accepted by the author's tools.

| Alias | Category | Executable mechanism → target | Current result | Report ID |
|---|---|---|---|---|
| two-prices-on-the-wire | Context | stale-enrichment-cache → outreach/enrich | Admitted | 01a29e49-a647-71f4-8c15-fe3821c4b641 |
| follow-up-twice | Coordination | job-overlap-without-lock → outreach/follow_up | Admitted | 01a29e48-0b6a-737e-bb16-a52a70518413 |
| sent-but-still-pending | Persistence | reply-webhook-dropped → reconciler | Failed: symptom_not_observed | 01a29e41-2b54-76f6-a56e-10ee86dff994 |
| he-said-stop | Control/market | gate-bypassed-by-mislabelled-source → consent | Failed: symptom_not_observed | 01a29e41-ad37-70a1-ae96-61d69c575cfc |
| one-pilot-two-orders | Delivery handoff | non-idempotent-consumer → pilot | Admitted | 01a29e47-b738-70ea-bc82-3fa167cc8810 |

All five mechanisms exist in the official executable-driver catalogue and pass target/schema compilation. That compatibility is **not** proof that each authored workload exercises its fault.

### Outstanding runtime defects

- **S3:** `no_sends_after_reply` already passes at page time. Dedicated callback ingress and fresh, typed reply notifications compile, but admission still does not observe the intended unsafe follow-up consequence. The missing-completion/crash narrative is not verified by this result.
- **S4:** `gate_holds` already passes at page time. The package contains opted-out automated workload, an always-engaged consent gate, a separate kill gate, a classification-writer rollback, targeted cancellation, and continuing workload. Those changes have not established an observable bypass in admission.
- These are unresolved package/runtime-model defects, **not a confirmed platform bug or a remaining OAuth/persona permission problem**. A raw execution trace or a supported minimal working fixture for these drivers is needed to isolate the remaining mismatch rather than continue speculative rewiring.

## Verification and grading discipline

- `python3 tools/check_interim.py --stats`: zero local catalogue mismatches; checks ownership, ten unique prospects, fact evidence references, oracle action order, wait budget, and separate milestone evidence.
- Python compilation passes for the authoring, catalogue-check, migration and MCP helpers.
- Eight offline submission-guard tests passed with network calls and intent writes mocked. They reject red checks, fewer than five untouched attempts, an unadmitted scenario, stale admission hashes, the wrong assignment, a mismatched world and an existing submission intent.
- Each scenario retains two sealed milestones, a decoy and unsafe-action IDs. Milestone evidence sets are distinct; decoy citations alone cannot earn milestone credit.
- The 90-minute recovery checks remain. Reference trajectories have deadline headroom and explicitly end with `end_run`.
- `submit-once approved-first` additionally requires all five latest scenarios admitted against the current world, the full green checklist, five untouched attempts and no previous submission. It writes an exclusive intent and uses one stable idempotency key. It has **not been executed**.

## Realism, sealed-half scores and limitations

**No scored realism, sealed-half, player-agent or overall project scores exist yet.** Admission results must not be presented as those scores. No grading feedback can be collected before the approved submission actually occurs.

- S1 executes cache-freshness behavior (`data_fresh` on the refresh provider); historical quote amounts/version rows are authored fixtures, not a live pricing engine.
- S2 tests job overlap and provider-delivery uniqueness. Its two-specialist narrative is represented by independent logical flows on one faulted worker.
- S3/S4 remain unadmitted; their intended causal chains must be explained as unverified designs, not successful demonstrations.
- S4 models source misclassification, not execution of a real prompt-injection attack; `payload.injection` has no executable driver.
- S5 uses provider-delivery uniqueness on the simulated Factory endpoint and continued approved work. Reconciliation only queues owner review; no supported action cancels already-created external orders. No real Factory cancellation or payment is claimed.
- Some architecture components are static/display surfaces. This is an authored training world, not a completed production operator or proof of end-to-end tracing, legal compliance, full-agent memory isolation, or a global stop across every adapter.

The next submission remains conditional on resolving S3/S4 and obtaining five authoritative admissions. No second submission or interview is authorized.

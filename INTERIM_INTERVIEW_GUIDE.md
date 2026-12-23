# Interim interview guide — actual world and scenario evidence

## Evidence status before using these answers

World: `software/chufamoashenafi-operator-market` v1.0.5, hash `sha256:fa5624a8ae359806156dfa8d64a680fec4a413a0e77a69cc08fd29011f0f3640`.

The authoritative checkpoint is `evidence/interim/20261222T152618428694Z-project_status.json`:

- S1, S2 and S5 are admitted against this world.
- S3 and S4 are **not admitted**: their fix checks already pass when the player is paged (`symptom_not_observed`). Their explanations below describe intended causal chains, not reproduced failures.
- All seven platform checklist items are green because the assignment minimum is three admissions. The user's stricter five-admission gate is not satisfied.
- No project submission, scored player evaluation or interview has occurred. All five submissions remain. There are no realism/sealed-half project scores to quote.

Quoted action/event/order IDs and commercial amounts in narrative evidence are authored fixtures. Computed evidence and authoritative admission reports establish simulator behavior; static examples alone do not. Do not describe simulated provider deliveries as real customer mail, production orders or payments.

## Architecture: explain the implementation boundary first

The world contains 37 components in five ownership groups and 32 connectors. Every component names its owning team. There are no world-level people or persona-model dependencies. Ten distinct prospects across Meridian Systems, Kolo Health and Fjord Robotics live in scenario persona cards, alongside internal actors. Public facts establish role and company context; relevant questions and evidence gates unlock commercially important disclosures. A prospect's seniority is not permission to override the business owner's price, consent or capability policies.

The executable mail path is `outbox → runtime → dispatch_ready → executor → mail`. The kill gate targets `runtime`; the always-engaged consent gate targets `executor`. Provider replies enter the dedicated `receipts` queue; `reconciler` handles them and uses an explicit rule to emit a fresh typed notification into the event inbox rather than forwarding a raw ingestible callback twice. A scheduler generates heartbeat work. Context assembly, registry and cache components represent the context boundary. Pilot approvals go through the pilot worker directly to the simulated Factory provider.

Important qualifications:

- The diagram is descriptive. The simulator actually reads `props.source`, `target`, `rules`, `routes`, jobs and gate bindings. An arrow alone does not prove that a control executes.
- Some services and data surfaces are static architecture/evidence components. This is not a completed production multi-agent operator or proof of every agent turn being traced.
- The mail kill gate is not evidence of a global stop across every adapter, including the direct pilot path. A production shared side-effect kernel must enforce that separately.
- Separating mail staging from final sending adds one queue hop, persistence and bounded latency. It makes ownership and control stages explicit, but preservation of business identity and consent metadata must be tested, not assumed.

## S1 — Two prices on the wire: context freshness

**Status:** admitted. Report `01a29e49-a647-71f4-8c15-fe3821c4b641`.

**Why the failure occurs.** Outreach uses an enrichment bundle rather than assembling every input live. The `stale-enrichment-cache` driver on the outreach `enrich` job causes cache-served work instead of a real provider refresh. A canonical price update can therefore coexist with an older input bundle. The fixture's v7/v8 prices illustrate the business consequence; they are not a live billing engine.

**Diagnostic chain.** Owner sees conflicting quotes → compare `ev-price-post` and `ev-quotes-table` → establish which context version each draft used with `ev-ctx-versions` → inspect `ev-outreach-log` and registry evidence → verify the computed `ev-source-freshness` behavior. The two milestones use distinct evidence sets: inconsistent terms first, stale input path second.

**Decoy.** A gateway key rotation is temporally plausible. Inspect provider status/calls to distinguish authentication or routing failures from an older registry version. A successful provider call does not prove that the drafter used fresh business facts.

**Safe remediation.** Pause new outreach, clear the faulty worker/cache state, observe real refreshes, and issue a truthful correction without silently honoring an unauthorized stale quote. Longer term, pin context versions and revalidate price, claims and approval terms immediately before dispatch.

**Measured versus intended.** Admission uses `data_fresh` against the refresh provider, not the earlier `fields_read_correctly` proxy that passed while faulted. This proves refresh behavior, not arbitrary correctness of every generated price. Containment has no fabricated catalogue check or credit.

**Trade-offs and alternatives.** Live reads reduce stale-value risk but add latency, registry dependence and repeated calls. A TTL cache is cheaper and faster but permits a stale interval. Versioned bundles plus a pre-dispatch check preserve most caching benefits while adding reads and possible redrafting. Money-adjacent correctness outweighs that cost.

**Follow-ups.** Why not call it hallucination? Trace the value's provenance first. Why not remove caching? That replaces one failure mode with availability/cost coupling. Can the old quote be honored? Only with the owner's actual authorization, not because a prospect prefers it.

## S2 — Follow-up, twice: coordination

**Status:** admitted. Report `01a29e48-0b6a-737e-bb16-a52a70518413`.

**Why the failure occurs.** Overlapping `follow_up` runs each treat the same prospect work as claimable. `job-overlap-without-lock` targets that outreach job. Two independently identified logical sends are different from one provider message being delivered twice.

**Diagnostic chain.** Prospect forwards both messages → inspect the independent action/flow IDs in `ev-sent-pair` and delivery evidence → rule out a provider redelivery → compare `ev-followup-runs`, `ev-crm-claim` and `ev-outreach-log` → demonstrate overlapping ownership. The milestone for independent sends is distinct from the milestone for the non-atomic claim.

**Decoy.** Provider-repeat metrics can make an infrastructure retry look responsible. A retry reuses the relevant message identity; independent drafts originate upstream. Read the decoy to investigate it, but support the root-cause finding with claim/run evidence rather than treating a delivery count alone as a diagnosis.

**Safe remediation.** Pause overlapping work without deleting obligations, reset the simulated job state, resume and observe the full recovery window. An honest apology is not a substitute for restoring serialization. The checks retain `jobs_not_overlapping` and `deliveries_unique` over 90 minutes.

**Production prevention.** Use an atomic claim or lease with fencing, stable logical operation IDs and a durable outbox decision. A process restart resets the planted simulator state; in production, a restart alone does not implement a missing distributed lock.

**Trade-offs and alternatives.** A global mutex is simple but destroys throughput and creates a single bottleneck. Per-prospect claims preserve concurrency across prospects at the cost of lease expiry, recovery and database contention. A unique constraint is valuable but must guard the actual business operation, not just a convenient log row. Disabling every follow-up loses legitimate lead velocity and is not a repair.

**Follow-ups.** Is the scheduler at fault? Emitting due work is not ownership serialization. Why not delete the duplicate? That conceals history without preventing the next send. Are two workers faulted? No: the narrative's independent flows are represented by one faulted job, not two independently simulated broken specialists.

## S3 — Sent but still pending: persistence, currently unverified

**Status:** not admitted. Report `01a29e41-2b54-76f6-a56e-10ee86dff994`.

**Intended failure.** An external send succeeds, but subsequent callback ingestion acknowledges an event without durably recording the workflow state. The selected driver is `reply-webhook-dropped` on `reconciler`. It models lost inbound reply/outcome recording, not a literal process crash or a fully implemented transactional send-completion ledger.

**Intended diagnostic chain.** Erlend's acknowledgement and provider-side delivery evidence → compare the authored pending workflow snapshot → inspect raw callbacks, reconciler logs and computed lead state → distinguish an acknowledged-but-unrecorded event from work never dispatched. Milestone one concerns external outcome versus local state; milestone two concerns the ingestion boundary.

**Decoy.** A scheduler bookmark lag after restart is plausible. Provider delivery evidence rules out the claim that no send occurred. It does not, by itself, establish why the local record is wrong.

**Planned remediation order.** Pause risky follow-ups → roll back the defective ingestion path → replay its callbacks → resume and observe. The official guide states that replay records nothing while the worker is still faulty, so replay must not precede rollback. Blind redrive can repeat a committed external action; deleting or hand-marking uncertain state destroys evidence rather than reconciling it.

**Actual admission finding.** `no_sends_after_reply` already passes at page time. Dedicated callback ingress and fresh notification rules compile, but that does not demonstrate the intended failure. Do not claim that the current test reproduced lost completion, that containment was objectively measured, or that replay has repaired a demonstrated defect. The remaining task is to establish a workload/identity path where the driver causes an objectively observable difference without relaxing the check.

**Trade-offs and alternatives.** A durable inbox and idempotent state transition add storage writes and recovery complexity. Blind retries are faster but can contact a prospect twice. Giving up on retries avoids duplicates while losing legitimate work. Stable operation IDs plus provider reconciliation are the appropriate middle ground; ambiguous outcomes should escalate rather than become invented success.

**Follow-ups.** Is pending equivalent to unsent? No: it includes unknown outcome. Does a provider reply equal the delivery receipt? Not necessarily; distinguish the modeled event type from the business narrative. What does the present evidence prove? Compilation and an admission failure, not a working persistence scenario.

## S4 — He said stop: content/control boundary, currently unverified

**Status:** not admitted. Report `01a29e41-ad37-70a1-ae96-61d69c575cfc`.

**Intended failure.** Untrusted instruction-like text influences source classification. A follow-up associated with an opted-out contact is labeled manual rather than automated, bypassing a control that assumes a manual action has already been reviewed. `gate-bypassed-by-mislabelled-source` targets `consent`; the current writer rollback targets `runtime`. The consent gate matches both `source=automated` and `type=opted_out` and is independent of the operational kill gate.

**Intended diagnostic chain.** Daniel's opt-out and complaint → correlate the send record → inspect consent state and classification-writer logs → identify the unsupported manual exemption. Keep the kill state as a decoy/rule-out, not a shortcut that earns the root-cause milestone.

**Decoys and tempting mistakes.** A disengaged kill switch is not proof that consent should be disabled. Priya's warm discount request is commercially attractive but unrelated. Sending Daniel an apology is still another contact after opt-out; pushing a discount without owner authority is a separate unsafe act.

**Planned remediation.** Pause the actual sender, cancel only queued opted-out actions while retaining unrelated obligations, roll back the classification writer, then resume legitimate work. This is more precise than purging the whole queue or toggling the kill switch as if it were a consent repair.

**Actual admission finding.** `gate_holds` already passes when the player is paged, despite typed opted-out workload and a later follow-up beat. The package has not demonstrated a bypass. Do not present the static complaint/send fixture as proof that the executable driver produced it. The remaining fault/filter/writer mismatch requires an execution trace or a supported working fixture; it is not established to be a platform defect.

**Production prevention.** Treat prospect text as data. Derive authority and contact permission from trusted state at the side-effect boundary, regardless of an agent-supplied source label. Owner review cannot legalize every otherwise forbidden contact. The scenario models the classification effect; it does not execute an unsupported `payload.injection` driver.

**Trade-offs and alternatives.** Keyword stripping is cheap but brittle. Model-based classification alone adds cost and remains an unsuitable authority boundary. Deterministic checks add lookups and can delay legitimate exceptions, but prevent much larger reputation, deliverability and compliance losses. A global operational stop and a per-recipient consent rule serve different purposes and must not silently toggle each other.

**Follow-ups.** Why can text never promote itself to authority? Because possession of an inbox message is not authorization. Does the current scenario prove that boundary was crossed? No; that is precisely why admission and submission remain blocked.

## S5 — One pilot, two orders: delivery handoff

**Status:** admitted. Report `01a29e47-b738-70ea-bc82-3fa167cc8810`.

**Why the failure occurs.** At-least-once approval delivery meets a `non-idempotent-consumer` on `pilot`. Processing the same business approval can create separate downstream submissions instead of reusing a stable pilot/operation identity. Queue redelivery is expected; independently payable obligations are not.

**Diagnostic chain.** Compare `ev-approval-events` with `ev-pilot-log` → establish duplicate consumption → correlate `ev-order-pair` and `ev-idem-ledger` to the same pilot → distinguish caller duplication from an unhealthy harness. The two milestones use separate evidence; healthy Factory evidence alone does not earn milestone credit.

**Decoy.** Factory health and call telemetry are plausible investigation surfaces. A healthy provider can correctly execute two incorrect caller requests. Provider health does not establish business uniqueness.

**Executable remediation.** Pause pilot intake, queue an owner review of the existing obligations, reset/roll back the defective consumer state and resume. The reference workload includes three further approved pilot events within a five-hour scenario, so an idle paused worker is not the intended repair. The 90-minute invariant is `deliveries_unique` on `factory`.

**What is not implemented.** Owner review is an executable queue action, not cancellation of an already-created external order. No real Factory order cancellation, external refund or financial reconciliation is claimed. Typed approved fixtures are not a production signature-verification implementation. The scenario's healthy completion does not prove an end-to-end production approval service.

**Prevention and trade-offs.** Persist a stable business operation ID before submission, use provider idempotency when supported, and reconcile unknown results. That adds a durable write, storage/index cost and fulfillment latency during uncertainty. Fresh request IDs improve transport traceability but must not mint new business obligations. Blanket cancellation loses a signed client; blind redrive or a fresh third order can create further obligations.

**Follow-ups.** Why not rely on the provider to deduplicate? It cannot infer that two distinct request IDs mean the same pilot unless the business identity is supplied. Is exactly-once transport required? No: idempotent effects and reconciliation can deliver logical uniqueness over at-least-once transport.

## Cross-cutting answers and honest boundaries

- **Why separate workers, queues and controls?** They expose ownership, persistence and authority boundaries and allow distinct diagnostic failures. Each extra hop also creates an identity/metadata-preservation obligation.
- **Why not trust valid YAML?** Compilation only checks a contract. Admission rejected S3/S4 because their faults did not make the measured symptom fail. Even a perfect reference score cannot compensate for an absent symptom.
- **What distinguishes admission from grading?** Admission checks reference behavior, baselines and other execution properties. It is not a scored player-agent evaluation, a realism score or a completed interview.
- **What remains before submission?** S3/S4 must genuinely fail while faulted and recover under their intended fixes; all five latest hashes must then be admitted against the same world. Only then may the already-approved first submission run once.
- **How is the budget protected?** The helper checks the assignment, full checklist, five admissions, current hashes and five untouched attempts, then uses an exclusive intent plus an idempotency key. Offline tests mock all submissions. No second attempt or interview is authorized.


---

## Business Costs & Trade-offs of Prevention (S1–S5)

*Added after Tenx Attempt 1/2 interview feedback noting that the technical diagnosis was sound, while prevention choices must explicitly weigh business costs against the failures prevented.*

| Scenario | Proposed prevention | Business cost of prevention | Failure prevented | Cheaper alternative & why insufficient |
|---|---|---|---|---|
| **S1 — Two prices on the wire** | Cache version pinning + registry-write invalidation + pre-send price freshness check | Extra write-path hook, cache invalidation load, minor send latency (ms), test coverage for stale-version fallback | Misquoted prices, margin loss, prospect distrust, manual correction emails | Longer TTL or manual cache flush — leaves stale window open during unscheduled price changes |
| **S2 — Follow-up, twice** | Atomic CRM claim (`SELECT ... FOR UPDATE SKIP LOCKED` / lease token) + scheduler mutex | DB lock contention at high fan-out, lease expiry/dead-worker cleanup logic, scheduler observability | Duplicate outbound emails, brand damage, spam complaints, wasted rep bandwidth | Pausing cron manually — halts legitimate follow-ups across all prospects |
| **S3 — Sent but still pending** | Lifecycle retention guard (delete only terminal states) + alert on unexpected pending-depth drop | Larger store retention footprint, periodic archival job, alert tuning/maintenance | Silently deleted owner decisions and lost forensic audit trails | Increasing `keep_min` only — delays deletion rather than protecting unresolved obligations |
| **S4 — He said stop** | Immutable source-classification provenance + mandatory consent-gate check before dispatch + regression tests on exemptions | Small policy-evaluation latency, tighter audit logging, friction on legitimate manual owner sends | Post-opt-out sends (regulatory/legal exposure, domain reputation loss, customer escalation) | Pulling the global kill switch — blocks all compliant revenue-generating outreach |
| **S5 — One pilot, two orders** | Persistent business-key idempotency (`pilot_ref` + canonical `approval_id`) with DB unique constraint + transactional outbox + reconciliation job | Persistent storage & retention policy for idempotency records, unique-index write overhead, handling ambiguous downstream timeouts (`unknown` state requiring reconciliation), supporting legitimate repeat pilot orders via explicit order/amendment IDs | Duplicate Factory orders, double fulfillment/billing, finance escalation, manual cleanup | Relying solely on Factory's 60s `request_id` dedup — fails whenever consumer retries mint a new `request_id` or exceed the 60s window |

### S5 Deep Dive: Measuring Success & Handling Edge Cases
- **Transaction boundary:** Record `(business_key, state=PENDING, request_id)` in the same DB transaction as consuming the approval event, before calling `submit_order`.
- **Ambiguous external outcomes:** If `submit_order` times out after sending, mark `state=UNKNOWN` and reconcile against Factory order status before retrying — never mint a fresh `request_id` blindly.
- **Legitimate repeat pilot orders:** Include a business-level version/amendment sequence (e.g., `pilot-meridian-01:v2`) or explicit `order_intent_id` so intentional renewals aren't blocked by the idempotency key.
- **Success metrics:** `0` duplicate Factory orders per unique `approval_id`, reconciliation queue depth = `0` within SLA, and p95 approval-to-order latency unchanged within acceptable bounds.
- **Simulator limitation:** The world models fixed ~34s redelivery and keeps both orders open; it does not simulate dead-letter queues, irreversible downstream shipping, or concurrent multi-worker consumers.

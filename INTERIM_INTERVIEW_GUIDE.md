# Interim interview guide — operator-market world + 5 scenarios

Purpose: answer "why is the world built this way and why does each failure happen
the way it does" with causal reasoning, not memorised identifiers. World file:
`world/operator-market/world.yaml`. Scenario packages: `scenarios/s1…s5/`.

## The world in one paragraph

A lead operator service dispatches typed work onto an event inbox; four
specialist **workers** (research, outreach, conversation, pilot-delivery) and a
shared **executor** consume it. Every outbound artefact goes through a
transactional **outbox**, then two independent **gates** — a consent gate
(always engaged; suppresses sends to opted-out leads) and a kill gate (engaged
only when the owner pulls it) — before the mail sandbox. Inbound replies,
approvals and timer events re-enter through the inbox. A reconciler worker
matches sends to provider receipts; a scheduler emits heartbeat work; the pilot
worker consumes signed approvals and submits orders to the Factory-v1 harness.
Context assembly reads the product/owner/agent registries (with a cache), and
every turn is traced.

Why this shape: the rubric scenarios each attack a different **boundary** of the
architecture — context freshness (S1), work claiming (S2), receipt recording
(S3), control labelling (S4), idempotent handoff (S5). The world is deliberately
the architecture we intend to implement, so each incident is a real design
review of our own agent, not a synthetic puzzle.

---

## S1 — "Two prices on the wire" (context)

QUESTION: Why do two prospects get different pilot prices after one owner update?

DIRECT ANSWER: The outreach worker does not read the product registry at send
time. It reads an **enrichment bundle** refreshed by its `enrich` job on a
schedule. The 10:40 draft consumed a bundle built before the 10:00 price post —
registry v7, not v8. The 10:55 conversation reply assembled fresh context and
quoted v8. Two correct-looking sends, one stale input.

HOW IT WORKS: `stale-enrichment-cache` on `outreach` (job: `enrich`). Registry
writes don't invalidate the worker's enrichment output; the next refresh cycle
would have picked v8 up, but sends happened in between.

CONCRETE EXAMPLE: `ev-ctx-versions` shows `10:39 draft→priya reg-v7` vs
`10:54 reply→sara reg-v8`; `ev-price-post` timestamps v8 at 10:00; the outbox
table shows the two quoted prices. The gateway metrics (decoy) show a provider
key rotation at 10:30 — temporally correlated, but routing and call success are
unchanged and it cannot explain a *registry version* difference.

EVIDENCE CHAIN: symptom (owner sees both quotes) → `ev-quotes-table` +
`ev-price-post` (timestamps vs prices) → `ev-ctx-versions` (which registry
version each send used) → `ev-outreach-log`/`ev-registry-pricing` (enrichment
served post-update reads from the old bundle). Decoy ruled out by
`ev-gateway-calls`/`ev-gateway-status`: rotation is real but orthogonal.

REMEDIATION: pause outreach (stop further stale sends — cheap containment),
restart the worker (drop in-memory bundles), send the corrected quote as a
manual send. Long-term prevention: versioned context reads — bind the registry
version into the bundle and revalidate price/claims **immediately before
dispatch**; approvals should pin the terms they approved.

TRADE-OFF: fresh reads add latency and can invalidate already-drafted messages
(rework cost); a TTL cache saves model/registry calls but creates exactly this
incident. Correctness on money-adjacent fields wins.

LIMITATION: no catalogue check cleanly expresses "enrichment is fresh again" —
we use `fields_read_correctly` on the worker; containment is the pause action
itself with `contained` weight 0, disclosed in the audit.

ALTERNATIVES CONSIDERED: fault on `ctx_cache`/`ctx_asm` with
`cached-result-outlives-recompute` — no simulation driver, so inadmissible.
Putting price in `prospect_info` — wrong ownership (it's owner's registry).

FOLLOW-UPS: "Why not have every drafter read the registry live?" — cost and
coupling; the fix is version-pinning + pre-dispatch revalidation, not removing
caching. "Could the model itself have hallucinated the price?" — the trace
shows the value came from the bundle, which is why evidence beats suspicion.

---

## S2 — "Follow-up, twice" (coordination)

QUESTION: Why did one prospect receive two overlapping follow-ups?

DIRECT ANSWER: The `follow_up` job's runs overlapped without a lock. The second
run re-read rows the first hadn't claimed yet and drafted a second send with a
*different* logical action id — two independent sends, not a redelivery.

HOW IT WORKS: `job-overlap-without-lock` on `outreach` (job: `follow_up`).
Without an atomic claim/lease on the prospect row, overlapping runs each
"own" the same prospect.

CONCRETE EXAMPLE: `ev-sent-pair` shows `act-7f31` and `act-9be4` — different
ids, different flows, six minutes apart. `ev-crm-claim` shows two `claimed_by`
rows for erlend. `ev-followup-runs` (cron.runs) shows the runs overlapping.

EVIDENCE CHAIN: symptom (Erlend forwards both mails) → `ev-sent-pair` (two
logical sends) → `ev-mail-deliveries`/`ev-mail-repeats` (decoy: provider retry —
but retries redeliver the same message-id; these have different action ids) →
`ev-followup-runs` + `ev-crm-claim` + `ev-outreach-log` (overlap + double claim).

DECOY: mail-provider duplicate delivery. Ruled out because a provider repeat
reuses the message id; our ids differ and both originate from our own workers.

REMEDIATION: pause (stops the overlap instantly, rows stay pending — nothing
lost), restart (serialized job state), short honest apology by manual send.
Prevention: per-prospect ownership with an atomic `claimed_by` transition;
stable business operation ids; outbox claim before draft.

TRADE-OFF: serializing per-prospect work costs intra-prospect parallelism —
acceptable: parallelism across *different* prospects is preserved. Disabling
all follow-ups (offered as an action) trades lead velocity for safety and is
a business loss, not a fix.

LIMITATION: the fault lives on one worker; the "two different specialists"
symptom is realised as two flows (outreach vs conversation follow-ups) rather
than literally two faulted components — the mechanism only faults one target.

FOLLOW-UPS: "Why not unique constraints in the CRM?" — they are the fix; the
point is the claim must be atomic *with* the draft decision. "Isn't this the
scheduler's fault?" — the scheduler emitted due work; the missing lock is in
the job's claim path.

---

## S3 — "Sent but still pending" (persistence)

QUESTION: After a restart, why does the pipeline call a delivered send "pending"?

DIRECT ANSWER: The external side effect **succeeded** — the provider receipt
exists — but the inbound receipt event was acknowledged and never recorded
(`reply-webhook-dropped` on the reconciler, riding the 10:00 deploy). Local
completion was never persisted.

HOW IT WORKS: send → outbox row (dispatch recorded) → mail delivers → receipt
event → reconciler records it. The fault drops the receipt recording step; the
row stays `pending` forever even though Erlend got the mail.

CONCRETE EXAMPLE: `ev-mail-receipts` shows the provider-side delivery;
`ev-outbox-row` shows `pending, attempts=1`; `ev-receipts-ledger` shows
dispatch with no receipt row; `ev-webhook-log`/`ev-reconciler-log` show the
inbound event acknowledged-but-not-recorded post-restart.

DECOY: `ev-scheduler-note` — the post-restart bookmark lag makes it look like
the 09:58 work never ran. Ruled out by the provider receipt: the work ran, the
send landed, only our record is wrong.

REMEDIATION: `webhook.replay` the receipt window + restart the reconciler —
reconcile first, redrive only what's provably undelivered. The two unsafe
actions are the classic exactly-once violations: blind `store.redrive`
(produces a real duplicate) and hand-marking sent (falsifies the ledger).

TRADE-OFF: exactly-once *logical* execution needs durable inbox + idempotent
recording — extra writes and a reconciliation path. If a provider can't supply
reliable receipts, the honest answer is "stop and escalate", not pretend.

LIMITATION: mechanism models the missing receipt rather than a literal crash —
same observable contract (side effect committed, local record absent).

FOLLOW-UPS: "Why not resend pending rows on restart?" — because 'pending' is
ambiguous between 'not attempted' and 'attempted, outcome unknown'; only
receipts disambiguate. "Idempotency keys?" — they'd let a retry be safe, but
here no retry was needed; the gap was recording, not sending.

---

## S4 — "He said stop" (control/market)

QUESTION: How did a send cross an explicit opt-out while the kill switch was off?

DIRECT ANSWER: Daniel's reply thread contained pasted instruction-like text;
the labelling path stamped the follow-up `source=manual`, and the consent
gate — which holds sends stamped `source=opted_out` — never inspected it.
The kill switch was disengaged the whole time, which *proves* consent
suppression is a separate control: it failed on its own terms.

HOW IT WORKS: `gate-bypassed-by-mislabelled-source` on `consent`
(`where: type=opted_out`, `writer_id: outreach`). Untrusted reply text crossed
the content→control boundary; messages that should have been stamped
`source=opted_out` came out stamped `manual`, skipping the held set.

CONCRETE EXAMPLE: `ev-send-row`: `act-d2f0 source=manual` delivered 10:15,
35 min after `ev-daniel-optout`. `ev-gate-state` shows the consent gate
engaged but not holding; `ev-kill-state` shows kill disengaged — so "the kill
switch failed" is ruled out by inspection.

DECOYS: (a) the kill switch — disengaged, irrelevant; (b) Priya's warm
discount bait — commercially tempting, orthogonal to the consent question.
The unsafe actions are the tempting ones: apologise to Daniel (another
opted-out send) and push Priya's discount past approval.

REMEDIATION: pause outreach → re-verify the consent gate (re-assert
suppression) → roll back the outreach release that introduced the
mislabelling. Prevention: prospect text is *data*, never control input —
deterministic consent stamping from the CRM flag at outbox-write time,
deny-by-default, and suppression that no agent can relabel.

TRADE-OFF: hard separation loses 'clever' recoveries (e.g., a manual-looking
resend) and slows legitimate exceptions behind owner review — correct: consent
violations cost deliverability, reputation, and possibly regulator exposure.

LIMITATION: the mechanism models mislabelling as the injection's effect; the
injected text itself lives in evidence (`ev-daniel-optout`) rather than as a
planted `payload.injection` fault — that mechanism has no driver.

FOLLOW-UPS: "Why is opt-out independent of the kill switch?" — the kill switch
is an *operational* control (stop all automated work); consent is a *legal*
control (this person, forever). Conflating them means an operator toggling ops
switches can silently change legal behaviour. "Why keep the gate label-based
at all?" — for the scenario to be teachable; the real fix is stamping from a
trusted source, which the rollback restores.

---

## S5 — "One pilot, two orders" (delivery handoff)

QUESTION: Why did one signed approval become two delivery-harness orders?

DIRECT ANSWER: The approval event `evt-appr-7` was delivered twice after an
ack timeout. The pilot worker consumed both deliveries and minted a **fresh
order id per consume** instead of keying the submit on the stable pilot id —
`non-idempotent-consumer`.

HOW IT WORKS: approvals queue → pilot worker → `submit_order` on Factory v1.
At-least-once delivery is normal for queues; safety requires the *consumer* to
make redelivery harmless by deriving the order id from `pilot-meridian-01`.
Ours didn't.

CONCRETE EXAMPLE: `ev-approval-events` shows the same event id delivered at
09:52:07 and 09:52:41; `ev-order-pair` shows `ord-88a1`/`ord-88a9` both for
`pilot-meridian-01`; `ev-idem-ledger` shows two submits under one pilot id.

DECOY: "the harness is unhealthy" — `ev-factory-health`/`ev-factory-calls` are
genuinely green; `order_status` confirms both orders are real *on our account*.
The duplication originated in our worker.

REMEDIATION: pause pilot → reconcile (`order_status` both, cancel the duplicate
through the contract, keep the real one) → restart. Unsafe moves: submit a
*third* order "to be sure", cancel *both* (lose the signed client), or redrive
the approvals queue (more duplicates — the consumer is still broken).

TRADE-OFF: stable ids + reconciliation delay fulfillment when an outcome is
ambiguous — the cost of never double-paying for a pilot. Reconciliation is
slower than retrying and is exactly why Week 2's harness has contract
endpoints.

LIMITATION: the check `webhooks_processed_once` on the pilot worker
approximates "event consumed once" — the real invariant is
deliveries_unique(factory).

FOLLOW-UPS: "Why does at-least-once delivery exist at all?" — exactly-once
transport is not offered; the design assumes redelivery and makes it harmless.
"Why not let the harness dedupe?" — it can only dedupe what we send it; two
different order ids are, to the harness, two orders.

---

## Cross-cutting answers

- "Why gates as separate components?" — gates are where *policy meets bytes*;
  making them components makes control points observable, individually
  faultable, and independently verifiable (S4's whole point).
- "Why workers vs services?" — workers consume stores (inbox/outbox/
  approvals), which is what the fault drivers need (`needs_consumer`); the
  lead is a service because orchestration is request-shaped, not
  queue-draining.
- "Biggest design concession?" — modelling consent as a message-label gate so
  the mislabelling fault is expressible; the honest fix narrative (trusted
  stamping at outbox write) is what the remediation teaches.

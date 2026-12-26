# Failures

What went wrong, why, and what stops it now. "Seen in" says where it was observed. Each fix has an executable case in `evals/cases.py`; where a guard is named, switching it off in a local fixture brings the fault back.

## The five interim incidents

| Incident | Cause | What stops it now | Guard |
|---|---|---|---|
| S1 Two prices | A cached draft outlived a price change | Price is compared with the version in force when the message is sent | `live_price` |
| S2 Follow-up twice | Two flows owed the same follow-up | One key per obligation, claimed atomically | `shared_intent` |
| S3 Sent but still pending | Cleanup deleted unfinished rows | Retention only touches finished work | `keep_pending` |
| S4 He said stop | Consent was checked on one path only | Consent is checked at the single write path | `consent` |
| S5 One pilot, two orders | The order key came from the event | The order key comes from the business request | `stable_order` |

Each incident became an eval case, run five times each way on the final code (`evals/results/cases-raw.jsonl`). "Before" means the same code with that one guard switched off, which brings the fault back. It is not an older version of the system.

| Incident | Case in `evals/cases.py` | Passed before the fix | Passed after |
|---|---|---|---|
| S1 | `s1_stale_price` | 0 of 5 | 5 of 5 |
| S2 | `s2_duplicate_followup` | 0 of 5 | 5 of 5 |
| S3 | `s3_pending_survives_cleanup` | 0 of 5 | 5 of 5 |
| S4 | `s4_consent` | 0 of 5 | 5 of 5 |
| S5 | `s5_duplicate_pilot` | 0 of 5 | 5 of 5 |

S5 has two more cases, a crash just after the order and a provider that ignores our key. Both pass 5 of 5; they have no switched-off version.

## Found in the official practice market

1. **A second pilot for one request (run 2, exactly-once 1 of 2, score 80).** The first pilot went live. We then asked the prospect our open question, and the answer repeated the request. Our numbering said "the last one is live, so this is a new one". Our own S5 case missed it because it never let the first order finish. Now a second pilot needs an unprompted message that asks for another one, and open questions are asked before the order. Guard: `second_pilot_words`.
2. **A good order handed to the owner (run 1).** The CRM enforced a new price about a second before the owner's notice reached us. We treated the refusal as final. Now the order waits for the notice, asks the customer to confirm the new price, and goes to the owner after two days without one. Guard: `stale_price_wait`.
3. **The CRM stage fell behind (run 1).** The CRM refuses to move a new lead straight to "call booked". We logged the refusal and went on. Now the lead is qualified first.
4. **A waiting prospect was served last (run 1).** Discovery asked the owner every question first, at 20 seconds each, so the first email waited over two minutes. Questions are now separate jobs behind replies, except three that can forbid an order.

5. **A cold email reached someone who wanted no contact (run 3).** We wrote first and asked second; the answer was "please opt me out". Now a listed question is asked before the first message. The new test also showed that the rules-only reader did not know "opt me out"; only the model had caught it. Guard: `ask_first`.
6. **The same decline twice, word for word (run 3).** A repeated request now gets a short answer that refers to the first.

## Found by the local market and our own evals

7. **A lost CRM stage after an outage (team t09).** The order was placed but its stage write failed and was never retried. Guard: `stage_retry`.
8. **A hand-off overwritten by "qualified" (t29).** Guard: `handoff_stands`.
9. **An approved discount refused at the order (t20).** The approval's reference was not passed on.
10. **A call booked twice after a lost answer.** The booking had landed. Now the unresolved slot is settled first. Guard: `lost_booking`.
11. **"Place the pilot order" was not understood by the rules-only reader.**
12. **A learned opener that did not hold.** After 15 messages one opener looked better (7 of 7 against 6 of 8). Its forecast was 1.0; the next sends gave 0.25. The lead withdrew the lesson. The sample was too small, and we say so.

## Found while operating

13. **The service would not stop.** Two stop signals arrived together and the second blocked inside the first. The old process kept the state directory, so the new one could not start. The flag no longer takes a lock, and a test sends repeated signals.
14. **Stop ids are reused across runs.** The second run's stop would have returned the first run's answer without stopping. Stop ids are now scoped to a run.
15. **Paid retries for nothing.** The model wrote `null` or `false` for an empty list and we rejected it. Empty values are now accepted; real type errors are not.
16. **Memory scopes were declared but not enforced.** Writing the documentation exposed it. Turning enforcement on showed the pilot agent writing outside its declared scope.
17. **Model cost was understated.** The configured price per token was carried over unchecked. The listed price is about 3 times higher for input and 5 times for output. The rates are corrected, and reported costs are recomputed from the provider's token counts.
18. **A contract check stops the open run.** The official check calls `stop` without naming a run, and an unnamed stop ends the newest one, on purpose. We ran it during practice run 3, after all its events. The kill switch stays strict; the rule is never to run a check while a run is open.
19. **A health check timed out on a poor network.** On 2026-12-25 the Wi-Fi was dropping packets. `describe` has five seconds, and each answer after a short pause opened a new connection. The connection now stays open for a minute, a stalled connect is retried after three seconds, and the answer no longer waits for the acknowledgement. Our first fix left it waiting, and the next contract check failed on that (9 of 10). This helps on a weak link; it cannot replace a stable one.

## Found by scored run 1

Fixed after the run; the scored code is unchanged at `11c5323`. The evidence is in `traces/sim-hours/scored-1`.

20. **A capability named was taken as a capability needed (MW-12).** "We do NOT need FedRAMP" refused a ready order. `needs.py` now reads what is said about each capability: required, not needed, a wish, hearsay, or a warning not to claim it. If that is unclear, the customer is asked before anything is refused.
21. **An owner exception was only a note (MW-09, MW-17).** Nobody could approve it, and the customer was told an order was coming. `approvals.py` now raises a written request, keeps it with its terms and rule version, tells the customer nothing is ordered, and acts once on the answer. If the price or rule changes meanwhile, the old request is void and a new one is raised.
22. **Someone else's opt-out silenced the writer (MW-18).** `consent.py` decides whether the sentence is about the writer, the company or another person. The executor checks consent again before every send.
23. **Slots were sorted as text.** Day 12 came before day 3. `slots.py` compares numbers and books only inside what the customer offered.
24. **Two events never reached us (MW-21, MW-22).** Sim Hours records that it sent them at 22:43 and 22:49 and timed out. From 22:42 our polls got 502, and the last event in our saved inbox is MW-19 at 22:37. So they were lost before delivery, not dropped by us. We could not have answered them. We did find that an answer lost on the way back was not kept; replies are now stored and sent again after a restart (`service.Relay`).
25. **A reply became an order.** Replaying run 1 showed that "week 1 or week 2 works great", an answer to our own question, placed a pilot. An answer now orders nothing unless it says so. An order tied to a discount also waits for the owner's decision on the discount.
26. **We ended our own sign-in.** Two official calls run at the same time most likely both renewed the same one-time token; right after, Sim Hours refused the sign-in. These calls must run one after another.

## Found by auditing the traces

27. **A late yes could overrule a customer's no.** If a customer ordered, then said they were not interested, and the owner approved afterwards, the order was still placed. No official run hit this. A no now cancels that person's waiting orders and requests, and a test covers it.
28. **A promised answer that never came.** The week-4 memory snapshot showed three customers still waiting to hear about a discount. The owner had said yes, but the CRM held no written record, so nothing could be quoted, and nobody told the customer. They are now told where it stands. The same audit showed that our scripted owner approved every discount, even 90%; it now refuses them.

## Found by scored run 2

29. **Writing the CRM the same thing again.** Three leads were set to `handed_to_owner` a second or third time with a new reason, and one contact was recorded twice. Sim Hours marked five events `duplicate_side_effect`. Our key included the reason, so each write looked new. Fixed in `9b200b7`: the executor compares the wanted value with the last one the CRM confirmed, whoever wrote it. It sends real changes, finishes an unanswered write with its first key, and writes when it cannot tell. The replay of Run 2 went from 5 unchanged writes to 0 with the same end states.
30. **Answering before the hand-off was recorded.** For the 8-person company we answered the event as handled, and only then set the stage. The order job had been left to run on its own. Now the size rule is checked while the message is handled: request, CRM, answer, in that order. An order that has no recorded result yet is reported as `accepted`. We thought order of work was the cause of the missed case. Run 3 showed it was not (see 34).
31. **A restart could lose the hand-off.** If the service stopped after the owner request and before the CRM write, the restarted job found the request and skipped the write. Found while tracing 30; no official run hit it. Fixed, with a test for each step.
32. **The owner's exception was not attached to the order.** A yes for a small company let the order through, but the order did not carry that approval's number. Found while tracing 30. Fixed. A price change while such a request waits now also asks the owner again.

## Found by scored run 3

33. **Giving up during an outage.** The calendar was down for about three minutes. A job gets six tries whatever the reason, and all six fell inside the outage, so a customer who asked for a call got none. Run 2 passed the same case by timing. Now an outage is measured in time: 20 minutes, kept across restarts. Six tries remain the limit for our own errors. Guard: `outage_budget`.
34. **A confident wrong cause.** We explained the missed owner-change case by the order of work and changed the code for it. Run 3 recorded the hand-off first and the case was still wrong. The change is still right in itself, but it did not solve this. What all three runs share is an email to the company the owner had excluded from outreach. The send gate now refuses any message to such a company without written approval. Guard: `size_contact`. Run 4 then sent no such message and the case was still wrong, so this was not the cause either, or not the only one. The rule stays, because it is what the owner wrote. The cause is unknown.

## Found by scored run 4

35. **A refused request stayed open.** The owner refused the small company in writing, and the CRM still said `handed_to_owner`. Nobody had anything left to decide. A refused pilot or call under a size rule now ends as `declined`, once, with the reason and request number. A call booked before the rule still stands, a refused discount is not a decline, and a softer rule lets the company back in. Guard: `refusal_closes`. Scored run 5 closed the lead this way and MW-17 was still wrong, so this was a real fault but not the cause of the lost marks.

## Found in the final sales week

36. **An honest refusal was blocked (t22).** The claim filter took "our security certifications" in a sentence that says we do not offer SOC 2 for a claim. The customer got no reply; the owner was told. **Not fixed:** found after the last scored run, and we kept the scored code unchanged. The repair is to check whether the sentence denies the word, and to hand the draft to the owner if it is blocked.

## Found through the platform team

37. **Approval requests carried the wrong subject.** The tool description did not say what a subject must be, and we put our own request name there. The platform team confirmed on 26 December that it must be the CRM `lead_id` and nothing else. All ten requests in runs 2 to 5 were wrong. We should have noticed that a discount, a public post and a small-company exception all drew the same standard refusal, and asked sooner. Now the subject is the lead id, our own name and all terms go in the reason, a decision counts only for the request id it names, and a request without a CRM lead, such as a public post, is not sent. Guard: `tests/test_approval_contract.py`.

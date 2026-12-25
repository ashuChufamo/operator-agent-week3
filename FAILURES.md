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
19. **A health check timed out on a poor network.** On 2026-12-25 the Wi-Fi lost 5 of 8 test packets. `describe` has five seconds, and each answer after a short pause opened a new connection. The connection now stays open for a minute, a stalled connect is retried after three seconds, and the answer no longer waits for the acknowledgement. Our first fix left it waiting, and the next contract check failed on that (9 of 10). This helps on a weak link; it cannot replace a stable one.

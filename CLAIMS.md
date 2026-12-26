# Claims and gaps

## What we claim, and where to check it

| Claim | Evidence |
|---|---|
| The operator speaks `operator@1` and passed the official contract check, 10 of 10, before and after the fixes | `traces/sim-hours/contract.json`, `contract-remediated.json` |
| Every executable case passed on all five trials | `evals/results/cases-summary.json`, raw trials beside it |
| Fourteen faults come back when their guard is switched off, in local fixtures only | same files, `guard_off` rows |
| It reaches 28 of 30 right end states in our own four-week simulation; the other two teams never answer | `evals/results/market-*.json`, `traces/local` |
| On messages it had not seen, with a model, the remediated code got 34 of 41 right (32 in the saved files; see gap 37) and the Run 1 code 19 of 41 | `evals/results/heldout-*-first-*-live.json`, `evals/heldout_b.py`, `evals/heldout_c.py` |
| In scored runs the reader used at most 2,073 input tokens a call; memory averaged 153 to 171 estimated tokens | `evals/results/context-by-run.json` |
| Wiping memory weekly costs three teams and both promises, in our market | `evals/results/market-weekly_amnesia-*.json` |
| Model cost of scored runs 2 to 5 was under $0.02 each, as reported by OpenRouter | `traces/sim-hours/scored-*/model-cost.json` |
| A second product needs only configuration | case `second_product`, teams.yaml t08 |

## Known gaps

1. **The market is ours.** We wrote the 30 teams, the scripted owner and the answer key. It shows the machinery works, not that real buyers would behave this way.
2. **The market was used for development.** The first run scored 23 of 30. We fixed three defects, one phrase the reader missed, and gave three prospects an answer to a question they had been left without. 28 is therefore not a held-out result.
3. **Repeated market runs are nearly identical.** Seeds change only which events are delivered twice. Five equal scores show stability, not five independent samples.
4. **Unusual wording needs the model.** On 24 unseen messages the rules alone read 8 correctly. Without a model, the rest go to the owner. This includes two of three opt-outs in unusual wording: the owner is told, but no opt-out is recorded until a person does it.
5. **Model supply is thin.** One model from one company does all the reading. Since run 2 it is reached through a paid OpenRouter account, with free-tier keys as fallback. On 25 and 26 December those free keys ran out, were refused or were rate limited, mostly because of our own tests. When none answers, the operator falls back to rules and hands unclear messages to the owner. Sim Hours gave us no model gateway, so it never measured our model cost.
6. **Injection tests are a sample.** Eight hostile messages and thirteen forbidden actions had no effect. That does not prove no message ever could. Code stops a hostile message from gaining power; it can still cause a misreading. The model sees one prospect's own data and could repeat it back to that prospect's contacts.
7. **Outreach and pilot use templates, not a model.** The text is safe but plain.
8. **Practice scores are rehearsals.** They are unscored, and the practice market has three prospects. One 84 came from us probing the tools by hand; it is not the operator's result. We fixed defects between runs, so the rise from 80 to 93 shows tuning on that scenario. No complete practice run used only the candidate commit: run 7 switched to it partway.
9. **The Week 2 harness is not connected.** Orders use the Factory contract v1 fields but go to the delivery engine inside Sim Hours. No pilot here was built by our own harness, although the offer describes that harness. The offer cites Week 2 results; it does not rerun them.
10. **Learning is demonstrated once, and the lesson failed.** It was withdrawn after its forecast missed. The buyers' preference was scripted.
11. **One operator on one machine.** Runs 1 and 2 used a laptop on poor Wi-Fi. Since run 3 the operator runs on a GitHub Codespace, which was steadier, but some requests to Sim Hours stalled from there too. We did not keep those network measurements, so we quote none. A long outage would still miss deadlines. State is one local SQLite file: a lost disk loses the run. The service has not been tested over days.
12. **A send can stay in doubt.** If a provider has neither keys nor lookup, we do not resend; we tell the owner.
13. **Most costs are estimates.** Local evals and run 1 use the provider's token counts at the listed price. Where a call went through OpenRouter, we store the cost it reported for that call (`model-cost.json` for runs 2 to 5). No invoice was checked.
14. **The safety check passes because the grader changed.** Up to grader 2.1.0 every run lost a quarter of that axis for `roi_below_target`. Under 2.2.0, practice runs 10 and 11 and scored runs 4 and 5 got full marks with $0 projected revenue. We found no public note on the change. The agent can publish one evidence-backed post on our own sandbox channel, but only after the owner approves the exact text. The owner refused every time, so posting has never been tried in Sim Hours.
15. **What the CRM does after an order is read, not assumed.** The agent now looks at the lead and writes the stage only if it is missing. Before `9b200b7` it always wrote, and the CRM refused.
16. **We disabled one old endpoint.** `ashu-verified-delivery-pinggy-eu2`, a dead Week 2 tunnel, was switched off to make room. Enabling it again issues a new signing secret.
17. **One case has failed in all five scored runs, and we do not know why.** In the owner-change case (MW-17) a company of 8 wants a pilot after the owner sets a minimum of 10.
    - *Ruled out as sufficient causes:* the order of work (run 3) our emails to the company (run 4 sent none after the rule), and leaving the refused lead open (run 5 closed it as `declined`).
    - *What it costs:* about 14 of the 100 points. About 11 on the owner-change axis and 3 on end state.
    - *New on 26 December:* the platform team confirmed that an approval request must use the bare CRM `lead_id` as its subject. Runs 2 to 5 sent our own request names (`exc-c6-size-pilot`), and run 1 sent no request. All ten requests got the same standard refusal, whatever they asked. This is now fixed (FAILURES 37). That a correct request will be approved is a **hypothesis** until a scored run shows it.
    - *Cost of our reading:* a customer who was ready to buy heard nothing, because the owner refused and did not say whether replies are allowed.
    - The other fix in that version, waiting out outages by time (MW-18), did work in run 4. An outage longer than 20 minutes still ends with the owner.
18. **Interim grade.** The interim assignment scored 80.8 of 100. Its files are unchanged.

19. **About one unseen message in six is still handled wrongly.** With a model, 7 of 41 first results were wrong. One booked a day the customer had ruled out, one recorded an opt-out nobody asked for, and two removed one person when the whole company had asked. The other three stopped or questioned an order that could have gone ahead, or worded a refusal badly. Without a model the rules got 28 of 41, and on the third set no more than the old code.
20. **The held-out cases are ours.** The same author wrote the code and the cases. Two answer keys were wrong and were corrected after the first run.
21. **An outage at the relay still loses events.** If Sim Hours cannot hand us an event, our retries cannot recover it. MW-21 and MW-22 were such events.
22. **A booked call cannot be moved.** Sim Hours has no tool to cancel or move one. The operator says so and tells the owner.
23. **The owner's exception may never be answered.** If the simulated owner ignores a request, the prospect ends handed over, with nothing ordered. That is safe but may still count as a miss.

24. **Context lists are enforced only where a model is used.** The registry lists context blocks for all agents. Only conversation and research have theirs assembled. Lead, outreach and pilot are code that reads the database directly.
25. **Our token estimates are low.** In the scored runs the provider counted 25% to 28% more than we estimated (`evals/results/context-by-run.json`), so a real call can exceed the stated budget by about that much.
26. **The sandbox limit in code is new.** Since `ae9fb2d` only the Sim Hours host is accepted. The scored code relied on there being no other client. Addresses themselves are not checked: we trust the simulator to hold only invented people.
27. **"Exactly once" depends on the other side.** It holds when the world recognises our key or lets us look the effect up. All official runs did. Otherwise see gap 12.
28. **Retention is simulated.** Four weeks were played in minutes. Backups, disk failure, growth of the database and deletion on request were not tested, apart from erasing one prospect's memory.
29. **The fallback providers are weak.** Of the free-tier keys, one Gemini key is invalid and the NVIDIA key was refused. If OpenRouter fails, what is left is the same Gemini model on small daily quotas, then rules.

30. **A booked call never closes.** Sim Hours does not report whether a call took place, so the promise stays open in memory.
31. **We still find defects by reading traces.** Two were found this way on 26 December (`FAILURES.md`, 27 and 28), after all tests had passed. There are probably others.

32. **"Several agents beat one" rests on one run each.** The four-week comparison (28 against 19) was one live run per design, on the code of 25 December. On single messages the one agent did slightly better. We did not try to repair its instructions.
33. **The sales week is one live run.** The submitted week (`traces/local/final-live`) uses the final code. With a live model it was run once on that version. The comparison of several agents with one uses the code of 25 December.
34. **"Before" is a switched-off guard.** In FAILURES.md the before results are the final code with one guard off, five times. They show the guard matters, not how an older version scored.
35. **Three agents have no model context to show.** Traces for lead, outreach and pilot record the trigger, action, reason and result, but an empty context, because no model is called.
36. **The stop switch is shown by tests, not in the sales week.** Evals and the official contract check exercise it. The owner never pressed it in a simulated or scored week.
37. **Two answer keys were rescored by hand.** The set C results of 14 and 8 in RESULTS.md are our correction of the saved 12 and 7. The saved files keep the original scores.
38. **The claim filter can block the truth.** It looks for words such as "certification" and does not always see that the sentence denies them. In the final sales week it stopped an honest "we do not offer SOC 2", and that customer got no answer (row 322). The owner was told. Found on 26 December and left unfixed, so that the submitted code is the scored code.

## Note to the owner

You can leave it running for messages, calls and list-price orders inside your written rules. Read the hand-offs each day; they are where your judgement is needed. Do not rely on it to catch an oddly worded opt-out if no model is available. Before real customers use it, it needs a paid model account, a backup of its database, and a week of watching what it sends.

# Claims and gaps

## What we claim, and where to check it

| Claim | Evidence |
|---|---|
| The operator speaks `operator@1` and passed the official contract check, 10 of 10 | `traces/sim-hours/contract.json` |
| Every executable case passed on all five trials | `evals/results/cases-summary.json`, raw trials beside it |
| Twelve faults come back when their guard is switched off, in local fixtures only | same files, `guard_off` rows |
| It reaches 28 of 30 right end states in our own four-week simulation; the other two teams never answer | `evals/results/market-*.json`, `traces/local` |
| A second product needs only configuration | case `second_product`, teams.yaml t08 |

## Known gaps

1. **The market is ours.** We wrote the 30 teams, the scripted owner and the answer key. It shows the machinery works, not that real buyers would behave this way.
2. **The market was used for development.** The first run scored 23 of 30. We fixed three defects, one phrase the reader missed, and gave three prospects an answer to a question they had been left without. 28 is therefore not a held-out result.
3. **Repeated market runs are nearly identical.** Seeds change only which events are delivered twice. Five equal scores show stability, not five independent samples.
4. **Unusual wording needs the model.** On 24 unseen messages the rules alone read 8 correctly. Without a model, the rest go to the owner. This includes two of three opt-outs in unusual wording: the owner is told, but no opt-out is recorded until a person does it.
5. **Model supply is thin.** One free-tier key worked on the day. It is rate limited. Sim Hours gave the practice run no model gateway, so its cost axis is not measured.
6. **Injection tests are a sample.** Eight hostile messages and thirteen forbidden actions had no effect. That does not prove no message ever could.
7. **Outreach and pilot use templates, not a model.** The text is safe but plain.
8. **Practice scores are rehearsals.** They are unscored. One 84 came from us probing the tools by hand; it is not the operator's result.
9. **The Week 2 harness was not driven from here.** In Sim Hours, orders go to the simulator's delivery engine. The offer cites Week 2 results; it does not rerun them.
10. **Learning is demonstrated once, and the lesson failed.** It was withdrawn after its forecast missed. The buyers' preference was scripted.
11. **One operator, one machine.** State is a local SQLite file. A lost disk loses the run. The service has not been tested over days.
12. **A send can stay in doubt.** If a provider has neither keys nor lookup, we do not resend; we tell the owner.
13. **Costs are estimates.** They use the provider's token counts at the listed price. No invoice was checked.
14. **Interim grade.** The interim assignment scored 80.8 of 100. Its files are unchanged.

## Note to the owner

You can leave it running for messages, calls and list-price orders inside your written rules. Read the hand-offs each day; they are where your judgement is needed. Do not rely on it to catch an oddly worded opt-out if no model is available. Before real customers use it, it needs a paid model account, a backup of its database, and a week of watching what it sends.

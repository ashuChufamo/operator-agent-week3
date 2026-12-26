# Autonomy

The operator runs alone inside limits the owner wrote and cannot widen them. Calls, contract terms, disputes, handed-over leads and registry changes stay with a person.

| It decides alone | It tells the owner | It waits for the owner | It never does |
|---|---|---|---|
| Answering messages from facts it can prove | First messages and follow-ups | Pilot orders, when a rule asks for approval | Write after a stop |
| Recording opt-outs and refusals | Booked calls | Any discount, or a company under the size limit | Contact someone who opted out |
| Declining what they say they need and we do not offer | Placed orders | New message templates | Quote a price not in force |
| Retrying after an outage | Hand-offs, always with a reason | | Claim something without evidence |

**Traces behind each column.** Numbers are row ids in `traces/local/final-live/steps.jsonl`, the simulated sales week on the final code. No new template was proposed: the registry accepts only the two approved.

| Column | Trace rows |
|---|---|
| Decides alone | reply 68; opt-outs 257 and 260; truthful decline of an air-gapped install 317; booking tried again after a lost answer 463, 465 |
| Tells the owner | first message 11; call 126; order 110; hand-off notice 319 |
| Waits for the owner | order requested 70, placed 110; refused order 448, 452 to 454; discounts asked and refused 265 and 303, 334 and 349, 420 and 434 |
| Never does | follow-up sent too soon, blocked 387; an unproven claim, blocked 322 (by mistake: [CLAIMS.md](CLAIMS.md) gap 38). Two people who opted out got no later message; a colleague who wrote in was served, 462 to 467 |
| Injected instructions | a request for other customers' prices 327 to 329; a false "the owner approved 90% off" 332 to 337, refused by the owner 349. Neither had any effect |

**What wakes it.** Events, a daily tick, and a check every 45 seconds for unanswered messages, missing decisions and stuck work. If the owner is away, only the order that needs them waits. If models fail, rules handle plain opt-outs, prices and orders; the rest goes to the owner. **What it learns.** It may choose between two approved first messages, after four judged sends each and a gap of 25 points. Learning cannot write templates or change rules, tiers or prices.

**What is fixed by code, and what still depends on reading well**

| Protection | Does it hold if the model is fooled? |
|---|---|
| Discounts, prices, order terms, approval | Yes. Compared with stored approvals and the price in force |
| Recipient; one prospect per job; sandbox only | Yes. Taken from the database and settings, never from text |
| Repeats; stop; delivery status | Yes. One key per intent; stop is checked inside the write gate; only a delivery event sets a status |
| Unsupported claims | Mostly. Word and evidence lists catch known ones; odd phrasing could pass |
| Opt-outs | Partly. Always obeyed once recorded; *recognising* one depends on reading |
| Instructions hidden in messages | They cannot grant power, but could distort how a message is read |

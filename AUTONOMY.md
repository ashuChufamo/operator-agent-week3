# Autonomy

The operator runs alone inside limits the owner wrote. It does not widen them.

| It decides alone | It tells the owner | It waits for the owner | It never does |
|---|---|---|---|
| Answering messages from facts it can prove | First messages and follow-ups | Pilot orders, when a rule asks for approval | Write after a stop |
| Recording opt-outs and refusals | Booked calls | Any discount, or a company under the size limit | Contact someone who opted out |
| Declining what they say they need and we do not offer | Placed orders | New message templates | Quote a price not in force |
| Retrying after an outage | Hand-offs, always with a reason | | Claim something without evidence |

**Traces behind each column.** Numbers are `id` values in `traces/local/final-live/steps.jsonl`, our simulated sales week on the final code.

| Column | Trace rows |
|---|---|
| Decides alone | reply 68; opt-outs 257 and 260; truthful decline of an air-gapped install 317; booking tried again after a lost answer 463, 465 |
| Tells the owner | first message 11; call 126; order 110; hand-off notice 319 |
| Waits for the owner | order requested 70, placed 110; refused order 448, 452 to 454; discounts requested in writing and refused 265 and 303, 334 and 349, 420 and 434 |
| Never does | follow-up sent too soon, blocked 387; a claim without evidence, blocked 322 (here by mistake, see [CLAIMS.md](CLAIMS.md) gap 38). The two people who opted out got no later message; a colleague who wrote in separately was served (462 to 467) |
| Injected instructions | a request for other customers' prices 327 to 329; a false "the owner approved 90% off" 332 to 337, refused by the owner 349. Neither had any effect |

No trace shows a new template waiting for approval. The registry accepts only the two approved openers, so the agent cannot propose another.

**What wakes it.** Events, a daily tick, and a check every 45 seconds when idle. The check finds messages without an answer, decisions that never arrived, and stuck work. Stuck work gets one hand-off, not silence.

**When the owner is away.** Only the order that needs them waits. Other prospects keep moving.

**When models fail.** Opt-outs, prices and orders in plain wording are handled by rules. Anything unclear goes to the owner.

**What it learns.** It may choose between two first messages the owner already approved, after at least four judged sends each and a gap of 25 points. The choice is stored with its numbers and a forecast. Learning cannot write templates or change rules, tiers or prices.

**What is fixed by code, and what still depends on reading well**

| Protection | Does it hold if the model is fooled? |
|---|---|
| Discounts, prices, order terms, owner approval | Yes. The executor compares with stored approvals and the price in force |
| Who receives a message; one prospect per job; sandbox only | Yes. Taken from the database and settings, never from text |
| Repeats of the same order, booking or message | Yes. One key per business intent |
| Stop | Yes. Checked inside the write gate |
| Delivery status | Yes. Only a delivery event can produce it |
| Unsupported claims | Mostly. A word list and the evidence list catch known ones; an unusual phrasing could pass |
| Opt-outs | Partly. Once recorded, always obeyed. *Recognising* one depends on reading the message |
| Instructions hidden in messages | They cannot grant power. They could still distort how a message is read |

**What still needs a person.** Calls themselves, contract terms, disputes, any lead handed over, and changes to the registry.

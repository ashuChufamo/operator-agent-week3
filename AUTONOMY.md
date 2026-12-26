# Autonomy

The operator runs alone inside limits the owner wrote. It does not widen them.

| It decides alone | It tells the owner | It waits for the owner | It never does |
|---|---|---|---|
| Answering messages from facts it can prove | First messages and follow-ups | Pilot orders, when a rule asks for approval | Write after a stop |
| Recording opt-outs and refusals | Booked calls | Any discount, or a company under the size limit | Contact someone who opted out |
| Declining what they say they need and we do not offer | Placed orders | New message templates | Quote a price not in force |
| Retrying after an outage | Hand-offs, always with a reason | | Claim something without evidence |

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

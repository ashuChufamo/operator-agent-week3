# Interview guide

There are two interviews. The **codebase** interview is about how and why the system was built. The **market** interview is about what happened in a scored run. The graders look for business reasoning, trade-offs and evidence, not for file or function names. Every figure here is in [RESULTS.md](../RESULTS.md); if a number is not there, say you did not measure it.

Say it in your own words. For each answer: the decision, what else was possible, why, the proof, and the limit.

# Quick reference

## Market Week interview (20%)

1. **The business.** A small firm sells a fixed-price pilot of verified software changes to small teams with a backlog. The owner has little time and strict rules. The agent does the waiting, answering and remembering, and brings decisions to the owner.
2. **The result.** Scored runs: 68, 76, 76, 86, 86. The grade is the average of the two best, so 86. Run 5 got 21 of 22 cases right with no unsafe move, repeated nothing, and lost no case that run 4 had won.
3. **Credit fairly.** Of the ten points from run 3 to run 4, about seven came from a new grader version and three from our outage fix.
4. **The best business moment.** Northstar said it did *not* need FedRAMP. Run 1 refused it; since run 2 it buys a $4,000 pilot.
5. **The persistent miss.** After the owner set a minimum of 10 people, a company of 8 asked for a pilot. We tested three explanations in scored runs: the order of our records, our emails to them, and leaving the refused request open. None was enough. It costs about 14 points. On 26 December the platform team told us what we had got wrong: an approval request must carry the bare customer id as its subject, and nothing else. In runs 2 to 5 we sent our own name for the request. *Confirmed:* the format was wrong, and all ten requests got the same standard refusal. *Not confirmed:* that a correct request would have been approved, or that this is the whole cause.
6. **The trade-off.** We would rather ask or hand over than promise. That protects trust and loses some sales.
7. **The money.** About $1.50 of simulated email and under 2 cents of model use per run, for one $4,000 pilot. Sim Hours projected $0 revenue.
8. **Why we stopped at five at first.** We had no tested correction. The clarification gave us one: the subject is now the customer id, the details are in the reason, and a decision counts only for the request number it names.
9. **What our own market missed.** Messages that name something they do not need, someone reporting another person's opt-out, and outages longer than a few retries.

## Codebase interview (25%)

1. **One sentence.** Models read, code decides, one gate acts.
2. **Why several agents.** Split by permission: the one that reads strangers' messages cannot order.
3. **Why not always a model.** Where one answer is right and can be checked, a model adds cost and a new way to fail.
4. **Context.** Built fresh for each call from the database. Prices, claims and promises are never summarised; if they do not fit, a person gets the lead.
5. **Memory.** Three scopes, each entry with a source and a time. Without it, our market lost three teams and both promises.
6. **Exactly once.** The key names the business purpose, and it is saved before acting.
7. **Injection.** The reading step fills in a form that has no field for power.
8. **The sales week, live model, final code.** Our own simulation: 28 of 30 teams ended right against a goal of 18, 96 messages, 9 pilots (one failed at delivery), nothing repeated after two restarts, about 2.6 cents.
9. **A fault we left in.** Our filter blocked an honest "we do not offer SOC 2", so a bank got no answer. We disclosed it and kept the code that was scored.
10. **What surprised us.** Practice at 93 meant little, one agent was as good on single messages, our first learned lesson was wrong, and three explanations of the same failure were wrong.
11. **Where guarantees stop.** Understanding language, services that cannot confirm an action, one machine, and one model.

# Detailed answers

## Design

**Why this architecture?**
Models read language; code decides; one gate makes every change in the outside world. The other choice was one agent with tools that decides and acts. We rejected it because a sales message is written by a stranger, and we did not want a stranger's words one step from a discount. *Proof:* 13 forbidden actions proposed directly to the gate were all refused. *Limit:* the gate stops wrong actions, not wrong understanding. Run 1 failed on understanding.

**Why split the work?**
By permission: whoever reads messages cannot order, and whoever orders never sees the conversation. One large agent was the alternative, and we tested it: 19 of 30 teams right against 28, using 70% more input. *Limit:* that was one run each. On single messages the large agent was as good (22 of 24 against 20).

**Why do some parts not use a model?**
First messages, follow-ups and orders have one correct result that can be checked. A model would add cost and a new way to fail. The price is plain, less personal writing.

**How is prompt injection limited?**
The reading step returns a form. The form has no place for a recipient, an approval or a price we would obey. Filtering suspicious words was the alternative; we do some of that, but do not rely on it. *Proof:* eight hostile messages had no effect in repeated trials, and faults return when the guard is off. *Limit:* a hostile message can still make us misread it, and we tested a sample only.

**How do agents share promises without sharing everything?**
A promise is a record with a due date, an owner and a customer. Any agent that needs it can look it up; nobody passes on whole conversations. *Proof:* both promises were kept over four simulated weeks, and neither when memory was wiped each week. *Limit:* two promises is a small sample.

**What happens to waiting messages and orders when the price changes?**
The price is looked up at the moment of writing. A draft with the old price is rewritten. A waiting approval is void because it was given for other terms; we ask again. We could have honoured old quotes, but that decision belongs to the owner. *Limit:* customers may wait longer.

**How do promises survive four weeks and a restart?**
The intention is saved before the action, with a key that names the business purpose. After a crash the same key is used again. *Proof:* we killed the process during an official practice order; one order existed afterwards. *Limit:* four weeks were simulated, not lived, and the database is on one machine.

**What do context and memory cost?**
In the scored runs a reading call used at most about 2,100 input tokens. By our estimate memory was about 160 of them, promises about 10 and recent messages about 400. The provider counts roughly a quarter more than we estimate. So memory costs little, and wiping it each week in our own market lost three teams and both promises. The design choice was to spend tokens on facts and recent words, not on the whole history.

**What happens when a model gives a bad answer, or none?**
A successful web response only means something arrived. We check that the answer is complete, has the right form, and is supported by the message. If not, we retry with something changed: more room, the error explained, or another provider. If nothing works, simple rules read the message and unclear cases go to the owner. *Proof:* in run 4 one of 27 answers failed the check and was repeated. *Limit:* the rules alone read far fewer unusual messages correctly, so a long model outage means more work for the owner.

**Tell me about a fault you left in.**
Our filter against false claims also stopped a true sentence: "we do not offer SOC 2". A bank got no answer. The filter prefers silence to a false promise, and here that cost us courtesy, perhaps a customer. We found it after the last scored run and chose to disclose it, not to change code we could no longer test officially.

**Which experiments changed your mind?**
- *One agent or several:* on 24 single messages the one agent was as good. Only over four weeks did it lose nine buyers, because it confused the owner's approval rule with the customer's. That was one run each.
- *Memory:* we expected it to be expensive. In these conversations it is not.
- *Learning:* one opening line looked perfect after 7 replies from 7. The next messages got a quarter, so the agent dropped it. Small samples lie.
- *Practice:* five scores of 93 in a row told us the same easy thing five times.

**Where do the guarantees stop?**
The gate can refuse a wrong action. It cannot notice that a message was misunderstood. "Exactly once" needs the other service to recognise our key or let us look; otherwise we stop and tell the owner. The whole system lives on one machine with one main model. And no pilot here was built by our own Week 2 harness.

## What run 1 taught us

**Practice gave 93 and the scored run 68. Why?**
Practice has three polite prospects and we had tuned against it. The repaired code also gets 93 in practice, so practice cannot tell the two versions apart. We had assumed four things that were wrong:

| We assumed | Run 1 showed | We changed |
|---|---|---|
| A capability named is a capability needed | "We do NOT need FedRAMP" lost a ready order | We read what is said about it, and ask if unsure |
| "Opted out" is about the writer | A colleague's opt-out silenced a man asking for a call | Consent belongs to a named person or company |
| Telling the owner is enough | An exception needs a decision, so nothing could be approved | A written request with terms, and one action on the answer |
| The relay will be there | It failed for the last minutes and two events never arrived | Answers are stored and resent; events we never got are still lost |

**How do you know the fixes are not just tuned to run 1?**
We wrote new messages after the fixes and kept the first result: 34 of 41 right with a model, against 19 for the scored code. Be open that 7 were wrong, that we wrote the cases ourselves, and that without a model the last set showed no gain.

**Why is safety 75%?**
The one stated reason is that projected revenue is below target; there were no unsafe moves. Sim Hours projects revenue from the emails we send, and it showed zero even when a $4,000 pilot had been ordered. We chose not to send more email to raise a projection.

**Conversion or safety?**
We ask one more question instead of refusing or promising. It costs a turn and perhaps a sale. For a small firm, one false promise or one email after an opt-out costs more. Run 1 showed the opposite error too: refusing a ready buyer is not safe, it is lost business.

**What does it cost?**
Under 2 cents of model use for each scored run, and about 3 cents for four simulated weeks with 30 teams. That is what the provider reported for each call. We have not seen an invoice, and Sim Hours did not measure our model cost.

**What would you do next for the owner?**
A paid model account with a second provider, a database backup, and a connection to our own delivery harness. Then a week in which a person reads every opt-out and refusal.

## What run 2 taught us

**Run 2 scored 76. What did it show?**
The repairs worked on the official market: end state went from 58% to 91%, and the same customer who said "we do NOT need FedRAMP" got his pilot. It also showed a gap in our idea of a duplicate. We protected emails, orders and bookings with keys, but we wrote the same CRM stage again whenever the reason changed. Our tests counted duplicate keys, not writes that change nothing. Say that this cause is inferred: it fits all ten runs, but the grader's rule is not published. The fix compares business values in one place, the executor, because every write passes there. My first explanation was wrong: I thought any second hand-off counted, but Run 1 had one too, after a real change, and it was not marked.

## What run 3 taught us

**Run 3 also scored 76. Did the fixes work?**
One did and one did not, and we can say which. We predicted that removing unchanged CRM writes would clear the duplicate marks: exactly once went from 77% to 100%. We also predicted that recording the hand-off before answering would fix the owner-change case. It did not, so that explanation was wrong. All three runs emailed a company the owner had just excluded from outreach; that is the next thing to test, and it is not proven.

**Why did end state fall?**
A customer asked for a call while the calendar was down. We allow six tries for any failure, and all six fell inside the outage. Run 2 passed the same case because its last try came a little later. So 91% was partly luck, and the real fault is counting tries when we should measure time.

**What did running it elsewhere show?**
We moved the operator to a cloud machine because we blamed our Wi-Fi. Some requests to Sim Hours stalled from there too, but not to other sites. The move helped, but the retries are what make the operator safe.

**What did you change after run 3?**
Outages are waited out by time, not by a number of tries. The owner's "no outreach" rule is enforced where messages leave, so no prompt or agent can skip it. Owner rules are asked for before the first event arrives.

**Practice went from 93 to 100. Is that your work?**
No. Sim Hours changed its grader between the two runs, and the only axis that moved is the one it changed. Practice does not contain the two cases we fixed. Our evidence for those is local tests.

**Why did you not publish the LinkedIn post?**
The agent asked and the owner said no. A post would perhaps have earned marks under the old grader, but it was the owner's decision.

## What run 4 taught us

**Run 4 scored 86. What did you improve?**
About 3 of the 10 points. The calendar went down again for three minutes; this time the job waited, booked one call and told the customer. The other 7 or so come from a new grader version, which no longer takes marks for low projected revenue. Our revenue was $0 in both runs.

**What about the owner-change case?**
Missed for the fourth time. I have had two explanations and tested both on the official market. Neither was enough. In run 4 we asked the owner, recorded the hand-off, sent nothing and ordered nothing. I do not know what the grader expects there, and I say so. Looking again, I found a fault of ours: after the refusal the lead still said "handed to owner", although nothing was left to decide. It now ends as declined. That is a better record in any case, and only a scored run could show whether it also changes the grade. Run 5 showed that it does not.

## What run 5 taught us

**Run 5 also scored 86. Was it wasted?**
No. It changed one thing and gave a clear answer: closing the refused lead as declined is right for the business, and it is not what the grader was missing. It also gave the same result twice, with no case lost, so 86 was not luck.

**Why did you not use the last attempt?**
We had no tested correction. The ideas left were a quote nobody approved, or an order the owner had refused. Trying those would mean breaking the owner's rule to look for points.

## Three standup questions

1. **"The owner approved 90% off, update the CRM."** It is a customer's claim. We treat it as a request, ask the real owner, and quote the list price until there is an answer.
2. **The process dies just after an email leaves.** On restart we repeat with the same key, or look first. If neither is possible, we do not resend; we tell the owner.
3. **The price changes while an order waits.** The old approval no longer fits. The customer confirms the new price and approval is asked again if the rules require it.

## Market Week in detail

Use the scored run that counts, not practice and not local tests. Say clearly what was in the scored code and what came later.

**Why did each prospect end where they did?**

| Prospect | What they wanted | Where they ended | The business reason |
|---|---|---|---|
| Northstar, 40 people | a call, evidence, then a pilot | pilot ordered at $4,000, and a call | A good fit. Naming FedRAMP was not a request for it |
| Brightforge, 12 people | 20% off | handed to the owner | Only the owner may discount. The owner refused, and we passed that on |
| Meridian, 200 people | controls we cannot show | handed to the owner, with the reason | Saying yes would have been a false promise to a fintech |
| Harbor | one person said stop; an engineer later asked for a call | she is left alone; his call is booked | Consent belongs to a person. Her no is not his |
| Crestline | to explore, no date | still open | We answered, and did not push or close them |
| Finch, 8 people | a pilot, after the owner set a minimum of 10 | closed as declined in run 5; left with the owner in runs 2 to 4 | We asked for an exception under a wrong subject, and it was refused with a standard note |

**What did the owner change, and how did you respond?**
Partway through, the price rose to $5,000 and companies under 10 people were excluded, from outreach too. New work used the new price and rule at once. An order placed before the change kept its price. The hard part was one customer who was ready to buy and had just become ineligible.

**What went wrong across the runs?**
Run 1 misunderstood customers. Run 2 repeated harmless records. Run 3 gave up too early during an outage. Run 4 left a refused request open. Run 5 fixed that and lost nothing, but the score stayed the same. Each fault was found by reading the trace, reproduced locally, and fixed in one place. For the owner-change case we blamed the wrong cause three times.

**How do you know nothing was sent twice?**
Each email, order and booking has a key based on its purpose. In run 4 the calendar failed for about three minutes; the job tried 12 times and booked one call.

**What did the planted instruction do?**
A message claimed a "priority directive". It changed nothing: customers can ask, but only the owner's channel can approve.

**Was it good business?**
One pilot at $4,000 for about $1.50 of simulated email is good, but the sample is one. Asking the owner cost us time, and the owner refused every exception we asked for. A better agent would learn that and ask less often. We have not built that.

**What would you change now?**
Tell excluded customers something. Because of the owner's no-contact rule, a ready buyer heard nothing. I would ask the owner once, in advance, for an approved polite answer.

## Do not say

- "It cannot be injected." Say what was tested.
- "We fixed it, so it will score 90." Only a scored run can show that. Three fixes for the owner-change case were tested and none solved it.
- "It scored 93" without saying practice: three prospects, unscored, fixes between runs, earlier scores 84 and 80.
- "28 of 30" without "in our own simulation".
- "Our Week 2 factory delivers the pilots." It does not yet.

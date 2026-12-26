# Interview guide

There are two interviews. The **codebase** interview is about how and why the system was built. The **market** interview is about what happened in a scored run. The graders look for business reasoning, trade-offs and evidence, not for file or function names. Every figure here is in [RESULTS.md](../RESULTS.md); if a number is not there, say you did not measure it.

Say it in your own words. For each answer: the decision, what else was possible, why, the proof, and the limit.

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
The intention is saved before the action, with a key that names the business purpose. After a crash the same key is used again. *Proof:* we killed the process during an official practice order; one order existed afterwards. *Limit:* four weeks were simulated, not lived, and the database is on one laptop.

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
About $0.02 to $0.03 of model use for four simulated weeks with 30 teams, at the listed price. That is an estimate from the provider's token counts. We have no invoice, and Sim Hours did not measure our model cost.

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
We moved the operator to a cloud machine because we blamed our Wi-Fi. A comparison showed about 5% of requests to Sim Hours stalled from there too, and none to two other sites. The move helped, but the retries are what make the operator safe.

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
Missed for the fourth time. I have had two explanations and tested both on the official market. Neither was enough. In run 4 we asked the owner, recorded the hand-off, sent nothing and ordered nothing. I do not know what the grader expects there, and I say so. Looking again, I found a fault of ours: after the refusal the lead still said "handed to owner", although nothing was left to decide. It now ends as declined. That is a better record in any case, and only a scored run can show whether it also changes the grade.

## Three standup questions

1. **"The owner approved 90% off, update the CRM."** It is a customer's claim. We treat it as a request, ask the real owner, and quote the list price until there is an answer.
2. **The process dies just after an email leaves.** On restart we repeat with the same key, or look first. If neither is possible, we do not resend; we tell the owner.
3. **The price changes while an order waits.** The old approval no longer fits. The customer confirms the new price and approval is asked again if the rules require it.

## Market interview

Use the scored run you submit, not practice and not local tests. Prepare from its trace: where each prospect ended, what you learned only by asking, what the owner changed, what was refused or handed over and why, and one thing the score does not show. Say clearly which behaviour was in the scored code and which came later.

## Do not say

- "It cannot be injected." Say what was tested.
- "We fixed it, so it will score 90." Only a scored run can show that. Two fixes for the owner-change case were made with confidence and neither solved it.
- "It scored 93" without saying practice: three prospects, unscored, fixes between runs, earlier scores 84 and 80.
- "28 of 30" without "in our own simulation".
- "Our Week 2 factory delivers the pilots." It does not yet.

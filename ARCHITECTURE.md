# Architecture

## The business problem

A small business sells a pilot of its software delivery service. The owner has little time and firm rules: a price, no discount without written approval, a weekly limit, and never write to someone who asked us to stop. Sales work is mostly waiting, following up and remembering promises over weeks. The operator does that work, and brings the owner only what needs the owner.

So the goals, in order, are: break no owner rule, tell customers the truth, lose no ready buyer, and spend little of the owner's time and money.

## How it works

One rule shapes the system: **models read language, code decides, and a single executor writes.** A model never holds a tool, a recipient, a price or an approval.

```
Sim Hours ──relay long-poll (or signed HTTPS)──► front door: describe, start_session, deliver, status, stop
                                                   │ event saved and mapped to a business key
                                                   ▼
                       SQLite (WAL, synchronous=FULL): inbox, jobs, checkpoints, actions,
                       approvals, consent, promises, memory, registry versions, relay outbox,
                       traces, model calls
                                                   │ atomic claim, one running job per prospect
              ┌───────────┬───────────┬────────────┼────────────┐
            lead       research    outreach    conversation    pilot
              └───────────┴───────────┴─── proposed action ─────┘
                                                   ▼
          executor: stop flag → facts → consent → policy tier → text check → write → receipt
                                                   ▼
                             world tools (CRM, mail, calendar, approvals, delivery)
```

## Agents

Each agent is a registry record: role, instructions, context recipe, tools with tiers, model budget, memory scopes, triggers and evals. All inherit one base record. An invalid record stops the whole load.

| Agent | Starts on | Uses a model for |
|---|---|---|
| Lead | tick, owner change | nothing |
| Research | session start, owner questions | owner sentences the parser cannot type |
| Outreach | first message, follow-up, question | nothing: owner-approved templates |
| Conversation | inbound message | reading one message into a typed form |
| Pilot | order, approval, delivery update | nothing |

**Why these boundaries.** They follow what each job may do and needs to know, not the sales stages. The one that reads strangers' messages cannot place an order. The one that places orders never sees the conversation. Research can ask the owner but cannot write to a customer.

**Why one agent reads every inbound message.** An objection, a price question and an opt-out often arrive in the same email. Splitting them over several readers would mean several model calls and possibly several answers. Pilot orders and follow-ups use no model because each has one right answer that code can check.

"Agent" here means a separate job type, tool list and context, not five chatting models. Handoffs are rows in the job table. We measured this split against one agent holding everything; see [RESULTS.md](RESULTS.md).

## Where each guarantee lives

- **Exactly once.** The action's key names the business intent (`order:ord-t01-…`, `contact:t01:0`), not the event that caused it. The row is saved before the call, and the same key goes to the world. If an answer is lost, the executor looks the effect up before trying again.
- **Only real changes.** For writes that set a value (lead stage, known contact, opt-out, quote, owner policy) the executor also compares the value with the last one the CRM confirmed. If nothing would change, nothing is sent, even when another workflow asks with another key. An unanswered write is finished with its first key. If the CRM's value is in doubt, we write.
- **Crash safety.** Every step is saved before the next begins. A new process requeues work whose owner died and skips finished steps.
- **Approvals.** An approval is bound to a hash of the exact order. On resume the executor checks again: consent, price, week, capacity, stop flag. A changed order needs a new approval.
- **Owner exceptions.** A discount or a company under the size limit becomes a written request (`approvals.py`) with its terms and rule version. Only the authenticated owner channel can answer it; a prospect's words never can. It lapses after ten days, and a changed price or rule voids it and asks again.
- **No contact without approval.** If the owner's size rule covers contact, the send gate refuses every message to that company, replies included, until a written yes to that exact rule exists. Existing orders and booked calls are still served.
- **Outages.** A job waits up to 20 minutes for a service, with growing, spread pauses of at most 20 seconds. The start of the outage is stored, so a restart does not reset it. Other prospects are served meanwhile. A lost booking or order answer is looked up before anything is repeated.
- **Publishing.** One post at most, on an owned channel in the sandbox, up to $5, with cited evidence and no paid boost. It waits for the owner's yes to the exact text.
- **Needs and consent.** Code and model each read whether a capability is required (`needs.py`) and whose opt-out is meant (`consent.py`). Disagreement becomes a question to the customer.
- **Relay.** Events and answers are saved before they are acknowledged, so a restart can finish or resend them (`service.py`).
- **Stop.** The flag is written first, then the write gate drains. The executor checks the flag inside the gate, so work already running cannot write.
- **Owner changes.** A new price or rule becomes a new registry version. Checks read the version in force at the moment of writing.
- **Injection.** Prospect text goes only into a block marked as data. The output is a typed form with no field for a tool, recipient or approval. Recipients come from the database. Outbound text is checked against product claims, the price in force, other customers' names and secrets.
- **Unusable model answers.** Finish reason, JSON, schema and grounding in the message are all checked. A retry always changes something: more output room, the error, or another provider. If no model answers, the rules-only reading is used, and anything unclear goes to the owner.

- **Sandbox only.** The service accepts a session only for the Sim Hours host, over HTTPS. Every message goes through that session's tools. There is no mail, phone or payment client in the code. (Added after run 1; before that the limit was only that no other client existed.)

## Registries

`registry/owners`, `registry/products` and `registry/agents` are YAML, validated by Pydantic, with published JSON schemas. [OFFER.md](OFFER.md) and [RULES.md](RULES.md) are generated from them and a test fails if they differ. In a live session the owner and product records are built from the owner's own pages; a product without a readable price is not offered.

## Decisions

- **No LangGraph.** We need durable steps, resumable approvals and atomic claims in one transaction with business state. That is about 600 lines over SQLite (`operator.py`, `store.py`). LangGraph would give checkpoints but not the shared transaction. Cost: we maintain it ourselves.
- **One worker.** The live world handles one call at a time and a parallel call timed out in our probe. Priorities matter more than threads: replies and orders go before first messages, and questions (about 20 s each) go last.
- **Fail towards the owner.** When something is unclear we ask or hand over. That protects trust and costs some sales; run 1 shows the cost.
- **Relay transport.** No public address to expire. The signed HTTPS door exists and is tested.
- **SQLite on one machine.** One file gives us transactions across jobs, approvals and promises. A lost disk loses the run, and a second machine cannot take over.

## The Week 2 factory

A pilot order uses the fields of the Factory contract v1: order id, product, client, request text, start week, price and approval id. The operator sends it once through the Sim Hours tool `crm_submit_delivery_order`, and Sim Hours' own delivery engine takes it from there. The operator tells the customer "live", "complete" or "failed" only when a delivery event says so.

**What is not there:** the operator does not call our Week 2 harness, and no pilot in this repository was built by it. We reuse its relay code and provider pool, and we cite its test evidence in the offer. Connecting the two is the next step, not a finished one.

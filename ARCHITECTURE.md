# Architecture

One rule shapes the system: **models read language, code decides, and a single executor writes.** A model never holds a tool, a recipient, a price or an approval.

```
Sim Hours ──relay long-poll (or signed HTTPS)──► front door: describe, start_session, deliver, status, stop
                                                   │ event saved and mapped to a business key
                                                   ▼
                       SQLite (WAL, synchronous=FULL): inbox, jobs, checkpoints, actions,
                       approvals, promises, memory, registry versions, traces, model calls
                                                   │ atomic claim, one running job per prospect
              ┌───────────┬───────────┬────────────┼────────────┐
            lead       research    outreach    conversation    pilot
              └───────────┴───────────┴─── proposed action ─────┘
                                                   ▼
                  executor: stop flag → facts → policy tier → text check → write → receipt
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

"Agent" here means a separate job type, tool list and context, not five chatting models. Handoffs are rows in the job table. We measured this split against one agent holding everything; see [RESULTS.md](RESULTS.md).

## Where each guarantee lives

- **Exactly once.** The action's key names the business intent (`order:ord-t01-…`, `contact:t01:0`), not the event that caused it. The row is saved before the call, and the same key goes to the world. If an answer is lost, the executor looks the effect up before trying again.
- **Crash safety.** Every step is saved before the next begins. A new process requeues work whose owner died and skips finished steps.
- **Approvals.** An approval is bound to a hash of the exact order. On resume the executor checks again: consent, price, week, capacity, stop flag. A changed order needs a new approval.
- **Owner exceptions.** A discount or a company under the size limit becomes a written request (`approvals.py`) with its terms and rule version. Only the authenticated owner channel can answer it; a prospect's words never can. It lapses after ten days, and a changed price or rule voids it and asks again.
- **Needs and consent.** Code and model each read whether a capability is required (`needs.py`) and whose opt-out is meant (`consent.py`). Disagreement becomes a question to the customer.
- **Relay.** Events and answers are saved before they are acknowledged, so a restart can finish or resend them (`service.py`).
- **Stop.** The flag is written first, then the write gate drains. The executor checks the flag inside the gate, so work already running cannot write.
- **Owner changes.** A new price or rule becomes a new registry version. Checks read the version in force at the moment of writing.
- **Injection.** Prospect text goes only into a block marked as data. The output is a typed form with no field for a tool, recipient or approval. Recipients come from the database. Outbound text is checked against product claims, the price in force, other customers' names and secrets.
- **Unusable model answers.** Finish reason, JSON, schema and grounding in the message are all checked. A retry always changes something: more output room, the error, or another provider. If no model answers, the rules-only reading is used, and anything unclear goes to the owner.

## Registries

`registry/owners`, `registry/products` and `registry/agents` are YAML, validated by Pydantic, with published JSON schemas. [OFFER.md](OFFER.md) and [RULES.md](RULES.md) are generated from them and a test fails if they differ. In a live session the owner and product records are built from the owner's own pages; a product without a readable price is not offered.

## Decisions

- **No LangGraph.** We need durable steps, resumable approvals and atomic claims in one transaction with business state. That is about 600 lines over SQLite (`operator.py`, `store.py`). LangGraph would give checkpoints but not the shared transaction. Cost: we maintain it ourselves.
- **One worker.** The live world handles one call at a time and a parallel call timed out in our probe. Priorities matter more than threads: replies and orders go before first messages, and questions (about 20 s each) go last.
- **Relay transport.** No public address to expire. The signed HTTPS door exists and is tested.
- **Week 2 reuse.** The relay mechanics, provider pool and test-gate evidence come from the Week 2 harness. In the market, orders go to the simulator's delivery engine.

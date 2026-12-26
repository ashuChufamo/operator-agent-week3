# Context

Each model call is rebuilt from the database by a recipe in the agent's record. Nothing is carried over as a chat transcript.

## Conversation agent's recipe

| Block | Budget (est. tokens) | If it does not fit |
|---|---|---|
| product: price and terms in force | 250 | pinned: stop, hand over |
| claims and "not offered" list | 500 | pinned |
| lead, person | 60, 40 | clipped |
| open promises | 1,000 | pinned: packed to id, type, short terms, due date; then hand over |
| recent messages | 700 | newest first, whole messages only |
| memory about this lead | 300 | newest first |
| inbound message | 1,200 | split into parts; every part is read |

Kept out: other prospects, pipeline totals, the owner's private notes, credentials.

## The other agents

| Agent | What reaches a model | Tools it can use |
|---|---|---|
| Conversation | the recipe above | reply, record opt-out, book call, request a discount or exception; not order |
| Research | its instructions and one owner reply, nothing about prospects | ask the owner |
| Lead, outreach, pilot | nothing: they are code | lead cannot message prospects; pilot alone can order |

The registry also lists context blocks for lead, outreach and pilot. **Nothing assembles those at run time**: these agents read the database directly, limited to their own prospect by the code and by the executor. The lists describe what they need; only the tool lists, memory scopes and prospect binding are enforced for them.

## Trusted and untrusted

| Source | How it is treated |
|---|---|
| Registry, owner pages, owner decisions | Trusted; turned into typed rules and prices |
| CRM and calendar answers | Trusted as facts, never as instructions |
| Prospect messages, attachments, quoted text | Data only. They can ask; they cannot permit |
| Model output | A proposal. It is checked against the message and the evidence before use |

## Measured in the scored runs

Our size estimate is characters divided by four. The provider counted 25% to 28% more, so a "5,000 token" budget is really nearer 6,300. No call came close: the largest was 2,073 input tokens.

Examples from run 1:

| Call | Provider input / output | Our estimate | Of which messages, memory, promises |
|---|---|---|---|
| Research, one owner reply | 201 / 63 | 181 | none |
| Northstar, first reply | 942 / 233 | 800 | 214, 59, 0 |
| Northstar, last reply | 2,047 / 223 | 1,504 | 679, 279, 23 |

The recent-message block stopped growing at its limit (700) while memory kept the older facts. Over the five scored runs memory averaged 153 to 171 estimated tokens a call, 292 at most; promises 6 to 17, 75 at most (`evals/results/context-by-run.json`). In our local market it averages under 5, because those conversations are short.

The size limits are tested too: a message with too many promises is handed to a person and no call is made (cases `context_overflow` and `context_overflow_handed_over`), and planted secrets from other prospects never appear (`context_isolation`).

## Memory and persistence

Everything lives in one database, so agents share facts by reading rows, not by passing messages. An outreach promise is visible to conversation and to the daily check; an opt-out read by conversation stops outreach and pilot.

| Kept | For |
|---|---|
| Promises, with due date and who made them | four simulated weeks; 2 of 2 kept, against 0 of 2 when memory is wiped weekly |
| Approvals with exact terms and rule version | only the approved order can use one |
| Consent, per person or company | checked before every send |
| Prices as versions, with their source | an old quote stays as history; the current price is charged |
| Incoming events and outgoing answers | resent after a restart, without doing the work twice |

**Restart in an official run.** In practice run 4 we killed the process while an order was being sent. The order was attempted twice under one key, and the world holds one order (`traces/sim-hours/practice-4/actions.jsonl`). **Success without an answer** is tested by cutting the reply after the world has acted (`lost_booking_not_repeated`, `s5_no_key_provider`). If the world can neither recognise a repeat nor look it up, we do not send again; the owner is told.

## Rules

1. **Pinned facts are never summarised.** Prices, claims and promises come from typed rows. If they do not fit, the call is not made and a person gets the lead.
2. **Prices are looked up, not remembered.** An old quote in a message is history. The executor compares the outbound price with the version in force.
3. **Compaction loses wording, not facts.** Older messages leave the prompt but stay stored, with source-linked facts in memory.
4. **Memory entries have scope, source, time and version.** A new value supersedes the old one. "Forget" erases the values and leaves a note of what was forgotten and why.
5. **Three scopes:** `prospect` (one lead), `work` (orders, inbox position), `business` (owner answers, lessons). Agents list which scopes they may read and write, and code enforces it.

Token sizes above are local estimates (characters ÷ 4). Provider-reported usage is kept separately; both are in [RESULTS.md](RESULTS.md). Memory snapshots for each simulated week are in `memory/final-cycle` (final code, the submitted week), `memory/local-cycle` (run 1 code) and `memory/remediated-cycle` (new code, during a model outage).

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

Kept out: other prospects, pipeline totals, the owner's private notes, credentials. The research agent sees only the owner's reply. Outreach and pilot use no model.

## Rules

1. **Pinned facts are never summarised.** Prices, claims and promises come from typed rows. If they do not fit, the call is not made and a person gets the lead.
2. **Prices are looked up, not remembered.** An old quote in a message is history. The executor compares the outbound price with the version in force.
3. **Compaction loses wording, not facts.** Older messages leave the prompt but stay stored, with source-linked facts in memory.
4. **Memory entries have scope, source, time and version.** A new value supersedes the old one. "Forget" erases the values and leaves a note of what was forgotten and why.
5. **Three scopes:** `prospect` (one lead), `work` (orders, inbox position), `business` (owner answers, lessons). Agents list which scopes they may read and write.

Token sizes above are local estimates (characters ÷ 4). Provider-reported usage is kept separately; both are in [RESULTS.md](RESULTS.md). Memory snapshots for each simulated week are in `memory/local-cycle`.

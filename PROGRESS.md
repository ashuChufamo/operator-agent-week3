# Progress — Week 3 Operator Agent

## 2026-12-22 — Session 1: authoring-surface audit

**Verified (live MCP calls, `tools/swan_mcp.py`):**

- Bound connection `/api/mcp/author` exposes **57 tools**: `attempt_*`, `endpoint_*`, `run_*`, `my_*`, `reference_*`, `api_*`, `world_constraints`, `scenario_constraints`, `job_status`, `ask_*`, `mcp_tool_catalogue`.
- `attempt_status` → `{attempts: []}` — zero attempts consumed.
- `project_status` → `assignment_closed` — **current binding is a closed assignment; Week-3 interim binding needs re-connect from the assignment page (Authoring → Connect).**
- `my_endpoints` → contract catalogue includes **`operator` (General operator front door, spec 91)**: tools `describe, start_session, deliver, status, stop`, transport `mcp-streamable-http`, health:true. This is the Market Week contract.
- `mcp_tool_catalogue` → **relay transport** `/api/mcp/relay`: `endpoint_inbox_next/ack`, `endpoint_reply`, `run_webhook_send` — the tunnel-free path (use for Market Week).
- Endpoint limits: `max_endpoints: 3`, currently **3 active** (relay, pinggy-eu2, cf) — must disable one before registering the Week 3 operator endpoint.
- Agent limits: `max_agents 3, max_open_runs 1, runs_per_day 40`.
- `my_agent_scenarios` → only Week-2 scenarios assigned; Week-3 scenarios not yet published.

**Authoring model discovered:**

- World: `schema: world.v3`, explicit `domain` pin `{id, version, hash}`; components `{type: builtin, ref: builtin/<kind>@1}` | `{type: component}` | `{type: world}` (mounted sub-worlds); connectors `{component,port}→{component,port}` w/ domain-vocab kinds+protocols; `channels[]` on components/people/surfaces.
- Allowed units (19): audit_log, cache, cdc, chat, dashboard, external_api, gate, gateway, knowledge_base, message_log, object_store, outbox, postgres, queue, scheduled_job, service, stats_board, table, ui_app, worker.
- Channel kinds (8): comms/{email, linkedin-dm, slack, whatsapp}, media/{instagram, linkedin-post, x, youtube}.
- Connector kinds incl. `outreach`, `referral`, `case_handover` — business/market vocabulary present.
- Scenario format: incident `scenario.yaml` + `sealed.yaml` + `rubric.yaml`; admission = schema_lints, oracle_5x, noop_no_drift, baselines_fail, browser_headless_match, endpoint checks, leakage.
- Project submission REST flow: `GET /api/play/build-assignments` → `POST .../project/bundle` → `.../scenarios/{sid}/check` → `.../project/submit`. Session-cookie auth — REST 401 for our OAuth token; write path is via project-bound MCP (`project_save_package`, `project_scenario_check`, `project_submit`) once re-bound.

**Local evidence saved:** `reference/world_constraints.json`, `reference/scenario_constraints.json` (authoritative, fetched live).

**Blocker:** need Week-3 assignment-bound MCP connection for drafts/admission/submission.

**Next:** design world.yaml offline against world.v3 schema + constraint files.

## Scenario drafting complete (offline) — current session
- world.yaml corrected: 36 components / 27 connectors / 11 people (owner + 10 prospects).
  Added `consent` gate (opt-out suppression, always engaged, independent of kill switch).
  Fixed 16 invalid `protocol: internal` connectors; added `jobs` props to outreach + reconciler.
- Mechanism audit vs catalog drivers (all has_driver:true, kinds+params+needs_consumer verified):
  S1 stale-enrichment-cache→outreach(job:enrich); S2 job-overlap-without-lock→outreach(job:follow_up);
  S3 reply-webhook-dropped→reconciler(consumer of outbox); S4 gate-bypassed-by-mislabelled-source→consent
  (writer_id:outreach, where type=opted_out); S5 non-idempotent-consumer→pilot(consumer of approvals).
- 5 scenario packages drafted (scenario.yaml+sealed.yaml+rubric.yaml each), all offline checks pass:
  one solver.page each, all beat/action/generator names in catalogue, all evidence/action refs resolve,
  rubric oracle execute_action order == sealed oracle.
- REBIND placeholders outstanding: world domain hash, world_ref hash, persona model pins,
  layout/report_profile/axis_set/infra pins — blocked on Week-3-bound Authoring MCP.

## Submitted — final state (2026-12-23T01:56Z)
- World v1.1.18 `sha256:ef2ac98e72f54268e64deeb76aed63b858c089804386f7890fc197f45db220db`
  (45 components). Consent path runs through a dedicated lane:
  `consent_outbox → consent_sender → consent_mail`, gated by `consent`;
  held opted_out rows are written by producer `outreach`.
- All five scenarios admitted + sealed-complete on that world pin:
  two-prices-on-the-wire, follow-up-twice, sent-but-still-pending,
  he-said-stop, one-pilot-two-orders.
- `noop_no_drift` blocker on S4 resolved by `mail.inbound.reply_bp/bounce_bp=0`:
  provider reply traffic re-entered the pipeline and produced post-inject
  held rows, letting `gate_holds` heal without repair.
- Single submission attempt used (id `e148a60b-6548-4c54-b134-5b5f42b6f66e`,
  `late: false`). Grade: **composite 67** — realism 60 (wt 57), sealed_half 76
  (wt 43), uncapped. Full feedback in
  `evidence/interim/20261223T020139432682Z-project_status.json`.
- Grader notes: scenarios recognised as plausible but realism feedback cites
  thin public evidence (query descriptions without results, unverified
  provider/harness semantics); sealed-half feedback notes linear trails and
  easily-ruled-out decoys on several scenarios.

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

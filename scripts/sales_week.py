"""Sums up the submitted four-week sales simulation from its own traces: evals/results/sales-week.json.
Usage: python scripts/sales_week.py [week]   week is final-live (default, final code) or specialist-live (25 December code). No model, no network."""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
R = Path(__file__).resolve().parents[1]
W = sys.argv[1] if len(sys.argv) > 1 else "final-live"
D = R / "traces/local" / W
rows = lambda n: [json.loads(x) for x in (D / f"{n}.jsonl").read_text().splitlines()]
steps, events, writes = rows("steps"), rows("events"), rows("world_writes")
res = json.loads((R / f"evals/results/market-{W}.json").read_text())
by = defaultdict(list)
for w in writes:
    by[w["tool"]].append(w)
sends, orders = by["world_channel_send"], by["crm_submit_delivery_order"]
acts = [s for s in steps if s["step"] == "action"]
decided = {e["payload"]["approval_id"]: e["payload"]["approved"] for e in events if e["kind"] == "approval.decided"}
states = defaultdict(list)
for e in events:
    if e["kind"] == "delivery.updated":
        states[e["payload"]["order_id"]].append(e["payload"]["stage"])
agent, day = defaultdict(lambda: [0, 0, 0, 0.0]), defaultdict(lambda: [0, 0.0])
for s in steps:
    a = agent[s["agent"]]
    a[0] += 1; a[1] += s["step"] == "action"; a[2] += s["step"].startswith("model:"); a[3] += s["cost_usd"] or 0
    day[s["at_v"][:10]][0] += s["step"].startswith("model:"); day[s["at_v"][:10]][1] += s["cost_usd"] or 0
opted = {w["person_id"]: w["_day"] for w in by["crm_record_opt_out"]}
out = {
    "label": "LOCAL SIMULATION, not a Sim Hours result", "source": f"traces/local/{W}, market-{W}.json",
    "goal": res["goal"], "right_end_states": res["right_end_states"], "end_states": dict(Counter(t["end"] for t in res["teams"])),
    "messages_sent": len(sends), "messages_blocked_by_policy": [{"rule": s["rule"], "kind": s["action"].get("kind"), "lead": s["lead_id"], "why": s["outcome"].get("code")} for s in acts if s["outcome"].get("status") == "blocked"],
    "actions_by_tier": dict(Counter(s["tier"] for s in acts)),
    "owner_requests": {"sent": len(by["teamchat_request_approval"]), "approved": sum(decided.values()), "refused": sum(not v for v in decided.values())},
    "messages_citing_each_claim": dict(sorted(Counter(r for w in sends for r in (w.get("evidence_refs") or [])).items())),
    "opt_outs_recorded": len(opted), "messages_after_opt_out": sum(w["to"] in opted and w["_day"] > opted[w["to"]] for w in sends),
    "restarts": 2, "repeated_keys": {t: len(v) - len({w["idempotency_key"] for w in v}) for t, v in by.items()},
    "repeated_messages": res["checks"]["duplicate_messages"], "repeated_orders": res["checks"]["duplicate_orders"], "repeated_bookings": res["checks"]["duplicate_bookings"],
    "events": len(events), "events_delivered_twice": res["metering"]["redelivered"],
    "pilots": [{"order": o["order_id"], "price_usd": o["price_cents"] / 100, "approval": o["approval_id"], "states": states[o["order_id"]]} for o in orders],
    "by_agent": {k: {"steps": v[0], "actions": v[1], "model_calls_traced": v[2], "usd": round(v[3], 6)} for k, v in sorted(agent.items())},
    "by_day": {k: {"model_calls_traced": v[0], "usd": round(v[1], 6)} for k, v in sorted(day.items())},
    "all_model_calls": res["metering"]["provider_reported"], "usd_total_all_calls": res["metering"]["cost_usd_at_list_price"], "usd_by_day_all_calls": {k[:10]: v["usd"] for k, v in res["metering"]["by_day"].items()},
    "cost_basis": res["metering"]["cost_basis"],
}
(R / ("evals/results/sales-week.json" if W == "final-live" else f"evals/results/sales-week-{W}.json")).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
print(json.dumps(out, indent=1, ensure_ascii=False))

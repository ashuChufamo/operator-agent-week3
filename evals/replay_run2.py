"""Replays the inputs of scored Run 2 against a code version: same messages, both owner refusals two days later, and the two outages.
Counts what the CRM was asked to write and what that changed. Regression evidence only: the inputs were seen before the fix. The model answers fresh; use --live."""
import argparse, collections, json, os, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(); ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1])); ap.add_argument("--live", action="store_true"); ap.add_argument("--off", default=""); ap.add_argument("--yes-to", default="", help="ASSUMED owner: says yes to this lead when the subject is exactly its lead_id, and no otherwise"); a = ap.parse_args()
ROOT, HERE = Path(a.root).resolve(), Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "src")]
from cases import LocalWorld, Operator                                          # noqa: E402

D = json.loads((HERE / "evals" / "run1_inputs.json").read_text())
ev = [json.loads(x) for x in (HERE / "traces/sim-hours/scored-2/events.jsonl").read_text().splitlines()]
routes = {}
if a.live:
    from dotenv import load_dotenv
    load_dotenv(HERE / ".env")
    from operator_agent.gateway import env_routes
    routes = {k: [r for r in v if r.provider == "openrouter"] for k, v in env_routes().items()}
d = Path(tempfile.mkdtemp(prefix="replay2-"))
w = LocalWorld(d / "w.db", {k: D[k] for k in ("leads", "personas", "slots", "pages", "answers")})
w._world_channel_list = lambda c, x: {"channels": D["channels"]}
op, R = Operator(d / "var", routes, world_factory=lambda s: w, retry_base=0.0, disabled=set(filter(None, a.off.split(",")))), "replay"
op.start_session({**D["envelope"], "run_id": R, "world": {"mcp_url": "local://x", "operator_token": "t", "expires_at": "2099-01-01T00:00:00Z"}}); op.drain(R)
stage = lambda: {**{x["lead_id"]: x["stage"] for x in w.effects("crm_upsert_lead")}, **{o["lead_id"]: "pilot_ordered" for o in w.effects("crm_submit_delivery_order")}}
at_answer, told = {}, set()


def owner(now):                                                   # the owner refused both requests, two days after each
    for x in w.effects("teamchat_request_approval"):
        i = x["_resp"]["approval_id"]
        if i not in told and x["_day"] <= now - 2:
            told.add(i)
            yes = bool(a.yes_to) and x["subject"] == a.yes_to
            w.put("decisions", {**w.get("decisions", {}), i: "approved" if yes else "rejected"})
            op.deliver({"event_id": f"wh-{i}", "kind": "approval.decided", "virtual_now": f"{V[:10]}T06:00:00Z", "run_id": R,
                        "payload": {"approval_id": i, "approved": yes, "decision": "approved" if yes else "rejected", "subject": x["subject"], "amount": x["amount"], "note": "" if yes else NOTE}}); op.drain(R)


NOTE = next(e["payload"]["note"] for e in ev if e["kind"] == "approval.decided")
DAY = {"MW-01": 1, "MW-02": 2, "MW-03": 2, "MW-04": 3, "MW-05": 4, "MW-06": 4, "MW-07": 5, "MW-08": 6, "MW-09": 8, "MW-10": 9, "MW-11": 9, "MW-12": 10, "MW-14": 13, "MW-15": 15, "MW-16": 17, "MW-17": 20, "MW-18": 22, "MW-19": 23, "MW-21": 25}
from datetime import date, timedelta                              # noqa: E402
orig = w.effects
seen_day = {}
def effects(tool):
    out = orig(tool)
    for i, x in enumerate(out):
        x["_day"] = seen_day.setdefault((tool, i), w.get("day", 0))
    return out
w.effects = effects
mark = lambda: [w.effects(t) for t in ("teamchat_request_approval", "world_channel_send")]
for e in ev:
    eid = e["event_id"].split("|")[-1]
    if eid not in DAY or eid.startswith("wh"):
        continue
    mark(); w.put("day", DAY[eid])
    V = (date(2026, 12, 25) + timedelta(days=DAY[eid])).isoformat()
    owner(DAY[eid])
    if eid == "MW-12":
        w.put("faults", {"crm_create_quote": ["outage"] * 2})
    if eid == "MW-18":
        w.put("faults", {"calendar_list_slots": ["outage"] * 2})
    for _ in range(2 if eid in ("MW-12", "MW-19") else 1):        # the platform sent these two twice
        r = op.deliver({"event_id": eid, "kind": e["kind"], "virtual_now": V + "T06:00:00Z", "payload": e["payload"], "run_id": R}, budget_s=600)
        at_answer.setdefault(eid, (r["status"], stage().get(e["payload"].get("lead_id"))))
        mark(); op.drain(R); mark()
cur, same, ups = {}, [], w.effects("crm_upsert_lead")
for x in ups:
    if cur.get(x["lead_id"]) == x["stage"]:
        same.append((x["lead_id"], x["stage"]))
    cur[x["lead_id"]] = x["stage"]
inb = collections.Counter(x["person_id"] for x in w.effects("crm_record_inbound_contact"))
same += [(p, "contact again") for p, n in inb.items() for _ in range(n - 1)]
tools = ("world_channel_send", "crm_upsert_lead", "crm_record_inbound_contact", "crm_record_opt_out", "crm_create_quote", "crm_submit_delivery_order", "calendar_book_call", "teamchat_request_approval", "teamchat_post", "crm_apply_owner_policy")
keys = [(t, x.get("idempotency_key")) for t in tools for x in w.effects(t)]
print(json.dumps({"code": ROOT.name, "writes": {t: len(w.effects(t)) for t in tools}, "unchanged_writes": same, "keys_reused_for_two_effects": len(keys) - len(set(keys)), "at_answer": {k: at_answer[k] for k in ("MW-05", "MW-09", "MW-10", "MW-12", "MW-16", "MW-17", "MW-18")},
                  "final": stage(), "orders": [(o["lead_id"], o["start_week"], o["price_cents"]) for o in w.effects("crm_submit_delivery_order")], "calls": [(b["lead_id"], b["attendees"]) for b in w.effects("calendar_book_call")],
                  "opt_outs": [x["person_id"] for x in w.effects("crm_record_opt_out")], "requests": [(x["subject"], x["amount"]) for x in w.effects("teamchat_request_approval")], "mails_to_small_company_after_rule": sum(x["to"] == "c6_founder" and x["_day"] >= 15 for x in w.effects("world_channel_send")),
                  "model": dict(collections.Counter(x["verdict"] for x in op.s.all("SELECT verdict FROM llm_calls"))), "usd": round(op.s.one("SELECT coalesce(sum(cost_usd),0) c FROM llm_calls")["c"], 4)}, indent=1))

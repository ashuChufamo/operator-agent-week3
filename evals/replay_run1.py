"""Replays the inputs recorded in scored Run 1 against a code version, in the local world. Regression evidence only: these inputs were seen before the fix.
The owner's side is ours: exceptions for the small company are allowed, the claimed discount is refused, and the day-23 chat message comes before the decisions are read."""
import argparse, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "evals"), str(ROOT / "src")]
from cases import LocalWorld, Operator                                          # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--root"); ap.add_argument("--live", action="store_true"); ap.add_argument("--no-exception", action="store_true"); ap.add_argument("--texts", action="store_true"); a = ap.parse_args()
D = json.loads((Path(__file__).parent / "run1_inputs.json").read_text())
routes = {}
if a.live:
    from dotenv import load_dotenv
    [load_dotenv(f, override=False) for f in filter(None, os.getenv("OPERATOR_EXTRA_ENV", "").split(":"))]
    from operator_agent.gateway import env_routes
    sys.path.insert(0, str(ROOT))
    from market.run import paced
    routes = {k: [paced(r) for r in v if r.provider == os.getenv("EVAL_PROVIDER", "gemini_k2")] for k, v in env_routes().items()}
d = Path(tempfile.mkdtemp(prefix="replay-"))
w = LocalWorld(d / "w.db", {k: D[k] for k in ("leads", "personas", "slots", "pages", "answers")})
op = Operator(d / "var", routes, world_factory=lambda s: w, retry_base=0.0)
if D.get("channels"):
    w._world_channel_list = lambda c, x: {"channels": D["channels"]}
R = "replay"
op.start_session({**D["envelope"], "run_id": R, "world": {"mcp_url": "local://x", "operator_token": "t", "expires_at": "2099-01-01T00:00:00Z"}}); op.drain(R)


def decisions(at):
    dec = w.get("decisions", {})
    for x in w.effects("teamchat_request_approval"):
        i = x["_resp"]["approval_id"]
        if i not in dec:
            dec[i] = "rejected" if "disc" in x["subject"] or a.no_exception else "approved"
    w.put("decisions", dec)


for e in D["events"]:
    if e["kind"] == "chat.message":
        decisions(e["virtual_now"])
    op.deliver({**e, "run_id": R}, budget_s=600); op.drain(R)
op.deliver({"event_id": "MW-21", "kind": "tick", "virtual_now": "2027-01-19T06:00:00Z", "payload": {"day": 25}, "run_id": R}); op.drain(R)
last = {}
for x in w.effects("crm_upsert_lead"):
    last[x["lead_id"]] = (x["stage"], x["reason"][:170])
print(json.dumps({"root": ROOT.name, "live": a.live, "final": last, "requests": [(x["subject"], x["amount"]) for x in w.effects("teamchat_request_approval")], "orders": [(o["lead_id"], o["start_week"], o["price_cents"]) for o in w.effects("crm_submit_delivery_order")],
                  "calls": [(b["lead_id"], b["slot"], b["attendees"]) for b in w.effects("calendar_book_call")], "opt_outs": [x["person_id"] for x in w.effects("crm_record_opt_out")], "model": dict(__import__("collections").Counter(x["verdict"] for x in op.s.all("SELECT verdict FROM llm_calls"))), "tokens": tuple(op.s.one("SELECT sum(in_tokens),sum(out_tokens) FROM llm_calls")), "messages": len(w.effects("world_channel_send"))}, indent=1))
if a.texts:
    for m in w.effects("world_channel_send"):
        print("\n->", m["to"], "|", m["payload"]["subject"], "|", m["payload"]["text"].replace("\n", " ")[:600])
if os.getenv("DEBUG"):
    print([tuple(x) for x in op.s.all("SELECT action,status,world_id,note,requested_v,decided_v FROM approvals")])
    print([tuple(x) for x in op.s.all("SELECT kind,key,status,outcome,reason FROM jobs WHERE kind IN ('approval','owner_message','pilot')")])
    print([tuple(x) for x in op.s.all("SELECT provider,verdict,detail FROM llm_calls WHERE verdict!='ok'")][:6])

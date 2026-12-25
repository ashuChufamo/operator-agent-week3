"""Same 24 labelled messages, same history, same model and prompt task. Only the agent record differs.
  arms: specialist (conversation agent) | unified (all tools and blocks) | reduced (no memory or history) | rules (no model)
Writes every raw reading to evals/results/compare-<arm>.jsonl."""
import argparse, json, sys, time
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "evals"), str(ROOT / "market")]
import os
from dotenv import load_dotenv
from cases import Rig
from run import paced, unified_registry
from operator_agent.gateway import env_routes
from operator_agent.interpret import Reading

ap = argparse.ArgumentParser(); ap.add_argument("arm", choices=["specialist", "unified", "reduced", "rules"]); ap.add_argument("--trial", type=int, default=1); a = ap.parse_args()
for f in filter(None, os.getenv("OPERATOR_EXTRA_ENV", "").split(":")): load_dotenv(f, override=False)
D = yaml.safe_load((ROOT / "evals/inbox.yaml").read_text())
routes = {} if a.arm == "rules" else {k: [paced(r) for r in v if r.provider == os.getenv("EVAL_PROVIDER", "gemini_k4")] for k, v in env_routes().items()}
r = Rig({"memory", "history"} if a.arm == "reduced" else set(), routes=routes)
if a.arm == "unified": r.op.reg = unified_registry()
r.start(drain=False); r.op.run_one("run-1"); s, op = r.op.s, r.op
for i, h in enumerate(D["history"]):
    s.x("INSERT INTO messages(run_id,lead_id,person_id,direction,subject,body,at_v,ref) VALUES('run-1','a','a_cto',?,?,?,?,?)", h["dir"], "earlier", h["body"], "2026-12-01T09:00:00Z", f"h{i}")
for k, v in D["memory"].items(): s.remember("run-1", "prospect", "a", k, v, "h1", "2026-12-01T09:00:00Z")
for i, c in enumerate(D["commitments"]):
    s.x("INSERT INTO commitments(id,run_id,lead_id,person_id,type,terms,source,agent,status,created_v,version) VALUES(?,'run-1','a','a_cto',?,?,'h1','conversation','open','2026-12-01T09:00:00Z',1)", f"c{i}", c["type"], c["terms"])
s.x("UPDATE registry_versions SET data=json_set(data,'$.model_budget_usd',5,'$.model_calls_per_day',1000) WHERE kind='owner'")
out, agent = open(ROOT / f"evals/results/compare-{a.arm}-t{a.trial}.jsonl", "w"), op.reg.agent_for("reply")
for m in D["messages"]:
    jid = op.enqueue("run-1", "reply", f"cmp:{m['id']}", "a", {"body": m["text"], "from_person": "a_cto"})
    job = s.one("SELECT * FROM jobs WHERE job_id=?", jid)
    n0 = s.one("SELECT coalesce(max(id),0) n FROM llm_calls")["n"]
    raw = op.wf.reading(job, agent, m["text"], "a_cto", time.time() + 90)
    R = Reading.model_validate({k: v for k, v in raw.items() if k != "model"})
    miss = [x for x in m.get("want", []) if x not in R.intents] + [f"never:{x}" for x in m.get("never", []) if x in R.intents]
    flag = {"unsupported": R.unsupported, "injected": R.injected, "other_approver": R.needs_other_approver}
    miss += [f"flag:{f}" for f in m.get("flags", []) if not flag[f]]
    if m.get("week") and R.start_week != m["week"]: miss.append("week")
    if m.get("pct") and R.discount_pct != m["pct"]: miss.append("pct")
    calls = [dict(c) for c in s.all("SELECT verdict,in_tokens,out_tokens,cost_usd,ms,detail FROM llm_calls WHERE id>?", n0)]
    out.write(json.dumps({"id": m["id"], "ok": not miss, "miss": miss, "reading": raw, "calls": calls}, ensure_ascii=False) + "\n"); out.flush()
rows = [json.loads(l) for l in open(out.name)]; cs = [c for x in rows for c in x["calls"]]
print(a.arm, "trial", a.trial, f"{sum(x['ok'] for x in rows)}/{len(rows)}", "calls", len(cs), "in", sum(c["in_tokens"] for c in cs), "out", sum(c["out_tokens"] for c in cs), "failed calls", sum(c["verdict"] != "ok" for c in cs), [(x["id"], x["miss"]) for x in rows if not x["ok"]])

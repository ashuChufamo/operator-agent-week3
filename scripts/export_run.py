"""Exports one official run from the live store to traces/sim-hours/<run>. Secrets are never in these tables; a scan still guards the output."""
import json, re, sqlite3, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
run, name = sys.argv[1], sys.argv[2]
c = sqlite3.connect(f"file:{ROOT}/var/live/operator.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
d = ROOT / "traces/sim-hours" / name; d.mkdir(parents=True, exist_ok=True)
T = {"events": "event_id,kind,virtual_now,payload,response", "jobs": "job_id,kind,lead_id,status,outcome,reason,attempts,created_v", "actions": "agent,kind,lead_id,person_id,args,tier,rule,status,code,receipt,attempts,reason,created_v",
     "llm_calls": "agent,lead_id,stage,provider,model,attempt,verdict,finish,in_tokens,out_tokens,est_context,ms,at_v,detail,cost_usd,cost_basis", "traces": "at_v,trigger,agent,step,lead_id,context,model,tier,rule,reason,outcome"}
def val(v):
    try:
        return json.loads(v) if isinstance(v, str) and v[:1] and v[0] in "{[" else v
    except ValueError:
        return v


for t, cols in T.items():
    out = []
    for r in c.execute(f"SELECT {cols} FROM {t} WHERE run_id=? ORDER BY rowid", (run,)):
        o = {k: val(v) for k, v in dict(r).items()}
        out.append(json.dumps(o, ensure_ascii=False))
    text = "\n".join(out) + "\n"
    if re.search(r"(eyJ|whsec_|sk-|AIza|swrelay\.v1|swanrun\.v1)[\w.\-]{8,}", text): raise SystemExit(f"possible secret in {t}")
    (d / f"{t}.jsonl").write_text(text)
print(name, {t: sum(1 for _ in open(d / f"{t}.jsonl")) for t in T})

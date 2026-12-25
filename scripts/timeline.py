"""One clock for a run: events, writes, jobs and model calls in real time order. Read only."""
import sqlite3, sys, time
from pathlib import Path
c = sqlite3.connect(f"file:{sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parents[1] / 'var/live/operator.db'}?mode=ro", uri=True)
c.row_factory = sqlite3.Row
run = sys.argv[2] if len(sys.argv) > 2 else c.execute("SELECT run_id FROM runs ORDER BY created DESC LIMIT 1").fetchone()[0]
rows = [(r["received"], "EVENT", r["kind"], r["payload"][:230], "->", (r["response"] or "")[-170:]) for r in c.execute("SELECT * FROM events WHERE run_id=?", (run,))]
rows += [(r["updated"], "act", r["kind"], r["person_id"] or r["lead_id"], r["status"], r["code"], r["args"][:170], "=>", (r["receipt"] or "")[:200]) for r in c.execute("SELECT * FROM actions WHERE run_id=?", (run,))]
rows += [(r["at"], "step", r["job_id"], r["step"], r["value"][:120]) for r in c.execute("SELECT * FROM checkpoints WHERE job_id IN (SELECT job_id FROM jobs WHERE run_id=?)", (run,))]
rows += [(r["at"], "llm", r["agent"], r["stage"], r["model"], r["verdict"]) for r in c.execute("SELECT * FROM llm_calls WHERE run_id=?", (run,))] if "at" in [x[1] for x in c.execute("pragma table_info(llm_calls)")] else []
for r in sorted(rows, key=lambda r: r[0] or 0):
    print(time.strftime("%T", time.localtime(r[0] or 0)), *[str(x) for x in r[1:]])
print("-- jobs")
for r in c.execute("SELECT * FROM jobs WHERE run_id=? ORDER BY job_id", (run,)):
    print(r["job_id"], r["kind"], r["lead_id"], r["status"], r["outcome"], (r["reason"] or "")[:260])

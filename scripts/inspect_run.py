"""Print the newest run's jobs, writes and model calls from the durable store. Read only."""
import json, sqlite3, sys
from pathlib import Path
c = sqlite3.connect(f"file:{sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parents[1] / 'var/live/operator.db'}?mode=ro", uri=True)
c.row_factory = sqlite3.Row
run = sys.argv[2] if len(sys.argv) > 2 else c.execute("SELECT run_id FROM runs ORDER BY created DESC LIMIT 1").fetchone()[0]
print({k: v for k, v in dict(c.execute("SELECT * FROM runs WHERE run_id=?", (run,)).fetchone()).items() if k not in ("envelope", "response")})
for t, w in (("events", 170), ("jobs", 200), ("actions", 330), ("approvals", 300), ("llm_calls", 160)):
    print("==", t)
    for r in c.execute(f"SELECT * FROM {t} WHERE run_id=?", (run,)):
        d = {k: v for k, v in dict(r).items() if v not in (None, "", run) and k not in ("payload_hash", "created", "lease_until", "biz_key", "response_hash", "token")}
        print(" ", json.dumps(d, default=str)[:w + 200])

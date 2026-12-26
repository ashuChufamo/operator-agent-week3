"""Context, memory and token use in each scored run, from its own traces: evals/results/context-by-run.json.
Block sizes are our estimate (characters / 4). Input tokens are what the provider reported."""
import json
from pathlib import Path
R = Path(__file__).resolve().parents[1]
rows = lambda p: [json.loads(x) for x in p.read_text().splitlines()]
obj = lambda v: v if isinstance(v, dict) else json.loads(v) if isinstance(v, str) and v.startswith("{") else {}
out = {}
for d in sorted((R / "traces/sim-hours").glob("scored-*")):
    if not (d / "llm_calls.jsonl").exists():
        continue
    calls = rows(d / "llm_calls.jsonl"); used = [c for c in calls if c["in_tokens"]]; est = sum(sum(obj(c["est_context"]).values()) for c in used)
    ctx = [obj(t["context"]) for t in rows(d / "traces.jsonl") if str(t["step"]).startswith("model:") and t["agent"] == "conversation"]
    ms = sorted(c["ms"] for c in calls if c["verdict"] == "ok")
    out[d.name] = {"calls": len(calls), "usable": len(ms), "input_tokens": sum(c["in_tokens"] or 0 for c in calls), "output_tokens": sum(c["out_tokens"] or 0 for c in calls), "largest_input": max(c["in_tokens"] for c in used),
                   "provider_input_over_our_estimate": round(sum(c["in_tokens"] for c in used) / est, 2), "median_ms": round(ms[len(ms) // 2]), "providers": {p: sum(c["provider"] == p for c in calls) for p in sorted({c["provider"] for c in calls})},
                   "conversation_blocks_est": {k: {"mean": round(sum(c.get(k, 0) for c in ctx) / len(ctx)), "max": max(c.get(k, 0) for c in ctx)} for k in ("memory", "commitments", "recent_messages", "claims", "product", "inbound")}}
(R / "evals/results/context-by-run.json").write_text(json.dumps(out, indent=1) + "\n")
for k, v in out.items():
    print(k, json.dumps(v))

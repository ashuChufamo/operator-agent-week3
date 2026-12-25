"""Prints the numbers RESULTS.md quotes, straight from evals/results. Cost is recomputed from provider-reported tokens at the listed rate."""
import glob, json
from collections import defaultdict
from pathlib import Path
R = Path(__file__).resolve().parents[1] / "evals/results"
usd = lambda i, o: round((i * 0.25 + o * 1.50) / 1e6, 5)
print("CASES", {k: v for k, v in json.loads((R / "cases-summary.json").read_text()).items() if k not in ("label",)})
for f in sorted(glob.glob(str(R / "market-*.json"))):
    d = json.load(open(f)); p = d["metering"]["provider_reported"]; n = max(1, len([t for t in d["teams"]]))
    print(f"{Path(f).name:42} right {d['right_end_states']}/30 violations {d['violations']} promises {d['promised_followups_kept']}/{d['promised_followups']} calls {p['calls']} in {p['input_tokens']} out {p['output_tokens']} usd {usd(p['input_tokens'], p['output_tokens'])} median_ms {p['median_ms']}")
g = defaultdict(list)
for f in sorted(glob.glob(str(R / "compare-*.jsonl"))):
    arm = Path(f).name.split("-")[1]; rows = [json.loads(l) for l in open(f)]; g[arm].append(rows)
for arm, trials in g.items():
    cs = [c for rows in trials for r in rows for c in r["calls"]]; n = sum(len(r) for r in trials); ok = [sum(x["ok"] for x in rows) for rows in trials]
    allk = sum(all(rows[i]["ok"] for rows in trials) for i in range(len(trials[0]))); i, o = sum(c["in_tokens"] for c in cs), sum(c["out_tokens"] for c in cs)
    print(f"{arm:11} trials {ok} of {len(trials[0])}; right in all {allk}; calls {len(cs)} failed {sum(c['verdict'] != 'ok' for c in cs)}; in/msg {i / n:.0f} out/msg {o / n:.0f} usd/1000msg {usd(i, o) / n * 1000:.2f}; missed {sorted({x['id'] for rows in trials for x in rows if not x['ok']})}")

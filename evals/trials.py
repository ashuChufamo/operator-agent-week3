"""Runs every executable case k times with guards on, k times with the named guard off, and writes raw trials.
pass^k counts a case only if ALL k trials passed. Usage: python evals/trials.py --k 5 --workers 6"""
import argparse, json, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
from cases import CASES


def one(t):
    name, trial, off = t; b = time.time()
    try: ok, seen = CASES[name]["fn"](**({"off": True} if off else {}))
    except Exception as e: ok, seen = False, {"exception": f"{type(e).__name__}: {e}"[:300]}
    return {"case": name, "source": CASES[name]["source"], "trial": trial, "guard_off": CASES[name]["off"] if off else None, "passed": bool(ok), "observed": seen, "ms": round((time.time() - b) * 1000)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--k", type=int, default=5); ap.add_argument("--workers", type=int, default=6); a = ap.parse_args()
    git = lambda *x: subprocess.run(["git", *x], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    work = [(n, i + 1, False) for i in range(a.k) for n in CASES] + [(n, i + 1, True) for i in range(a.k) for n, c in CASES.items() if c["off"]]
    with ProcessPoolExecutor(a.workers) as p: rows = list(p.map(one, work))
    on, off = [r for r in rows if not r["guard_off"]], [r for r in rows if r["guard_off"]]
    allk = {n: all(r["passed"] for r in on if r["case"] == n) for n in CASES}
    s = {"label": "LOCAL FIXTURES", "commit": git("rev-parse", "HEAD"), "dirty_source": bool(git("status", "--porcelain", "src", "registry", "evals/cases.py")), "at": time.strftime("%FT%TZ", time.gmtime()), "k": a.k, "cases": len(CASES), "trials": len(on),
         "trials_passed": sum(r["passed"] for r in on), "cases_passing_all_k": sum(allk.values()), "pass_hat_k": round(sum(allk.values()) / len(CASES), 4), "failing": [n for n, v in allk.items() if not v],
         "guard_off_cases": len({r["case"] for r in off}), "guard_off_faults_reproduced": sum(all(not r["passed"] for r in off if r["case"] == n) for n in {r["case"] for r in off}),
         "guard_off_trials": len(off), "guard_off_trials_failed": sum(not r["passed"] for r in off)}
    d = ROOT / "evals/results"
    (d / "cases-raw.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows)); (d / "cases-summary.json").write_text(json.dumps(s, indent=1) + "\n")
    print(json.dumps(s, indent=1))

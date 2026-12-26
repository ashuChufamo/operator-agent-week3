# Operator agent

An agent team that runs the sales side of a small business: it finds out the owner's rules, writes to prospects, answers them, books calls, takes pilot orders, and hands over what it should not decide. It speaks the Sim Hours `operator@1` contract.

The primary product it sells is the [Week 2 delivery harness](https://github.com/ashuChufamo/verified-delivery-harness). A second product runs through the same agents by configuration alone.

**Best official score: 86 of 100** (scored runs 4 and 5). This is the final submission: `main` and `final-development` both hold it. The earlier interim assignment is on `interim-submission`, and its working notes are in [docs/interim](docs/interim/README.md).

**Status and numbers:** [RESULTS.md](RESULTS.md). **What is not proven:** [CLAIMS.md](CLAIMS.md).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python -m pytest -q -n 6
```

```bash
.venv/bin/python market/run.py
```

The last command plays four weeks with 30 synthetic teams in about ten seconds, without a model or network.

| Task | Command |
|---|---|
| Repeat every eval five times | `python evals/trials.py --k 5` |
| Recalculate the sales-week totals | `python scripts/sales_week.py` |
| Unseen-wording cases (also `heldout_b.py`, `heldout_c.py`) | `python evals/heldout.py` |
| Compare agent designs (needs a Gemini key) | `python evals/compare.py specialist` |
| Run the market with a model | `EVAL_PROVIDER=gemini_k2 python market/run.py --model live` |
| Regenerate the offer and rules | `python scripts/render_docs.py` |
| Run the live service | `scripts/service.sh start`, then `status` or `stop` |
| Read a run's timeline | `python scripts/timeline.py` |

The live service reads `OPERATOR_RELAY_URL`, `OPERATOR_RELAY_KEY` and `OPERATOR_AGENT_ID` from `.env`, which is not in the repository. `OPERATOR_EXTRA_ENV` may name another file with model keys. The first model provider is OpenRouter (`OPENROUTER_API_KEY`), with a spending limit per run in `OPENROUTER_RUN_CAP_USD`; Gemini and NVIDIA are fallbacks.

## Built with

No agent framework. Python 3.12, SQLite, Pydantic, httpx and PyYAML; versions are in `requirements.txt`. Live model: Google Gemini 3.1 Flash-Lite through OpenRouter.

Reused from our own Week 2 repository, then changed: the relay client's inbox, acknowledge and reply steps (`service.py`) and the model provider pool (`gateway.py`). Everything else in `src/`, `market/` and `evals/` was written for this project, with AI coding agents directed by the author. No third-party agent code was copied.

## Where things are

| Read | For |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | How it works and why |
| [OFFER.md](OFFER.md), [RULES.md](RULES.md) | What it sells and may do, generated from `registry/` |
| [CONTEXT.md](CONTEXT.md) | What each model call sees |
| [AUTONOMY.md](AUTONOMY.md) | What it decides alone |
| [FAILURES.md](FAILURES.md) | What broke and what stops it now |
| [docs/INTERVIEW_GUIDE.md](docs/INTERVIEW_GUIDE.md) | Preparing to defend it |

`market/` holds the teams, the scripted owner and the simulator. `memory/final-cycle` holds a snapshot per simulated week. `traces/local/final-live` is the submitted sales week; `traces/sim-hours` is from official runs. `world/`, `scenarios/`, `evidence/interim/` and `docs/interim/` belong to the interim assignment, not to the agent.

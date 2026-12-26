"""Session start is answered after the owner's rules are read, or in time if they are slow."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from cases import Rig  # noqa: E402

ENV = {"run_id": "run-1", "client_name": "Verified Delivery", "brief": "b", "goal": {"text": "g", "measure": "m"}, "virtual_now": "2026-12-01T09:00:00Z",
       "world": {"mcp_url": "local://fixture", "operator_token": "CANARY-token", "expires_at": "2099-01-01T00:00:00Z"}}


def test_the_rules_are_known_before_the_answer_and_a_repeat_is_the_same():
    r = Rig()
    r.op.start_workers(1)
    a = r.op.start_session(ENV, hold_s=20)
    gates = r.op.s.all("SELECT status,key FROM jobs WHERE kind='owner_question' AND priority=3 ORDER BY job_id")
    assert a["accepted"] and len(gates) == 4 and all(g["status"] == "done" for g in gates)
    assert [g["key"].rsplit(":", 1)[1] for g in gates][:2] == ["capacity", "discounts"]
    t = time.time()
    assert r.op.start_session(ENV, hold_s=20) == a and time.time() - t < 1


def test_a_slow_owner_does_not_make_the_answer_late():
    r = Rig()                                                         # no worker: discovery never finishes
    t = time.time()
    assert r.op.start_session(ENV, hold_s=1)["accepted"] and 0.9 < time.time() - t < 2


def test_a_refused_session_is_answered_at_once():
    t = time.time()
    assert not Rig().op.start_session({**ENV, "world": {"mcp_url": "https://elsewhere.example", "operator_token": "x"}}, hold_s=20)["accepted"] and time.time() - t < 1

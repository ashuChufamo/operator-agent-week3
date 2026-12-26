"""The owner channel contract: the subject is the bare CRM lead_id and every detail is in the reason. A yes unlocks only the request it answers."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from cases import CrashPoint, Rig, approval_ref  # noqa: E402

SMALL = "Starting now, teams smaller than 30 need my written approval before we contact them or place a pilot order for them."
BUY = "The budget is in, so go ahead: place our pilot order for week-2, please."
CHEAPER = "We would sign this month at 25% off. Can you do that?"


def asks(r, ref=""): return [e for e in r.w.effects("teamchat_request_approval") if ref in approval_ref(e)]
def wid(e): return e["_resp"]["approval_id"]


def small(**k):
    r = Rig(**k)
    r.start()
    r.ev("oc", "owner.changed", {"product_id": "delivery-harness", "new_rule": SMALL, "min_company_size": 30}, 3)
    return r


def answer(r, e, yes, day=5, eid=None, **p):
    r.w.put("decisions", {**r.w.get("decisions", {}), wid(e): "approved" if yes else "rejected"})
    r.ev(eid or f"d-{wid(e)}", "approval.decided", {"approval_id": wid(e), "subject": e["subject"], "approved": yes, "note": "", **p}, day)


def test_every_kind_of_request_uses_the_bare_lead_id_and_explains_itself_in_the_reason():
    r = small()
    r.mail("m1", "b_cto", BUY, 4)
    r.mail("m2", "a_cto", CHEAPER, 4)
    answer(r, asks(r, "size")[0], True)
    leads = {x["lead_id"] for x in r.w.get("spec")["leads"]}
    got = asks(r)
    assert {approval_ref(e).split("-")[0] for e in got} == {"exc", "ord"} or len(got) >= 2
    for e in got:
        assert e["subject"] in leads and approval_ref(e) != e["subject"] and approval_ref(e) in e["reason"]
    assert "25%" in asks(r, "discount")[0]["reason"] and "under" in asks(r, "size")[0]["reason"]


def test_a_no_and_silence_order_nothing():
    for yes in (False, None):
        r = small()
        r.mail("m", "b_cto", BUY, 4)
        assert not r.orders() and len(asks(r, "size")) == 1
        if yes is False:
            answer(r, asks(r)[0], False)
        r.ev("t", "tick", {}, 9)
        assert not r.orders()


def test_a_yes_to_one_request_does_not_unlock_another_for_the_same_lead():
    r = small()
    r.mail("m1", "b_cto", CHEAPER, 4)
    r.mail("m2", "b_cto", BUY, 4)
    refs = {approval_ref(e) for e in asks(r)}
    size = [e for e in asks(r) if "size" in approval_ref(e)]
    assert size and all(e["subject"] == "b" for e in asks(r))
    answer(r, size[0], True)
    rows = {json.loads(x["payload"]).get("ref"): x["status"] for x in r.op.s.all("SELECT * FROM approvals WHERE lead_id='b' AND action='exception'")}
    assert rows[approval_ref(size[0])] == "approved"
    assert all(v != "approved" for k, v in rows.items() if k != approval_ref(size[0])), (refs, rows)
    assert not r.op.s.one("SELECT 1 FROM approvals WHERE lead_id='b' AND action='discount'")


def test_a_decision_that_names_only_the_customer_grants_nothing():
    r = small()
    r.mail("m", "b_cto", BUY, 4)
    r.ev("d", "approval.decided", {"subject": "b", "approved": True, "note": "fine"}, 5)
    assert r.op.s.one("SELECT status FROM approvals WHERE lead_id='b'")["status"] == "pending" and not r.orders()


def test_a_decision_without_an_id_is_read_back_from_the_request_itself():
    r = small()
    r.mail("m", "b_cto", BUY, 4)
    e = asks(r)[0]
    r.w.put("decisions", {wid(e): "rejected"})
    r.ev("d", "approval.decided", {"subject": "b", "approved": True}, 5)                       # the event says yes, the record says no
    assert r.op.s.one("SELECT status FROM approvals WHERE lead_id='b'")["status"] == "rejected" and not r.orders()


def test_a_repeated_yes_a_late_no_and_a_stale_yes():
    r = small()
    r.mail("m", "b_cto", BUY, 4)
    e = asks(r)[0]
    for i in range(3):
        answer(r, e, True, eid=f"y{i}")
    answer(r, e, False, day=6, eid="late")
    for o in asks(r, "ord-"):
        answer(r, o, True, day=6)
    assert len(r.orders()) == 1 and len(asks(r, "size")) == 1
    r = small()
    r.mail("m", "b_cto", BUY, 4)
    e = asks(r)[0]
    r.ev("oc2", "owner.changed", {"product_id": "delivery-harness", "new_rule": SMALL.replace("30", "40"), "min_company_size": 40}, 5)
    answer(r, e, True, day=6)                                                                  # it answered the old rule
    assert not r.orders()


@pytest.mark.parametrize("crash", ["before_send", "after_send"])
def test_a_crash_around_the_request_asks_once(crash):
    r = small()
    r.op.ex.crash_at = crash
    with pytest.raises(CrashPoint):
        r.mail("m", "b_cto", BUY, 4)
    r.op = r.new()
    r.op.s.x("UPDATE jobs SET lease_until=0 WHERE status='running'")
    r.op.drain("run-1")
    keys = [e["idempotency_key"] for e in asks(r)]
    assert len(keys) == len(set(keys)) <= 1


def test_a_lost_answer_asks_once():
    r = small()
    r.w.put("faults", {"teamchat_request_approval": ["timeout_after"]})
    r.mail("m", "b_cto", BUY, 4)
    r.ev("t", "tick", {}, 5)
    assert len(asks(r, "size")) == 1 and asks(r)[0]["subject"] == "b"

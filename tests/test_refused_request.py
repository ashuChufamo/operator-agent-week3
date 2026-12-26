"""A written refusal under the owner's size rule ends the request: the lead is declined, once, and nobody is ordered for, booked or written to. Generic companies and wordings."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cases import approval_ref  # noqa: E402
from test_contact_rule import ORDER, asks, contacts, decide, rig, rule, who  # noqa: E402

CALL = "Please book a call with the owner."
ORDERS_ONLY = "No pilot order may proceed for companies under {n} people without explicit written approval from the owner."


def stages(r, lead="b"): return [x["stage"] for x in r.w.effects("crm_upsert_lead") if x["lead_id"] == lead]


@pytest.mark.parametrize("body,what", [(ORDER, "pilot"), (CALL, "call")])
def test_a_refusal_declines_the_lead_once_with_the_reason(body, what):
    r = rig()
    rule(r)
    n = contacts(r)
    r.mail("m1", who(r, "b"), body, 4)
    assert r.stage("b") == "handed_to_owner"                          # while the owner decides
    decide(r, False, "Not approved.")
    decide(r, False, "Not approved.", day=6)                          # the same decision again
    r.ev("t", "tick", {}, 9)
    assert r.stage("b") == "declined" and stages(r).count("declined") == 1
    last = [x for x in r.w.effects("crm_upsert_lead") if x["lead_id"] == "b"][-1]["reason"]
    assert all(x in last for x in (what, "minimum of 30", "refused", asks(r)[0]["_resp"]["approval_id"]))
    assert contacts(r) == n and not r.orders() and not r.w.effects("crm_create_quote") and not r.w.effects("calendar_book_call")


def test_writing_again_does_not_reopen_it_or_ask_the_owner_twice():
    r = rig()
    rule(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    decide(r, False)
    n, k = contacts(r), len(stages(r))
    r.mail("m2", who(r, "b"), "Any news?", 7)
    r.mail("m3", who(r, "b"), "We still want to order the pilot for week-3, please go ahead.", 8)
    assert (r.stage("b"), contacts(r), len(asks(r)), len(stages(r))) == ("declined", n, 1, k) and not r.orders()


def test_no_decision_is_not_a_refusal():
    r = rig()
    rule(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    r.ev("t", "tick", {}, 25)
    assert r.stage("b") == "handed_to_owner" and "declined" not in stages(r)


def test_an_approval_still_ends_in_one_order():
    r = rig()
    rule(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    decide(r, True)
    for a in r.w.effects("teamchat_request_approval"):
        if approval_ref(a).startswith("ord-"):
            r.ev("o" + approval_ref(a), "approval.decided", {"approval_id": a["_resp"]["approval_id"], "approved": True}, 7)
    assert len(r.orders()) == 1 and r.stage("b") == "pilot_ordered" and "declined" not in stages(r)


def test_a_later_softer_rule_lets_them_back_in():
    r = rig()
    rule(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    decide(r, False)
    rule(r, n=5, day=8, eid="oc2")
    n = len(r.sent(who(r, "b")))
    r.mail("m2", who(r, "b"), "Hello again, please place the pilot order for week-3.", 9)
    assert len(r.sent(who(r, "b"))) > n and r.stage("b") != "declined"


def test_a_booked_call_is_not_undone_by_a_refused_pilot():
    r = rig()
    r.mail("m0", who(r, "b"), CALL, 2)
    rule(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    decide(r, False)
    assert r.stage("b") == "call_booked" and "declined" not in stages(r) and not r.orders()


def test_a_refused_discount_is_not_a_decline():
    r = rig()
    r.mail("m1", who(r, "a"), "We want the pilot with a 20% discount.", 2)
    decide(r, False, day=4)
    assert r.stage("a") != "declined"


def test_a_rule_about_orders_alone_still_tells_the_customer():
    r = rig()
    rule(r, text=ORDERS_ONLY)
    r.mail("m1", who(r, "b"), ORDER, 4)
    n = len(r.sent(who(r, "b")))
    decide(r, False)
    assert len(r.sent(who(r, "b"))) == n + 1 and r.stage("b") == "declined" and not r.orders()


def test_the_crm_being_down_delays_the_decline_and_does_not_repeat_it():
    r = rig()
    rule(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    r.w.put("faults", {"crm_upsert_lead": ["outage"] * 2})
    decide(r, False)
    r.op.drain("run-1")
    assert r.stage("b") == "declined" and stages(r).count("declined") == 1


def test_without_the_step_the_lead_waits_for_a_decision_already_made():
    r = rig(off=["refusal_closes"])
    rule(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    decide(r, False)
    assert r.stage("b") == "handed_to_owner"

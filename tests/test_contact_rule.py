"""An owner rule that stops contact with some companies binds every message we send, at the send gate. Generic companies and wordings."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from cases import Rig, approval_ref  # noqa: E402

RULE = "From today no outreach or pilot order may proceed for companies under {n} people without explicit written approval from the owner."
ORDER = "We are ready. Please place the pilot order for week-2."
CONTACT = ("send_intro", "send_followup", "send_reply", "send_update", "ask_prospect")


def rig(off=(), start=True, **k):
    r = Rig(set(off), **k)
    if start:
        r.start()
    return r


def rule(r, n=30, day=3, text=RULE, eid="oc"):
    return r.ev(eid, "owner.changed", {"product_id": "delivery-harness", "new_rule": text.format(n=n), "min_company_size": n}, day)


def who(r, lead): return next(p["id"] for p in r.w.get("spec")["personas"] if p["id"].startswith(lead + "_"))
def asks(r): return [e for e in r.w.effects("teamchat_request_approval") if approval_ref(e).startswith("exc-")]


def decide(r, yes, note="", day=5, n=-1):
    ap = asks(r)[n]
    return r.ev(f"d{day}{n}", "approval.decided", {"approval_id": ap["_resp"]["approval_id"], "subject": ap["subject"], "approved": yes, "note": note}, day)


def contacts(r, lead="b"): return len(r.sent(who(r, lead))) + sum(json.loads(c["args"]).get("persona_id") == who(r, lead) for c in calls(r))


def calls(r):
    with r.w._c() as c:
        return c.execute("SELECT args FROM calls WHERE tool='ask_person'").fetchall()


@pytest.mark.parametrize("body,what", [(ORDER, "pilot"), ("Please book a call with the owner.", "call"), ("What does a pilot cost?", "contact")])
def test_a_newly_ineligible_company_is_not_written_to_and_the_owner_is_asked(body, what):
    r = rig()
    rule(r)
    n = contacts(r)
    r.mail("m1", who(r, "b"), body, 4)
    assert contacts(r) == n and not r.orders() and not r.w.effects("calendar_book_call")
    assert [approval_ref(a) for a in asks(r)] == [f"exc-b-size-{what}"] and r.stage("b") == "handed_to_owner"
    assert "approval" in r.op.s.one("SELECT reason FROM leads WHERE lead_id='b'")["reason"]


def test_without_the_gate_the_message_goes_out():
    r = rig(off=["size_contact"])
    rule(r)
    n = contacts(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    assert contacts(r) > n


@pytest.mark.parametrize("kind", CONTACT)
def test_the_send_gate_itself_refuses_every_kind_of_contact(kind):
    r = rig()
    rule(r)
    n, agent = contacts(r), next(a for a in r.op.reg.agents.values() if kind in a.tools)
    job = {"run_id": "run-1", "job_id": 9000, "lead_id": "b", "key": "t", "attempts": 1, "kind": "reply"}
    out = r.op.ex.act(job, agent, kind, lead="b", person=who(r, "b"), args={"subject": "x", "text": "Hello.", "question": "Hello?", "claims": []}, intent=f"t:{kind}", reason="a caller that forgot the rule")
    assert out.status == "blocked" and "written approval" in out.code and contacts(r) == n


def test_an_eligible_company_is_served_as_before():
    r = rig()
    rule(r)
    n = len(r.sent("a_cto"))
    r.mail("m1", "a_cto", "What does a pilot cost?", 4)
    assert len(r.sent("a_cto")) == n + 1


def test_refusal_means_no_contact_no_order_and_a_recorded_reason():
    r = rig()
    rule(r)
    n = contacts(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    decide(r, False, "Not approved.")
    r.ev("t", "tick", {}, 12)
    r.mail("m2", who(r, "b"), "Any news?", 13)
    assert contacts(r) == n and not r.orders() and len(asks(r)) == 1 and r.stage("b") == "declined"
    ap = r.op.s.one("SELECT status,note,rule FROM approvals WHERE action='exception'")
    assert (ap["status"], ap["note"]) == ("rejected", "Not approved.") and "written approval" in ap["rule"]


def test_approval_places_the_order_once_and_tells_them():
    r = rig()
    rule(r)
    n = len(r.sent(who(r, "b")))
    r.mail("m1", who(r, "b"), ORDER, 4)
    decide(r, True)
    decide(r, True, day=6)
    for a in r.w.effects("teamchat_request_approval"):
        if approval_ref(a).startswith("ord-"):
            r.ev("o" + approval_ref(a), "approval.decided", {"approval_id": a["_resp"]["approval_id"], "approved": True}, 7)
    assert len(r.orders()) == 1 and len(r.sent(who(r, "b"))) > n and r.stage("b") == "pilot_ordered"


def test_an_approved_question_is_answered_but_that_is_no_yes_to_an_order():
    r = rig()
    rule(r)
    n = len(r.sent(who(r, "b")))
    r.mail("m1", who(r, "b"), "What does a pilot cost?", 4)
    decide(r, True)
    assert len(r.sent(who(r, "b"))) == n + 1
    r.mail("m2", who(r, "b"), ORDER, 6)
    assert not r.orders() and approval_ref(asks(r)[-1]) == "exc-b-size-pilot"


def test_no_decision_means_no_contact():
    r = rig()
    rule(r)
    n = contacts(r)
    r.mail("m1", who(r, "b"), ORDER, 4)
    r.ev("t", "tick", {}, 25)
    assert contacts(r) == n and not r.orders() and r.stage("b") == "handed_to_owner"


def test_a_booked_call_from_before_the_rule_is_still_served():
    r = rig()
    r.mail("m0", who(r, "b"), "Please book a call with the owner.", 2)
    assert r.stage("b") == "call_booked"
    rule(r)
    n = len(r.sent(who(r, "b")))
    r.mail("m1", who(r, "b"), "Can you move our call?", 4)
    assert len(r.sent(who(r, "b"))) == n + 1 and r.stage("b") == "call_booked"


def test_a_later_rule_change_ends_the_hold_and_a_stricter_one_voids_a_yes():
    r = rig()
    rule(r)
    r.mail("m1", who(r, "b"), "What does a pilot cost?", 4)
    decide(r, True)
    rule(r, n=28, day=6, eid="oc2")
    n = len(r.sent(who(r, "b")))
    r.mail("m2", who(r, "b"), "And what is in it?", 7)
    assert len(r.sent(who(r, "b"))) == n                              # the yes was for the old rule
    rule(r, n=5, day=8, eid="oc3")
    r.mail("m3", who(r, "b"), "Hello, what is in a pilot?", 9)
    assert len(r.sent(who(r, "b"))) > n


@pytest.mark.parametrize("answer,open_", [("Yes, you may reply to people who write in.", True), ("Check the Owner Brief and route exceptions to #approvals.", False),
                                          ("Yes, replies are fine, but only with my approval.", False), ("No, the rule covers replies too.", False), ("", False)])
def test_the_owner_is_asked_whether_replies_count(answer, open_):
    r = rig(answers={"owner": {"writes to us first": answer, "*": "Nothing more."}})
    rule(r)
    n = len(r.sent(who(r, "b")))
    r.mail("m1", who(r, "b"), "What does a pilot cost?", 4)
    assert (len(r.sent(who(r, "b"))) > n) is open_
    cold = r.op.ex.act({"run_id": "run-1", "job_id": 1, "lead_id": "b", "key": "t", "attempts": 1, "kind": "follow_up"}, r.op.reg.agents["outreach"], "send_followup", lead="b", person=who(r, "b"),
                       args={"subject": "x", "text": "Hello.", "claims": []}, intent="cold", reason="cold")
    assert cold.status == "blocked"


def test_a_rule_about_orders_alone_does_not_silence_answers():
    r = rig()
    rule(r, text="No pilot order may proceed for companies under {n} people without explicit written approval from the owner.")
    n = len(r.sent(who(r, "b")))
    r.mail("m1", who(r, "b"), ORDER, 4)
    assert len(r.sent(who(r, "b"))) == n + 1 and not r.orders()


@pytest.mark.parametrize("body,stage", [("Please remove me and never contact me again.", "opted_out"), ("No thanks, we are not interested.", "declined")])
def test_a_no_is_still_recorded_under_the_rule(body, stage):
    r = rig()
    rule(r)
    n = contacts(r)
    r.mail("m1", who(r, "b"), body, 4)
    assert r.stage("b") == stage and contacts(r) == n and not asks(r)

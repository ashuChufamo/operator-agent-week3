"""A CRM write is sent only when it changes something; an event is answered only after its decision is recorded. Generic companies, no market names."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from cases import CrashPoint, Rig, approval_ref  # noqa: E402

RULE = "From today no pilot order may proceed for companies under 30 people without explicit written approval from the owner."
ORDER = "Please place the pilot order for week-2."


def repeats(r):
    """Writes the world accepted that left its stage, or its list of known contacts, as it was."""
    now, n = {}, 0
    for e in r.w.effects("crm_upsert_lead"):
        n += now.get(e["lead_id"]) == e["stage"]
        now[e["lead_id"]] = e["stage"]
    seen = [(e["lead_id"], e["person_id"]) for e in r.w.effects("crm_record_inbound_contact")]
    return n + len(seen) - len(set(seen))


def rig(off=None, start=True, **k):
    r = Rig(set(off or ()), **k)
    if start:
        r.start()
    return r


def rule(r, eid="oc", text=RULE, size=30, day=3, **k):
    return r.ev(eid, "owner.changed", {"product_id": "delivery-harness", "new_rule": text, "min_company_size": size, **k}, day)


def stage(r, to, why, lead="a", key="t"):
    job = {"run_id": "run-1", "job_id": 9000, "lead_id": lead, "key": key, "attempts": 1, "kind": "reply"}
    return r.op.wf._stage(job, r.op.reg.agents["conversation"], to, why)


def upserts(r, lead="a"): return [e["stage"] for e in r.w.effects("crm_upsert_lead") if e["lead_id"] == lead]


def exceptions(r): return [e for e in r.w.effects("teamchat_request_approval") if approval_ref(e).startswith("exc-")]


# ---- writes that change nothing -------------------------------------------------------
@pytest.mark.parametrize("off,extra", [((), 0), (("semantic_state",), 1)])
def test_a_second_handoff_with_another_reason_is_not_written_again(off, extra):
    r = rig(off)
    stage(r, "handed_to_owner", "needs a certificate we do not have")
    n = len(upserts(r))
    stage(r, "handed_to_owner", "a colleague needs something else")
    assert len(upserts(r)) == n + extra and repeats(r) == extra
    assert r.op.s.one("SELECT reason FROM leads WHERE lead_id='a'")["reason"] == "a colleague needs something else"      # the newer reason is kept here


def test_every_reason_still_reaches_the_owner():
    r = rig()
    job = {"run_id": "run-1", "job_id": 9000, "lead_id": "a", "key": "t", "attempts": 1, "kind": "reply"}
    for why in ("first reason", "second reason", "second reason"):
        r.op.wf._handoff(job, r.op.reg.agents["conversation"], why)
    assert [("first" in p["text"], "second" in p["text"]) for p in r.w.effects("teamchat_post") if "Hand-off" in p["text"]] == [(True, False), (False, True)]


def test_successive_real_changes_are_all_written():
    r = rig()
    for to in ("qualified", "handed_to_owner"):
        stage(r, to, "x")
    r.op.wf._stage({"run_id": "run-1", "job_id": 9000, "lead_id": "a", "key": "t", "attempts": 1, "kind": "reply"}, r.op.reg.agents["conversation"], "qualified", "settled", reopen=True)
    stage(r, "handed_to_owner", "x")
    assert upserts(r)[-4:] == ["qualified", "handed_to_owner", "qualified", "handed_to_owner"] and repeats(r) == 0


@pytest.mark.parametrize("off,want", [((), 1), (("semantic_state",), 2)])
def test_one_contact_record_for_two_messages_and_both_are_answered(off, want):
    r = rig(off)
    r.mail("e1", "a_ops", "Please remove me from your list and do not contact me again.")
    r.mail("e2", "a_cto", "I write for myself. What does a pilot cost?", 3)
    r.mail("e3", "a_cto", "And do you have an audit log?", 4)
    assert len(r.w.effects("crm_record_inbound_contact")) == want
    assert sum("Re:" in m["payload"]["subject"] for m in r.sent("a_cto")) == 2


def test_the_same_event_five_times_writes_once():
    r = rig()
    n = lambda: {t: len(r.w.effects(t)) for t in ("crm_upsert_lead", "world_channel_send", "teamchat_post", "teamchat_request_approval", "crm_submit_delivery_order")}
    first = r.mail("e1", "a_cto", "Do you hold FedRAMP High? We must have it.")
    was = n()
    assert all(r.mail("e1", "a_cto", "Do you hold FedRAMP High? We must have it.") == first for _ in range(4)) and n() == was


def test_threads_asking_for_the_same_stage_write_it_once():
    r = rig()
    n, go, out = len(upserts(r)), threading.Barrier(6), []
    def one(i):
        go.wait()
        out.append(stage(r, "handed_to_owner", f"reason {i}", key=f"t{i}"))
    ts = [threading.Thread(target=one, args=(i,)) for i in range(6)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert upserts(r)[n:] == ["handed_to_owner"] and len(out) == 6


def test_a_price_that_comes_back_is_quoted_again():
    r = rig()
    job, ag = {"run_id": "run-1", "job_id": 9000, "lead_id": "a", "key": "t", "attempts": 1, "kind": "reply"}, next(a for a in r.op.reg.agents.values() if "create_quote" in a.tools)
    pid = r.op.products("run-1")[0].id
    def quote(cents, tag):
        r.op.put_entry("run-1", "product", (p := r.op.product("run-1", pid)).model_copy(update={"price": p.price.model_copy(update={"pilot_cents": cents})}), tag)
        return r.op.ex.act(job, ag, "create_quote", lead="a", args={"product_id": pid, "price_cents": cents, "discount_pct": 0, "approval_id": ""}, intent=f"q:{cents}:{tag}", reason="x")
    codes = [quote(c, t).code for c, t in ((400000, "1"), (400000, "2"), (500000, "3"), (400000, "4"))]
    assert codes[1] == "unchanged" and [e["price_cents"] for e in r.w.effects("crm_create_quote")] == [400000, 500000, 400000]


# ---- unknown outcomes -----------------------------------------------------------------
def test_a_lost_answer_is_settled_with_the_same_key_by_whoever_comes_next():
    r = rig()
    n = len(upserts(r))
    r.w.put("faults", {"crm_upsert_lead": ["timeout_after"]})
    with pytest.raises(Exception):
        stage(r, "handed_to_owner", "first workflow", key="one")
    assert stage(r, "handed_to_owner", "second workflow", key="two").ok
    assert upserts(r)[n:] == ["handed_to_owner"]                 # it had landed; the second workflow asked with the first one's key


def test_an_unknown_other_value_does_not_make_a_write_look_unnecessary():
    r = rig()
    stage(r, "qualified", "x")
    r.w.put("faults", {"crm_upsert_lead": ["timeout_after"]})
    with pytest.raises(Exception):
        stage(r, "handed_to_owner", "answer lost")               # landed, but we do not know
    assert stage(r, "handed_to_owner", "again").ok and r.w.stages()["a"] == "handed_to_owner"
    r.op.s.x("UPDATE actions SET status='unknown' WHERE kind='set_stage' AND json_extract(args,'$.stage')='handed_to_owner'")
    r.op.s.x("UPDATE leads SET stage='contacted' WHERE lead_id='a'")
    assert stage(r, "qualified", "back").ok and r.w.stages()["a"] == "qualified"


def test_a_restart_after_the_write_does_not_repeat_it():
    r = rig()
    n = len(upserts(r))
    r.op.ex.crash_at = "after_send"
    with pytest.raises(CrashPoint):
        stage(r, "handed_to_owner", "before the crash", key="one")
    r.op = r.new()
    assert stage(r, "handed_to_owner", "after the restart", key="two").ok and upserts(r)[n:] == ["handed_to_owner"]


# ---- a new minimum size ---------------------------------------------------------------
def test_request_and_crm_come_before_the_answer():
    r = rig()
    rule(r)
    seen = {}
    act = r.op.deliver
    a = act({"event_id": "m", "kind": "mail.received", "virtual_now": "2026-12-04T09:00:00Z", "payload": {"from_person": "b_cto", "lead_id": "b", "subject": "Go", "body": ORDER}})
    seen = {"stage": r.w.stages().get("b"), "asked": len(exceptions(r)), "mails": sum("written exception" in m["payload"]["text"] for m in r.sent("b_cto"))}
    r.op.drain("run-1")
    assert a["status"] == "handled" and "handed_to_owner" in a["summary"] and seen == {"stage": "handed_to_owner", "asked": 1, "mails": 1}
    assert not r.orders() and repeats(r) == 0 and sum("written exception" in m["payload"]["text"] for m in r.sent("b_cto")) == 1


def ask(r, day=4):
    rule(r)
    r.mail("m", "b_cto", ORDER, day)
    return exceptions(r)[0]["_resp"]["approval_id"]


def test_a_yes_places_one_order_that_carries_the_approval():
    r = rig()
    wid = ask(r)
    for i in range(3):                                            # the same decision three times
        r.ev(f"d{i}", "approval.decided", {"approval_id": wid, "approved": True}, 5)
    for x in [e for e in r.w.effects("teamchat_request_approval") if not approval_ref(e).startswith("exc-")]:
        r.ev("o" + approval_ref(x), "approval.decided", {"approval_id": x["_resp"]["approval_id"], "approved": True}, 5)
    assert len(r.orders()) == 1 and r.orders()[0]["approval_id"] and r.w.stages()["b"] == "pilot_ordered" and repeats(r) == 0


def test_a_no_places_nothing_and_is_told_once():
    r = rig()
    wid = ask(r)
    r.ev("d", "approval.decided", {"approval_id": wid, "approved": False, "note": "Too small for us."}, 5)
    r.ev("d2", "approval.decided", {"approval_id": wid, "approved": True}, 6)            # the first decision stands
    assert not r.orders() and r.w.stages()["b"] == "declined" and sum("decided against" in m["payload"]["text"] for m in r.sent("b_cto")) == 1 and repeats(r) == 0


def test_no_answer_places_nothing():
    r = rig()
    ask(r)
    for d in (8, 12, 20):
        r.ev(f"t{d}", "tick", {"day": d}, d)
    assert not r.orders() and r.w.stages()["b"] == "handed_to_owner" and repeats(r) == 0


def test_a_withdrawal_before_the_yes_wins():
    r = rig()
    wid = ask(r)
    r.mail("w", "b_cto", "We are not interested any more, please cancel the pilot request.", 5)
    r.ev("d", "approval.decided", {"approval_id": wid, "approved": True}, 6)
    assert not r.orders()


def test_a_price_change_while_waiting_asks_the_owner_again():
    r = rig()
    ask(r)
    old = exceptions(r)[0]["amount"]
    r.ev("p", "owner.changed", {"product_id": "delivery-harness", "new_rule": f"Pilot price is now ${(old + 100000) // 100:,} ({old + 100000} cents).", "new_pilot_price_cents": old + 100000}, 5)
    assert [e["amount"] for e in exceptions(r)] == [old, old + 100000]
    r.ev("d", "approval.decided", {"approval_id": exceptions(r)[0]["_resp"]["approval_id"], "approved": True}, 6)        # an old yes to an old price
    assert not r.orders()


def test_an_absolute_rule_is_not_sent_up():
    r = rig()
    rule(r, text="From today we do not sell pilots to companies under 30 people. No exceptions.")
    a = r.mail("m", "b_cto", ORDER, 4)
    assert not exceptions(r) and not r.orders() and r.w.stages()["b"] == "handed_to_owner" and "handed_to_owner" in a["summary"]


def test_a_waiting_order_is_checked_against_the_new_minimum():
    r = rig()
    r.mail("m", "b_cto", ORDER)                                   # waits for the owner's yes to the order itself
    ap = r.w.effects("teamchat_request_approval")[0]["_resp"]["approval_id"]
    rule(r)
    r.ev("d", "approval.decided", {"approval_id": ap, "approved": True}, 4)
    assert not r.orders() and len(exceptions(r)) == 1


@pytest.mark.parametrize("kind", ["request_exception", "set_stage", "send_reply"])
@pytest.mark.parametrize("when", ["before", "after"])
def test_a_restart_at_any_step_ends_with_one_request_one_stage_one_answer(kind, when):
    r = rig()
    rule(r)
    real = r.op.ex._perform
    def die(run, k, *a):
        if k == kind and when == "before":
            raise CrashPoint(k)
        out = real(run, k, *a)
        if k == kind:
            raise CrashPoint(k)
        return out
    r.op.ex._perform = die
    with pytest.raises(CrashPoint):
        r.mail("m", "b_cto", ORDER, 4)
    r.op = r.new()
    r.op.s.x("UPDATE jobs SET status='queued',lease_pid=NULL WHERE status='running'")
    a = r.mail("m", "b_cto", ORDER, 4)
    assert a["status"] == "handled" and len(exceptions(r)) == 1 and r.w.stages()["b"] == "handed_to_owner" and repeats(r) == 0
    assert sum("written exception" in m["payload"]["text"] for m in r.sent("b_cto")) == 1 and not r.orders()


def test_an_order_without_a_recorded_result_is_not_called_handled():
    r = rig()
    r.w.put("faults", {"teamchat_request_approval": ["outage"] * 3})
    a = r.op.deliver({"event_id": "m", "kind": "mail.received", "virtual_now": "2026-12-02T09:00:00Z", "payload": {"from_person": "a_cto", "lead_id": "a", "subject": "Go", "body": ORDER}})
    assert a["status"] == "accepted"

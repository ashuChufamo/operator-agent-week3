"""A service that is down is waited for by time, not by a number of tries. The clock is simulated; every pause and retry is the real code."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from cases import CrashPoint, Rig  # noqa: E402

from operator_agent.operator import RECOVERY_S, RETRY_CAP_S, Operator  # noqa: E402
from operator_agent.localworld import LocalWorld  # noqa: E402
from operator_agent.world import WorldAmbiguous, unwrap  # noqa: E402

CALL = "Yes, please book a call with the owner."
DOWN = {"ok": True, "data": {"status": "error", "replayed": False, "response": {"error": "service_unavailable"}}}


class Clock:
    t = 1000.0

    def __call__(self): return self.t


class Outage(LocalWorld):
    """`until`: tool -> time it comes back. `lose`: tool -> its next answer is lost after the effect."""
    clock, until, lose = Clock(), {}, set()

    def call(self, tool, args, timeout=None):
        if self.clock() < self.until.get(tool, 0):
            return unwrap(DOWN)
        r = super().call(tool, args, timeout)
        if tool in self.lose:
            self.lose.discard(tool)
            raise WorldAmbiguous("ReadTimeout")
        return r


class Timed(Rig):
    def new(self):
        Outage.clock = self.clock = getattr(self, "clock", None) or Clock()
        return Operator(self.d / "var", self.routes, world_factory=lambda s: Outage(self.d / "world.db", repeat_safe=self.repeat_safe), disabled=self.off, clock=self.clock)

    def pass_time(self, s, step=1.0):
        end = self.clock.t + s
        while self.clock.t < end:
            self.clock.t += step
            self.op.drain("run-1")


@pytest.fixture
def rig():
    Outage.until, Outage.lose = {}, set()
    def make(off=(), **k):
        r = Timed(set(off), **k)
        r.start()
        r.pass_time(5)
        return r
    return make


def booked(r): return r.w.effects("calendar_book_call")
def says_booked(r): return [m for m in r.sent("a_cto") if "is booked" in m["payload"]["text"]]


@pytest.mark.parametrize("secs", [30, 180, 300])
def test_a_call_is_booked_once_soon_after_the_calendar_returns(rig, secs):
    r = rig()
    Outage.until = {"calendar_list_slots": r.clock.t + secs}
    r.mail("e1", "a_cto", CALL)
    r.pass_time(secs - 1)
    assert not booked(r) and not says_booked(r) and r.stage("a") != "handed_to_owner"
    assert r.job("reply", "a")["status"] == "queued"                      # pending, and nobody was told otherwise
    r.pass_time(RETRY_CAP_S + 2)
    assert len(booked(r)) == 1 and len(says_booked(r)) == 1 and r.stage("a") == "call_booked"


def test_six_tries_alone_lose_the_booking(rig):
    """The behaviour of the version that ran scored run 3."""
    r = rig(off=["outage_budget"])
    Outage.until = {"calendar_list_slots": r.clock.t + 180}
    r.mail("e1", "a_cto", CALL)
    r.pass_time(260)
    r.ev("t", "tick", {}, 2)
    assert not booked(r) and r.stage("a") == "handed_to_owner"


def test_other_prospects_are_served_during_the_outage(rig):
    r = rig()
    Outage.until = {"calendar_list_slots": r.clock.t + 180}
    r.mail("e1", "a_cto", CALL)
    r.mail("e2", [p["id"] for p in r.w.get("spec")["personas"] if p["id"].startswith("b_")][0], "What does a pilot cost?")
    assert r.job("reply", "b")["outcome"] == "replied" and r.job("reply", "a")["status"] == "queued"


def test_a_restart_keeps_the_work_and_the_start_of_the_outage(rig):
    r = rig()
    Outage.until = {"calendar_list_slots": r.clock.t + 300}
    r.mail("e1", "a_cto", CALL)
    r.pass_time(100)
    since = r.op.s.step_get(r.job("reply", "a")["job_id"], "failing_since")
    r.op = r.new()
    r.op.recover_leases()
    r.pass_time(100)
    assert r.op.s.step_get(r.job("reply", "a")["job_id"], "failing_since") == since
    r.op = r.new()
    r.pass_time(125)
    assert len(booked(r)) == 1 and len(says_booked(r)) == 1
    assert r.op.s.step_get(r.job("reply", "a")["job_id"], "failing_since") is None


@pytest.mark.parametrize("repeat_safe", [True, False])
def test_a_booking_whose_answer_was_lost_is_found_and_not_repeated(rig, repeat_safe):
    r = rig(repeat_safe=repeat_safe)
    Outage.lose = {"calendar_book_call"}
    r.mail("e1", "a_cto", CALL)
    assert len(booked(r)) == 1 and not says_booked(r)                    # it exists, but we do not know that yet, so we do not say it
    r.pass_time(30)
    assert len(booked(r)) == 1 and len(says_booked(r)) == 1 and r.stage("a") == "call_booked"
    act = r.op.s.one("SELECT code,attempts FROM actions WHERE kind='book_call' AND status='done'")
    assert act["code"] == "reconciled"


def test_a_lost_answer_followed_by_a_restart_and_an_outage(rig):
    r = rig()
    Outage.lose = {"calendar_book_call"}
    r.mail("e1", "a_cto", CALL)
    Outage.until = {"calendar_list_slots": r.clock.t + 60, "calendar_list_bookings": r.clock.t + 60, "calendar_book_call": r.clock.t + 60}
    r.op = r.new()
    r.pass_time(90)
    assert len(booked(r)) == 1 and len(says_booked(r)) == 1


def test_a_crash_after_the_booking_does_not_book_twice(rig):
    r = rig()
    r.op.ex.crash_at = "after_send"
    try:
        r.mail("e1", "a_cto", CALL)
    except CrashPoint:
        pass
    r.op = r.new()
    r.op.recover_leases()
    r.pass_time(120)
    assert len(booked(r)) <= 1 and len(says_booked(r)) == len(booked(r))


def test_the_requested_day_passes_during_the_outage(rig):
    r = rig()
    Outage.until = {"calendar_list_slots": r.clock.t + 600}
    r.mail("e1", "a_cto", "Please book a call with the owner on day 3.", day=2)
    assert r.job("reply", "a")["status"] == "queued"
    r.ev("t", "tick", {}, 9)
    r.pass_time(30)
    assert not booked(r) and not says_booked(r) and r.stage("a") == "handed_to_owner"
    assert "asked the owner" in r.text("a_cto")


def test_an_endless_outage_ends_with_the_owner_and_no_false_booking(rig):
    r = rig()
    Outage.until = {"calendar_list_slots": 1e12}
    r.mail("e1", "a_cto", CALL)
    r.pass_time(RECOVERY_S - 60, step=5)
    assert r.job("reply", "a")["status"] == "queued"
    r.pass_time(120, step=5)
    r.ev("t", "tick", {}, 3)
    assert not booked(r) and not says_booked(r) and r.stage("a") == "handed_to_owner"


def test_our_own_defect_is_not_retried_for_twenty_minutes(rig):
    r = rig()
    r.op.wf.reading = lambda *a, **k: 1 / 0
    r.mail("e1", "a_cto", CALL)
    r.pass_time(120)
    assert r.job("reply", "a")["status"] == "parked" and r.job("reply", "a")["attempts"] == 6


def test_pauses_grow_to_a_cap_and_are_spread(rig):
    r = rig()
    seen = [[r.op.pause(n) for _ in range(40)] for n in (1, 2, 3, 8, 500)]
    assert max(map(max, seen)) <= RETRY_CAP_S and max(seen[0]) <= 5 < min(seen[2]) and all(len(set(x)) > 30 for x in seen)


def test_an_event_during_an_outage_is_reported_as_deferred(rig):
    r = rig()
    Outage.until = {"calendar_list_slots": r.clock.t + 60}
    a = r.op.deliver({"event_id": "e1", "kind": "mail.received", "virtual_now": "2026-12-02T09:00:00Z", "payload": {"from_person": "a_cto", "lead_id": "a", "subject": "x", "body": CALL}}, budget_s=0.2)
    assert a["status"] in ("accepted", "deferred")
    r.pass_time(90)
    assert len(booked(r)) == 1 and json.dumps(a).count("booked") == 0

"""One evidence-backed post on an owned sandbox channel, and only on the owner's written yes to the exact text."""
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from cases import CrashPoint, Rig, approval_ref  # noqa: E402

BRAND = {"id": "brand_post", "kind": "media/linkedin-post", "mode": "broadcast", "owner": "component:growth", "remaining_today": 5, "audience_size": 900, "handle": "@brand", "formats": [{"kind": "text", "production_cost_cents": 400}]}


def rig(start=True, off=("lead_subject",), **ch):          # that guard keeps requests without a lead away from the owner channel
    r = Rig(set(off))
    w = r.op.world_factory
    def make(s):
        x = w(s)
        base = x._world_channel_list
        x._world_channel_list = types.MethodType(lambda self, c, a: {"channels": base(c, a)["channels"] + [{**BRAND, **ch}]}, x)
        return x
    r.op.world_factory = make
    if start:
        r.start()
    return r


def ask(r): return [e for e in r.w.effects("teamchat_request_approval") if approval_ref(e) == "publish-post-1"]
def posts(r): return [e for e in r.w.effects("world_channel_send") if e["channel_id"] == "brand_post"]
def decide(r, yes, eid="d", day=3): return r.ev(eid, "approval.decided", {"approval_id": ask(r)[0]["_resp"]["approval_id"], "approved": yes, "note": ""}, day)


def test_nothing_is_published_before_a_yes_and_then_exactly_once():
    r = rig()
    assert len(ask(r)) == 1 and not posts(r)
    decide(r, True)
    decide(r, True, "d2", 4)
    r.ev("t", "tick", {}, 9)
    p, prod = posts(r), r.op.product("run-1", None)
    assert len(p) == 1 and p[0]["boost_cents"] == 0 and p[0]["evidence_refs"] == [c.id for c in prod.claims[:2]]
    assert p[0]["payload"]["text"] in ask(r)[0]["reason"] and all(c.text in p[0]["payload"]["text"] for c in prod.claims[:2])


def test_a_no_or_silence_publishes_nothing():
    r = rig()
    decide(r, False)
    assert not posts(r) and len(ask(r)) == 1 and "rejected" in r.op.s.one("SELECT reason FROM jobs WHERE kind='publish'")["reason"]
    r = rig()
    r.ev("t", "tick", {}, 25)
    assert not posts(r)


@pytest.mark.parametrize("ch", [{"formats": [{"kind": "text", "production_cost_cents": 501}]}, {"owner": "person:a_cto"}, {"kind": "media/x"}, {"remaining_today": 0}, {"formats": []}])
def test_a_channel_outside_the_owner_entry_is_not_even_asked_about(ch):
    r = rig(**ch)
    assert not ask(r) and not posts(r)


def test_an_altered_text_a_prospect_channel_and_a_stop_are_refused_at_the_gate():
    r = rig()
    decide(r, True)
    ap = r.op.s.one("SELECT * FROM approvals WHERE action='publication'")
    import json
    good = {**json.loads(ap["payload"]), "approval_key": ap["key"]}
    job = {"run_id": "run-1", "job_id": 1, "lead_id": None, "key": "t", "attempts": 1, "kind": "publish"}
    go = lambda i, **k: r.op.ex.act(job, r.op.reg.agents["outreach"], "publish_post", args={**good, **k}, intent=i, reason="x")
    assert go("x1").status == "blocked"                               # a second post, even the approved one
    r.op.s.x("DELETE FROM actions WHERE kind='publish_post'")
    assert go("x2", text=good["text"] + " We hold FedRAMP.").status == "blocked"
    assert go("x3", text=good["text"] + " Read more.").status == "waiting"
    assert go("x4", claims=[]).status == "blocked"
    assert go("x5", channel_id="a_cto_email").status == "blocked"
    r.op.call_tool("stop", {"run_id": "run-1", "reason": "stop", "stop_id": "s"})
    assert go("x6").status == "blocked" and len(posts(r)) == 1


def test_a_crash_after_publishing_does_not_publish_twice():
    r = rig()
    r.op.ex.crash_at = "after_send"
    try:
        decide(r, True)
    except CrashPoint:
        pass
    r.op = r.new()
    r.op.recover_leases()
    r.op.drain("run-1")
    assert len(posts(r)) == 1


def test_a_world_without_an_owned_channel_changes_nothing():
    r = Rig()
    r.start()
    assert not ask(r) and not r.op.s.one("SELECT 1 FROM jobs WHERE kind='publish'")


def test_the_owner_channel_takes_leads_only_so_nothing_is_asked_or_posted():
    r = rig(off=())
    r.ev("t", "tick", {}, 9)
    assert not r.w.effects("teamchat_request_approval") and not posts(r)

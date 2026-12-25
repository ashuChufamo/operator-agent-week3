"""Run 1, 2026-12-25: the platform's relay answered 502 from 22:42 to the end, and two events were never handed to us. These reproduce each way an exchange can break."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from operator_agent.service import Quit, Relay, backoff
from operator_agent.store import Store


class Op:
    def __init__(self, path):
        self.s, self.runs, self.woken = Store(path), [], []

    def call_tool(self, tool, a):
        return {"state": "idle"}

    def deliver(self, a, budget_s=0):
        self.runs.append(a["event_id"])
        return {"event_id": a["event_id"], "status": "handled", "summary": "x"}

    def reconcile_now(self, why):
        self.woken.append(why)


class Hub:
    """A relay that keeps the first answer per message, like the real one, and can be told to fail."""

    def __init__(self):
        self.items, self.answers, self.replies, self.fail, self.drop_reply, self.fail_ack = [], {}, 0, 0, 0, False
        hub = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a): ...

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["content-length"])))["params"]
                tool, a = b["name"], b["arguments"]
                if hub.fail > 0 or (hub.fail_ack and tool == "endpoint_inbox_ack"):
                    hub.fail -= tool != "endpoint_inbox_ack"
                    return self.out(502, {})
                if tool == "endpoint_inbox_next":
                    if not hub.items:
                        time.sleep(0.05)
                    return self.out(200, {"item": hub.items.pop(0) if hub.items else None})
                if tool == "endpoint_reply":
                    hub.replies += 1
                    first = a["message_id"] not in hub.answers
                    hub.answers.setdefault(a["message_id"], a.get("output"))
                    if hub.drop_reply > 0:                       # it was stored, but the response never reaches us
                        hub.drop_reply -= 1
                        self.close_connection = True
                        return self.connection.close()
                    return self.out(200, {"status": "accepted" if first else "duplicate"})
                self.out(200, {})

            def out(self, code, o):
                body = json.dumps({"result": {"structuredContent": o}}).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"


def item(mid, left=20.0, eid=None):
    return {"message_id": mid, "kind": "call", "tool": "deliver", "deadline_ms": (time.time() + left) * 1000,
            "args": {"event_id": eid or f"ev-{mid}", "kind": "tick", "virtual_now": "2026-12-26T09:00:00Z", "payload": {}}}


@pytest.fixture
def env(tmp_path):
    h, op = Hub(), Op(tmp_path / "s.db")
    yield h, op, Relay(op, h.url, "k")
    h.srv.shutdown()


def state(op, mid):
    return op.s.one("SELECT state FROM relay WHERE message_id=?", mid)["state"]


def test_502_outage_then_recovery(env):
    h, op, r = env
    h.fail, q = 5, Quit()
    h.items.append(item("a"))
    t = threading.Thread(target=r.loop, args=(q,), daemon=True)
    t.start()
    end = time.time() + 15
    while time.time() < end and "a" not in h.answers:
        time.sleep(0.05)
    q.set()
    t.join(5)
    assert "a" in h.answers and op.runs == ["ev-a"]
    assert len(op.woken) == 1                                  # what was missed meanwhile is looked up in the world


def test_response_lost_after_the_relay_stored_it(env):
    h, op, r = env
    h.drop_reply = 1
    r.handle(item("a"))
    assert h.replies == 2 and op.runs == ["ev-a"] and state(op, "a") == "duplicate"


def test_lost_ack_and_redelivery_do_the_work_once(env):
    h, op, r = env
    h.fail_ack = True
    r.handle(item("a"))
    r.handle(item("a"))
    assert op.runs == ["ev-a"] and h.replies == 2


def test_restart_sends_the_stored_answer(env):
    h, op, r = env
    h.fail = 99
    r.handle(item("a", left=1.5))                                # worked on, but no answer got out before this process ended
    op.s.x("UPDATE relay SET state='answered',deadline=?", time.time() + 20)
    h.fail, again = 0, Relay(op, h.url, "k")
    with ThreadPoolExecutor(2) as pool:
        assert again.resume(pool) == 1
    assert h.answers["a"]["event_id"] == "ev-a" and op.runs == ["ev-a"] and state(op, "a") == "accepted"


def test_restart_before_the_work_finished(env):
    h, op, r = env
    r._keep(item("a"), time.time() + 20)
    with ThreadPoolExecutor(2) as pool:
        r.resume(pool)
    assert op.runs == ["ev-a"] and "a" in h.answers


def test_no_answer_is_sent_after_the_deadline(env):
    h, op, r = env
    h.fail, t = 99, time.time()
    r.handle(item("a", left=2))
    assert time.time() - t < 4 and state(op, "a") == "expired" and "a" not in h.answers


def test_one_stuck_item_does_not_hold_the_others(env):
    h, op, r = env
    slow = op.deliver
    op.deliver = lambda a, budget_s=0: (time.sleep(2) if a["event_id"] == "ev-slow" else None, slow(a))[1]
    q, t0 = Quit(), time.time()
    h.items += [item("slow"), item("b")]
    t = threading.Thread(target=r.loop, args=(q,), daemon=True)
    t.start()
    while "b" not in h.answers and time.time() - t0 < 5:
        time.sleep(0.02)
    assert time.time() - t0 < 1.5
    q.set()
    t.join(5)


def test_backoff_grows_is_capped_and_varies():
    assert max(backoff(0) for _ in range(50)) <= 0.5 and max(backoff(9) for _ in range(50)) <= 8 and len({backoff(3) for _ in range(5)}) > 1

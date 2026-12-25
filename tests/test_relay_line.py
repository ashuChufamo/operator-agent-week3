"""Found on 2026-12-25: on a poor network the health check missed its five seconds while a new connection was set up for each answer."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from operator_agent.service import Relay


class Op:
    def call_tool(self, tool, args):
        return {"name": "x"}


def test_answers_reuse_connections_and_never_wait_for_the_ack():
    seen, peers = [], set()

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a): ...

        def do_POST(self):
            b = json.loads(self.rfile.read(int(self.headers["content-length"])))
            tool, mid = b["params"]["name"], b["params"]["arguments"]["message_id"]
            seen.append((tool, mid, time.time()))
            peers.add(self.client_address)
            if (tool, mid) == ("endpoint_inbox_ack", "slow"):
                time.sleep(4)
            out = b'{"result": {"structuredContent": {}}}'
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    r = Relay(Op(), f"http://127.0.0.1:{srv.server_port}", "k")
    item = lambda m: {"message_id": m, "kind": "call", "tool": "describe", "args": {}, "deadline_ms": (time.time() + 5) * 1000}
    r.handle(item("a"))
    time.sleep(6)                                   # longer than the library's own five-second default
    r.handle(item("b"))
    assert len(peers) <= 2                          # one for acknowledgements, one for answers; none opened for b
    t = time.time()
    r.handle(item("slow"))
    replies = {m: at for tool, m, at in seen if tool == "endpoint_reply"}
    assert replies["slow"] - t < 1
    srv.shutdown()

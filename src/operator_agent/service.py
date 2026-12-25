"""Runs the operator: background workers plus the relay loop (default) or a signed HTTPS front door.

The inbox / ack / reply mechanics follow our Week 2 relay client; the handlers are new.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from .contract import TOOLS, check
from .gateway import env_routes
from .operator import Operator
from .registry import ROOT
from .webhooks import Rejected, remember, replayed, verify


def log(*a: Any) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


class Quit:
    """A stop flag that is safe to set from a signal handler. Event.set() takes a lock, so a second SIGTERM arriving
    inside the first handler deadlocked the process and left it holding the state directory."""
    def __init__(self) -> None:
        self.on = False

    def set(self) -> None:
        self.on = True

    def is_set(self) -> bool:
        return self.on

    def wait(self, seconds: float | None = None) -> bool:
        end = None if seconds is None else time.time() + seconds
        while not self.on and (end is None or time.time() < end):
            time.sleep(0.2)
        return self.on


def line() -> httpx.Client:
    """One relay connection. Kept open between messages, and a connect that stalls is retried: describe has only five seconds in all."""
    return httpx.Client(transport=httpx.HTTPTransport(retries=2, limits=httpx.Limits(keepalive_expiry=60)))


class Relay:
    def __init__(self, op: Operator, url: str, key: str) -> None:
        self.op, self.url, self.key = op, url, key
        self.poll, self.out = line(), line()

    def rpc(self, client: httpx.Client, tool: str, args: dict[str, Any], timeout: float) -> Any:
        r = client.post(self.url, timeout=httpx.Timeout(timeout, connect=3), headers={"Authorization": f"Bearer {self.key}", "Accept": "application/json, text/event-stream"},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})
        r.raise_for_status()
        t = r.text
        if "event-stream" in r.headers.get("content-type", ""):
            t = [x[5:] for x in t.splitlines() if x.startswith("data:") and x[5:].strip()][-1]
        b = json.loads(t)
        if b.get("error"):
            raise RuntimeError(f"relay rpc {b['error'].get('code')}")
        res = b.get("result", {})
        if res.get("structuredContent") is not None:
            return res["structuredContent"]
        return json.loads("\n".join(c.get("text", "") for c in res.get("content", [])) or "{}")

    def ack(self, mid: str, timeout: float) -> None:
        try:
            self.rpc(self.out, "endpoint_inbox_ack", {"message_id": mid}, timeout)
        except Exception as e:
            log("ack failed", type(e).__name__)           # the item comes again with the same id; every tool is idempotent

    def handle(self, it: dict[str, Any]) -> None:
        mid, kind, tool = it["message_id"], it.get("kind"), it.get("tool") or ""
        t0 = time.time()
        left = (it.get("deadline_ms") or (t0 + 60) * 1000) / 1000 - t0
        threading.Thread(target=self.ack, args=(mid, max(2, min(10, left / 3))), daemon=True).start()      # beside the work, never in front of it
        try:
            if kind == "webhook":
                b = it.get("body") or {}
                out = self.op.deliver({"event_id": f"wh:{it.get('webhook_id') or mid}", "kind": b.get("type") or it.get("type"), "payload": b.get("data") or {}, "run_id": it.get("run_id")},
                                      budget_s=max(0.5, min(left - 5, 4)))
                out = {"received": True, **out}
            else:
                tool = tool or "describe"
                a = it.get("args") or it.get("arguments") or {}
                check(tool, a)
                if tool == "deliver":
                    out = self.op.deliver({**a, "run_id": it.get("run_id")} if it.get("run_id") else a, budget_s=max(1.0, min(left - 12, 95)))
                else:
                    out = self.op.call_tool(tool, {**a, "run_id": it["run_id"]} if tool == "stop" and it.get("run_id") else a)
            args = {"message_id": mid, "output": out}
        except Exception as e:
            log("handler error", tool, type(e).__name__, str(e)[:200])
            args = {"message_id": mid, "error": {"code": "handler_error", "message": type(e).__name__}}
        for i, wait in enumerate((2, 3, 15) if tool in ("describe", "status", "stop") else (5, 8, 15)):      # the relay keeps the first answer, so sending it again is safe
            try:
                self.rpc(self.out, "endpoint_reply", args, wait)
                break
            except Exception as e:
                log("reply failed", type(e).__name__)
                time.sleep(0.5 * (i + 1))
        log(kind, tool or it.get("type"), f"{time.time() - t0:.1f}s", str(args.get("output", args.get("error")))[:260])

    def loop(self, quit_: Quit) -> None:
        with ThreadPoolExecutor(8) as pool:
            while not quit_.is_set():
                try:
                    r = self.rpc(self.poll, "endpoint_inbox_next", {"wait_s": 10}, 20)
                    if isinstance(r.get("item"), dict):
                        pool.submit(self.handle, r["item"])
                except Exception as e:
                    log("poll", type(e).__name__, str(e)[:120])
                    self.poll = line()
                    quit_.wait(10 if "401" in str(e) or "403" in str(e) else 1)


def http_handler(op: Operator, secret: str) -> type[BaseHTTPRequestHandler]:
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None: ...

        def _send(self, code: int, body: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode())

        def do_POST(self) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 262144:
                return self._send(413, "{}")
            raw = self.rfile.read(n)
            try:
                wid = verify(secret, dict(self.headers), raw)
            except Rejected as e:
                return self._send(401, json.dumps({"error": str(e)}))
            try:
                q = json.loads(raw)
            except ValueError:
                return self._send(400, "{}")
            m = q.get("method")
            wid = f"{wid}:{m}"                     # one id signs one message; the method keeps handshake and call apart
            old = replayed(op.s, wid)
            if old:
                return self._send(200, old)
            if m == "notifications/initialized":
                return self._send(202, "")
            if m == "initialize":
                res: Any = {"protocolVersion": (q.get("params") or {}).get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "ashu-operator-agent", "version": "1"}}
            elif m == "tools/list":
                res = {"tools": [{"name": k, "inputSchema": v} for k, v in TOOLS.items()]}
            elif m == "tools/call":
                p = q.get("params") or {}
                try:
                    check(p.get("name", ""), p.get("arguments") or {})
                    o = op.call_tool(p["name"], p.get("arguments") or {})
                    res = {"structuredContent": o, "content": [{"type": "text", "text": json.dumps(o)}], "isError": False}
                except Exception as e:
                    res = {"content": [{"type": "text", "text": json.dumps({"error": type(e).__name__})}], "isError": True}
            else:
                return self._send(200, json.dumps({"jsonrpc": "2.0", "id": q.get("id"), "error": {"code": -32601, "message": "method not found"}}))
            body = json.dumps({"jsonrpc": "2.0", "id": q.get("id"), "result": res})
            remember(op.s, wid, body)
            self._send(200, body)
    return H


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--transport", choices=["relay", "https"], default="relay")
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--var", default=str(ROOT / "var" / "live"))
    a = ap.parse_args()
    load_dotenv(ROOT / ".env")
    for extra in filter(None, os.getenv("OPERATOR_EXTRA_ENV", "").split(":")):
        load_dotenv(extra, override=False)
    var = Path(a.var)
    var.mkdir(parents=True, exist_ok=True)
    lock = open(var / "service.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("another service already owns this state directory", file=sys.stderr)
        return 1
    op = Operator(var, env_routes())
    op.start_workers(1)
    quit_ = Quit()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: quit_.set())
    log("operator up", a.transport, "pid", os.getpid(), "providers", len(op.gw.routes["light"]))
    if a.transport == "relay":
        Relay(op, os.environ["OPERATOR_RELAY_URL"], os.environ["OPERATOR_RELAY_KEY"]).loop(quit_)
    else:
        srv = ThreadingHTTPServer(("127.0.0.1", a.port), http_handler(op, os.environ["OPERATOR_SIGNING_SECRET"]))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        quit_.wait()
    op.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

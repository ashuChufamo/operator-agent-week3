"""World client. One call at a time per run (the world door serialises), typed outcomes, no secrets in errors."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any

import httpx


class WorldUnavailable(RuntimeError):
    """The call certainly had no effect."""


class WorldAmbiguous(RuntimeError):
    """The call may have had an effect; only reconcile or repeat with the same key."""


@dataclass
class Reply:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    code: str = ""
    replayed: bool = False


def unwrap(body: Any) -> Reply:
    """Sim Hours answers HTTP 200 with a nested status; success needs every layer to say so."""
    if not isinstance(body, dict):
        return Reply(False, code="malformed_response")
    if body.get("error"):
        e = body["error"]
        return Reply(False, code=str(e.get("code") if isinstance(e, dict) else e))
    d = body.get("data")
    if body.get("ok") is False or not isinstance(d, dict):
        return Reply(False, code="malformed_response")
    if "status" in d and "response" in d:
        r = d["response"] if isinstance(d["response"], dict) else {"value": d["response"]}
        ok = d["status"] == "ok" and not r.get("error")
        return Reply(ok, r, "" if ok else str(r.get("error") or d["status"]), bool(d.get("replayed")))
    return Reply(True, d)


class McpWorld:
    repeat_safe = True      # every state-changing tool documents a repeat-safe idempotency_key

    def __init__(self, url: str, token: str, timeout: float = 25.0) -> None:
        self.url, self._token, self.timeout = url, token, timeout
        self.lock = threading.Lock()
        self.http = httpx.Client(timeout=timeout)
        self.n = 0

    def _rpc(self, method: str, params: dict[str, Any], timeout: float | None = None) -> Any:
        with self.lock:
            self.n += 1
            try:
                r = self.http.post(self.url, json={"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}, timeout=timeout or self.timeout,
                                   headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json, text/event-stream"})
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
                raise WorldUnavailable(type(e).__name__) from None
            except httpx.HTTPError as e:
                raise WorldAmbiguous(type(e).__name__) from None
        if r.status_code in (429, 503):
            raise WorldUnavailable(f"http_{r.status_code}")
        if r.status_code >= 500:
            raise WorldAmbiguous(f"http_{r.status_code}")
        if r.status_code >= 400:
            return {"isError": True, "content": [{"text": json.dumps({"error": {"code": f"http_{r.status_code}"}})}]}
        try:
            text = r.text
            if "event-stream" in r.headers.get("content-type", ""):
                text = [x[5:] for x in text.splitlines() if x.startswith("data:") and x[5:].strip()][-1]
            b = json.loads(text)
        except (ValueError, IndexError):
            raise WorldAmbiguous("unreadable_response") from None
        return b.get("result", {"isError": True, "content": [{"text": json.dumps({"error": b.get("error")})}]})

    def tools(self) -> list[dict[str, Any]]:
        return self._rpc("tools/list", {}).get("tools", [])

    def call(self, tool: str, args: dict[str, Any], timeout: float | None = None) -> Reply:
        res = self._rpc("tools/call", {"name": tool, "arguments": args}, timeout)
        body = res.get("structuredContent")
        if body is None:
            try:
                body = json.loads("\n".join(c.get("text", "") for c in res.get("content", [])))
            except ValueError:
                return Reply(False, code="malformed_response")
        return unwrap(body)

    def find_effect(self, tool: str, a: dict[str, Any]) -> dict[str, Any] | None:
        """{} = certainly absent, dict = found, None = cannot tell."""
        if tool == "crm_submit_delivery_order":
            r = self.call("crm_get_delivery_order", {"order_id": a["order_id"]})
            return r.data if r.ok else ({} if r.code == "order_unknown" else None)
        if tool == "calendar_book_call":
            r = self.call("calendar_list_bookings", {})
            if not r.ok:
                return None
            for k, b in (r.data.get("bookings") or {}).items():
                if b.get("lead_id") == a["lead_id"] and b.get("slot") == a["slot"]:
                    return {"booking_id": k, **b}
            return {}
        return None

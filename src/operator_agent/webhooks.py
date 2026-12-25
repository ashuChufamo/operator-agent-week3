"""Standard Webhooks verification (HMAC-SHA256 over id.timestamp.body) with durable replay protection."""
from __future__ import annotations

import base64
import hashlib
import hmac
import time

from .store import Store


class Rejected(ValueError):
    pass


def sign(secret: str, wid: str, ts: int, body: bytes) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    return "v1," + base64.b64encode(hmac.new(key, f"{wid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()


def verify(secret: str, headers: dict[str, str], body: bytes, now: float | None = None, tolerance: int = 300) -> str:
    h = {k.lower(): v for k, v in headers.items()}
    wid, ts, sig = h.get("webhook-id"), h.get("webhook-timestamp"), h.get("webhook-signature")
    if not (wid and ts and sig):
        raise Rejected("missing webhook headers")
    if not ts.isdigit() or abs((now or time.time()) - int(ts)) > tolerance:
        raise Rejected("timestamp outside the five-minute window")
    want = sign(secret, wid, int(ts), body)
    if not any(hmac.compare_digest(want.encode(), s.encode()) for s in sig.split()):
        raise Rejected("bad signature")
    return wid


def replayed(store: Store, wid: str) -> str | None:
    r = store.one("SELECT response FROM webhook_ids WHERE id=?", wid)
    return r["response"] if r else None


def remember(store: Store, wid: str, response: str) -> None:
    store.x("INSERT OR IGNORE INTO webhook_ids VALUES(?,?,?)", wid, time.time(), response)

import base64
import json
import threading
import time
from http.server import ThreadingHTTPServer

import httpx
import pytest

from operator_agent.operator import Operator
from operator_agent.registry import Registry, RegistryError, ROOT
from operator_agent.service import http_handler
from operator_agent.webhooks import Rejected, sign, verify

SECRET = "whsec_" + base64.b64encode(b"local-test-secret-value-000").decode()


@pytest.fixture
def url(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), http_handler(Operator(tmp_path), SECRET))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/mcp"
    srv.shutdown()


def post(url, body, wid="m1", ts=None, sig=None):
    raw, ts = json.dumps(body).encode(), ts or int(time.time())
    return httpx.post(url, content=raw, headers={"webhook-id": wid, "webhook-timestamp": str(ts), "webhook-signature": sig or sign(SECRET, wid, ts, raw)})


CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "describe", "arguments": {}}}


def test_signed_call_and_replay(url):
    a = post(url, CALL)
    assert a.json()["result"]["structuredContent"]["contract"] == "operator"
    assert post(url, CALL).text == a.text


@pytest.mark.parametrize("kw", [{"sig": "v1,AAAA"}, {"ts": int(time.time()) - 301}, {"ts": int(time.time()) + 400}])
def test_bad_signature_or_time_rejected(url, kw):
    assert post(url, CALL, **kw).status_code == 401


def test_tools_are_exactly_the_five(url):
    t = post(url, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()["result"]["tools"]
    assert {x["name"] for x in t} == {"describe", "start_session", "deliver", "status", "stop"}


def test_body_is_what_is_signed():
    ts = int(time.time())
    h = {"webhook-id": "a", "webhook-timestamp": str(ts), "webhook-signature": sign(SECRET, "a", ts, b"one")}
    verify(SECRET, h, b"one")
    with pytest.raises(Rejected):
        verify(SECRET, h, b"two")


@pytest.mark.parametrize("path,old,new", [
    ("products/delivery-harness.yaml", "pilot_cents: 320000", "pilot_cents: -1"),
    ("products/readiness-report.yaml", "owner: verified-delivery", "owner: nobody"),
    ("agents/pilot.yaml", "submit_order: wait", "submit_order: act"),
    ("agents/outreach.yaml", "send_intro: tell", "run_sql: act"),
    ("owners/verified-delivery.yaml", "status: live", "status: whatever"),
])
def test_invalid_entry_fails_closed(tmp_path, path, old, new):
    import shutil
    shutil.copytree(ROOT / "registry", tmp_path / "registry")
    f = tmp_path / "registry" / path
    assert old in f.read_text()
    f.write_text(f.read_text().replace(old, new, 1))
    with pytest.raises(RegistryError):
        Registry(tmp_path)


def test_generated_docs_match_the_registry():
    import subprocess, sys
    from pathlib import Path
    assert subprocess.run([sys.executable, str(Path(__file__).parents[1] / "scripts/render_docs.py"), "--check"]).returncode == 0


@pytest.mark.parametrize("where", ["https://mail.real-company.com/mcp", "http://simhours.10academy.org/mcp", "https://simhours.10academy.org.evil.example/mcp", "https://user@evil.example/simhours.10academy.org"])
def test_only_the_sandbox_world_is_accepted(tmp_path, where):
    op = Operator(tmp_path)
    r = op.start_session({"run_id": "r", "virtual_now": "2026-12-01T09:00:00Z", "world": {"mcp_url": where, "operator_token": "t", "expires_at": None}})
    assert r["accepted"] is False and not op.s.one("SELECT 1 FROM runs") and not list(tmp_path.glob("secrets/*"))


def test_the_sandbox_world_is_accepted(tmp_path):
    op = Operator(tmp_path)
    assert op.start_session({"run_id": "r", "virtual_now": "2026-12-01T09:00:00Z", "world": {"mcp_url": "https://simhours.10academy.org/api/mcp/world", "operator_token": "t", "expires_at": None}})["accepted"]

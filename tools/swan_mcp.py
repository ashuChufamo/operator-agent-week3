#!/usr/bin/env python3
"""Tiny Sim Hours MCP client. Token stays in ~/.config/devin/private."""
import json
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

URL = "https://swan.10academy.org/api/mcp/author"
TOKEN_FILE = Path("/home/ashu/.config/devin/private/swan-oauth-token.json")


CLIENT_FILE = Path("/home/ashu/.config/devin/private/swan-oauth-client.json")


def refresh():
    data = json.loads(TOKEN_FILE.read_text())
    client = json.loads(CLIENT_FILE.read_text())
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": data["refresh_token"],
        "client_id": client["client_id"],
        "resource": URL,
    }).encode()
    req = urllib.request.Request("https://swan.10academy.org/oauth/token", data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        new = json.loads(resp.read().decode())
    new.setdefault("refresh_token", data["refresh_token"])
    new["obtained_at"] = int(time.time())
    TOKEN_FILE.write_text(json.dumps(new, indent=2))


def access_token():
    data = json.loads(TOKEN_FILE.read_text())
    if time.time() - data.get("obtained_at", 0) > data.get("expires_in", 3600) - 120:
        refresh()
        data = json.loads(TOKEN_FILE.read_text())
    return data["access_token"]


def rpc(method, params=None, idx=1):
    body = json.dumps({"jsonrpc": "2.0", "id": idx, "method": method, "params": params or {}}).encode()
    req = urllib.request.Request(
        URL,
        data=body,
        headers={
            "Authorization": "Bearer " + access_token(),
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode())


def tool(name, arguments=None):
    resp = rpc("tools/call", {"name": name, "arguments": arguments or {}}, int(time.time() * 1000) % 100000)
    if "error" in resp:
        raise RuntimeError(json.dumps(resp["error"], indent=2))
    return resp.get("result", {})


def main():
    if len(sys.argv) < 2:
        print("usage: swan_mcp.py TOOL [json-args]", file=sys.stderr)
        return 2
    args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    print(json.dumps(tool(sys.argv[1], args), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

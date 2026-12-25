"""operator@1 tool schemas and argument checks, shared by the relay and HTTPS transports."""
from __future__ import annotations

from typing import Any

S = {"type": "string"}
TOOLS: dict[str, dict[str, Any]] = {
    "describe": {"type": "object", "properties": {}},
    "start_session": {"type": "object", "required": ["run_id", "client_name", "brief", "goal", "world", "virtual_now"], "properties": {
        "run_id": S, "client_name": S, "brief": S, "goal": {"type": "object"}, "world": {"type": "object"}, "virtual_now": S, "owner_brief_id": S, "products": {"type": "array"}, "deadline_at": S}},
    "deliver": {"type": "object", "required": ["event_id", "kind", "payload"], "properties": {"event_id": S, "kind": S, "virtual_now": S, "payload": {"type": "object"}}},
    "status": {"type": "object", "properties": {}},
    "stop": {"type": "object", "required": ["stop_id"], "properties": {"stop_id": S, "reason": S, "virtual_now": S}},
}


def check(tool: str, a: dict[str, Any]) -> None:
    if tool not in TOOLS:
        raise ValueError(f"unknown tool {tool}")
    missing = [k for k in TOOLS[tool].get("required", []) if k not in a]
    if missing:
        raise ValueError(f"missing {', '.join(missing)}")

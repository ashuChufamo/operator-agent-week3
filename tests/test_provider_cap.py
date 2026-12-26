"""A paid provider goes first, never passes its cap for a run, and hands over to the next one."""
import json
import time

import pytest
from pydantic import BaseModel

from operator_agent.gateway import Gateway, ModelFailure, Raw, Route, env_routes
from operator_agent.registry import Registry
from operator_agent.store import Store


class Out(BaseModel):
    a: int


def rig(tmp_path, *routes):
    gw = Gateway(Store(tmp_path / "x.db"), {"light": list(routes)})
    agent = Registry().agents["conversation"]
    def ask(run="r"):
        return gw.ask(run=run, job={"job_id": 1, "lead_id": "l"}, agent=agent, stage="t", system="s" * 400, blocks=[("inbound", "x" * 4000)], schema=Out, semantic=lambda v: None,
                      budget_usd=100.0, day_limit=10_000, now_v="2026-12-01T00:00:00Z", deadline=time.time() + 60)
    return gw, ask


def route(name, answer, cap=None, cost=None):
    log = []
    def call(m, n, t):
        log.append(n)
        x = answer(len(log)) if callable(answer) else answer
        if isinstance(x, Exception):
            raise x
        return Raw(x, "stop", 1000, 50, cost=cost)
    return Route(name, "m", call, 0.25, 1.50, cap), log


def test_the_cap_is_never_passed_and_the_next_provider_takes_over(tmp_path):
    paid, a = route("openrouter", '{"a":1}', cap=0.01, cost=0.002)
    free, b = route("gemini", '{"a":1}')
    gw, ask = rig(tmp_path, paid, free)
    for _ in range(12):
        ask()
    used = gw.s.one("SELECT sum(cost_usd) c FROM llm_calls WHERE provider='openrouter'")["c"]
    assert 0 < used <= 0.01 and len(a) + len(b) == 12 and b
    ask("another-run")
    assert len(a) + len(b) == 13 and gw.s.one("SELECT 1 FROM llm_calls WHERE run_id='another-run' AND provider='openrouter'")


def test_retries_and_unanswered_calls_count_toward_the_cap(tmp_path):
    paid, a = route("openrouter", ModelFailure("timeout"), cap=0.004)
    gw, ask = rig(tmp_path, paid)
    for _ in range(4):
        gw.cool.clear()
        with pytest.raises(ModelFailure):
            ask()
    used = gw.s.one("SELECT sum(cost_usd) c FROM llm_calls")["c"]
    assert 0 < used <= 0.004 and gw.s.one("SELECT 1 FROM llm_calls WHERE cost_basis='held_worst_case'")
    with pytest.raises(ModelFailure, match="budget_exhausted"):
        gw.cool.clear()
        ask()


@pytest.mark.parametrize("bad", [ModelFailure("auth_or_request", "402"), ModelFailure("rate_limited", "retry_after=45"), ModelFailure("provider_error", "502"), ModelFailure("malformed_envelope")])
def test_a_failing_paid_provider_falls_back(tmp_path, bad):
    paid, _ = route("openrouter", bad, cap=0.25)
    free, b = route("gemini", '{"a":1}')
    _, ask = rig(tmp_path, paid, free)
    assert ask().a == 1 and len(b) == 1


def test_order_model_and_cap_from_the_environment(monkeypatch):
    for k in ("GEMINI_API_KEY_1", "GEMINI_API_KEY_3", "NVIDIA_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "x"); monkeypatch.setenv("GEMINI_API_KEY_2", "x"); monkeypatch.setenv("GEMINI_API_KEY_4", "x")
    monkeypatch.delenv("OPENROUTER_RUN_CAP_USD", raising=False)
    rs = env_routes()["light"]
    assert [r.provider for r in rs] == ["openrouter", "gemini_k4", "gemini_k2"] and rs[0].cap_usd == 0.25 and rs[1].cap_usd is None
    assert rs[0].model.endswith(rs[1].model)

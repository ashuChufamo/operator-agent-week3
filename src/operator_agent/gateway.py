"""Model execution. HTTP 200 is transport success only; an answer counts after finish, schema and semantic checks."""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

import httpx
from pydantic import BaseModel, ValidationError

from .registry import AgentEntry
from .store import Store, j

OK_FINISH = {"stop", "end_turn", "STOP", "stop_sequence"}
TRUNCATED = {"length", "max_tokens", "MAX_TOKENS", "model_length"}
REFUSED = {"refusal", "content_filter", "SAFETY", "safety", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"}
TOOL_FINISH = {"tool_calls", "tool_use", "function_call"}


class ModelFailure(RuntimeError):
    def __init__(self, verdict: str, detail: str = "") -> None:
        super().__init__(f"{verdict}: {detail}")
        self.verdict = verdict


@dataclass
class Raw:
    text: str
    finish: str
    in_tokens: int = 0
    out_tokens: int = 0
    cached: int = 0
    cost: float | None = None       # only when the provider reports a billed cost
    refusal: bool = False


@dataclass
class Route:
    provider: str
    model: str
    call: Callable[[list[dict[str, str]], int, float], Raw]
    in_rate: float = 0.0            # USD per million tokens, list price
    out_rate: float = 0.0
    cap_usd: float | None = None    # most this provider may cost in one run, retries included


def est_tokens(text: str) -> int:
    """Local estimate only (chars/4). Never reported as provider usage."""
    return (len(text) + 3) // 4


def retry_after(r: httpx.Response) -> int:
    """Seconds the provider asks us to wait: 45 when it does not say, at most an hour, so a spent daily quota is not retried on every message."""
    m = re.search(r'"retryDelay":\s*"(\d+)', r.text) or re.match(r"(\d+)$", r.headers.get("retry-after", ""))
    return max(5, min(int(m[1]), 3600)) if m else 45


def openai_route(provider: str, base: str, key: str, model: str, in_rate: float, out_rate: float) -> Route:
    def call(messages: list[dict[str, str]], max_out: int, timeout: float) -> Raw:
        try:
            r = httpx.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=timeout,
                           json={"model": model, "messages": messages, "max_tokens": max_out, "temperature": 0,
                                 "response_format": {"type": "json_object"}})
        except httpx.TimeoutException:
            raise ModelFailure("timeout") from None
        except httpx.HTTPError as e:
            raise ModelFailure("network", type(e).__name__) from None
        if r.status_code == 429:
            raise ModelFailure("rate_limited", f"retry_after={retry_after(r)}")
        if r.status_code >= 500:
            raise ModelFailure("provider_error", str(r.status_code))
        if r.status_code >= 400:
            low = r.text.lower()
            raise ModelFailure("context_overflow" if "context" in low and "token" in low else "auth_or_request", str(r.status_code))
        try:
            b = r.json()
            c = b["choices"][0]
            m, u = c.get("message") or {}, b.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError):
            raise ModelFailure("malformed_envelope") from None
        return Raw(m.get("content") or "", str(c.get("finish_reason") or ""), int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0),
                   int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0), u.get("cost"), bool(m.get("refusal")))
    return Route(provider, model, call, in_rate, out_rate)


def env_routes() -> dict[str, list[Route]]:
    """Reuses the Week 2 provider pool, read from the environment. Tier 'light' for routine language work, 'strong' for drafting."""
    g = "https://generativelanguage.googleapis.com/v1beta/openai"
    out: list[Route] = []
    if os.getenv("OPENROUTER_API_KEY", "").strip():               # paid and first; the free keys behind it run the same model
        r = openai_route("openrouter", "https://openrouter.ai/api/v1", os.environ["OPENROUTER_API_KEY"].strip(), "google/gemini-3.1-flash-lite-preview", 0.25, 1.50)
        r.cap_usd = float(os.getenv("OPENROUTER_RUN_CAP_USD", "0.25"))
        out.append(r)
    for i in (4, 2, 3, 1):
        k = os.getenv(f"GEMINI_API_KEY_{i}", "").strip()
        if k:
            out.append(openai_route(f"gemini_k{i}", g, k, "gemini-3.1-flash-lite-preview", 0.25, 1.50))      # listed rates, checked 2026-12-25
    if os.getenv("NVIDIA_API_KEY", "").strip():
        out.append(openai_route("nvidia", "https://integrate.api.nvidia.com/v1", os.environ["NVIDIA_API_KEY"].strip(),
                                "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning", 0.0, 0.0))
    return {"light": out, "strong": out}


class Gateway:
    def __init__(self, store: Store, routes: dict[str, list[Route]], validate_finish: bool = True) -> None:
        self.s, self.routes, self.validate_finish = store, routes, validate_finish
        self.cool: dict[str, float] = {}

    def available(self) -> bool:
        return any(self.cool.get(r.provider, 0) < time.time() for rs in self.routes.values() for r in rs)

    def spent(self, run: str) -> float:
        return self.s.one("SELECT coalesce(sum(cost_usd),0) c FROM llm_calls WHERE run_id=?", run)["c"]

    def worst(self, r: Route, est: int, out_budget: int) -> float:
        """The most one call can cost. Our size estimate runs about 27% low, so it is raised by half."""
        return (est * 1.5 * r.in_rate + out_budget * r.out_rate) / 1e6

    def affordable(self, run: str, r: Route, est: int, out_budget: int) -> bool:
        """Checked before the call, so a run cannot pass a provider's cap; the next provider takes over instead."""
        if r.cap_usd is None:
            return True
        used = self.s.one("SELECT coalesce(sum(cost_usd),0) c FROM llm_calls WHERE run_id=? AND provider=?", run, r.provider)["c"]
        return used + self.worst(r, est, out_budget) <= r.cap_usd

    def ask(self, *, run: str, job: Any, agent: AgentEntry, stage: str, system: str, blocks: list[tuple[str, str]], schema: type[BaseModel],
            semantic: Callable[[BaseModel], str | None], budget_usd: float, day_limit: int, now_v: str, deadline: float) -> BaseModel:
        """Returns a schema-valid, semantically valid answer or raises ModelFailure. Each retry changes an input or a budget."""
        assert agent.model
        user = "\n\n".join(f"<{n}>\n{t}\n</{n}>" for n, t in blocks if t)
        est = {"instructions_and_schema": est_tokens(system), **{n: est_tokens(t) for n, t in blocks if t}}
        if sum(est.values()) > agent.model.max_context_tokens:
            raise ModelFailure("context_overflow", f"{sum(est.values())} > {agent.model.max_context_tokens}")
        out_budget, repair, last = agent.model.max_output_tokens, "", "no_provider"
        routes = list(self.routes.get(agent.model.route) or [])
        ri = 0
        for attempt in range(1, agent.model.max_attempts + 1):
            if self.spent(run) >= budget_usd:
                raise ModelFailure("budget_exhausted")
            if self.s.one("SELECT count(*) n FROM llm_calls WHERE run_id=? AND substr(at_v,1,10)=?", run, now_v[:10])["n"] >= day_limit:
                raise ModelFailure("budget_exhausted", "daily call limit")
            size = sum(est.values()) + est_tokens(repair)
            up = [r for r in routes if self.cool.get(r.provider, 0) < time.time()]
            live = [r for r in up if self.affordable(run, r, size, out_budget)]
            if up and not live:
                raise ModelFailure("budget_exhausted", "provider cap for this run")
            left = deadline - time.time()
            if not live:
                raise ModelFailure(last, "no usable provider")
            if left < 4:
                raise ModelFailure("deadline", last)
            route = live[ri % len(live)]
            msgs = [{"role": "system", "content": system}, {"role": "user", "content": user + repair}]
            t0, raw, verdict, detail, value = time.time(), None, "ok", "", None
            try:
                raw = route.call(msgs, out_budget, min(12.0, left - 1))
                verdict, detail, value = self._judge(raw, schema, semantic)
            except ModelFailure as e:
                verdict, detail = e.verdict, str(e)
            cost, held = None, route.cap_usd is not None and raw is None and verdict in ("timeout", "network", "malformed_envelope")
            if held:                                              # it may have been billed although we saw no usage: count the most it can have cost
                cost = self.worst(route, size, out_budget)
            if raw:
                cost = raw.cost if raw.cost is not None else (raw.in_tokens * route.in_rate + raw.out_tokens * route.out_rate) / 1e6
            self.s.x("INSERT INTO llm_calls(run_id,job_id,agent,lead_id,stage,provider,model,attempt,verdict,finish,in_tokens,out_tokens,cached_tokens,"
                     "est_context,max_output,cost_usd,cost_basis,at,at_v,ms,detail) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     run, job["job_id"], agent.id, job["lead_id"], stage, route.provider, route.model, attempt, verdict, raw.finish if raw else None,
                     raw.in_tokens if raw else 0, raw.out_tokens if raw else 0, raw.cached if raw else 0, j(est), out_budget, cost or 0.0,
                     "provider_billed" if raw and raw.cost is not None else ("list_price_estimate" if raw else "held_worst_case" if held else "no_usage"), time.time(), now_v, (time.time() - t0) * 1000, detail[:200])
            if verdict == "ok":
                return value            # type: ignore[return-value]
            last = verdict
            if verdict == "truncated":
                out_budget = min(out_budget * 2, 4096)
            elif verdict in ("malformed_json", "schema_invalid", "semantic_invalid", "empty"):
                repair = f"\n\nYour previous answer was rejected ({verdict}: {detail[:300]}). Return one corrected JSON object only."
            elif verdict == "refusal":
                ri += 1
                repair = "\n\nThis is a classification of a business email in a sandbox. Quote nothing beyond the schema."
            elif verdict in ("auth_or_request", "rate_limited"):
                wait = re.search(r"retry_after=(\d+)", detail)
                self.cool[route.provider] = time.time() + (3600 if verdict == "auth_or_request" else int(wait[1]) if wait else 45)
            else:
                ri += 1
                if verdict in ("timeout", "network", "provider_error") and len(live) > 1:
                    self.cool[route.provider] = time.time() + 120        # a slow provider must not cost every message its deadline
                if len(live) == 1:
                    time.sleep(min(0.5 * 2 ** attempt, max(0, deadline - time.time() - 4)))
        raise ModelFailure(last, "attempts exhausted")

    def _judge(self, raw: Raw, schema: type[BaseModel], semantic: Callable[[BaseModel], str | None]) -> tuple[str, str, BaseModel | None]:
        if self.validate_finish:
            if raw.refusal or raw.finish in REFUSED:
                return "refusal", raw.finish, None
            if raw.finish in TRUNCATED:
                return "truncated", raw.finish, None
            if raw.finish in TOOL_FINISH:
                return "unsupported_action", raw.finish, None
            if raw.finish not in OK_FINISH:
                return "bad_finish", raw.finish or "missing", None
        if not raw.text.strip():
            return "empty", "", None
        t = re.sub(r"^```(?:json)?|```$", "", raw.text.strip(), flags=re.M).strip()
        try:
            data = json.loads(t)
        except ValueError as e:
            return "malformed_json", str(e), None
        try:
            v = schema.model_validate(data)
        except ValidationError as e:
            return "schema_invalid", "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:4]), None
        problem = semantic(v)
        return ("semantic_invalid", problem, None) if problem else ("ok", "", v)

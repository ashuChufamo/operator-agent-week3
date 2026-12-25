"""Found on 2026-12-25: a key whose daily quota was spent was tried again every 45 seconds."""
import httpx
import pytest

from operator_agent import gateway


@pytest.mark.parametrize("body,headers,want", [
    ('{"error":{"details":[{"retryDelay": "50650s"}]}}', {}, 3600),      # daily quota: wait the longest we allow
    ('{"error":{"details":[{"retryDelay": "12s"}]}}', {}, 12),
    ("{}", {"retry-after": "30"}, 30),
    ("{}", {"retry-after": "Fri, 25 Dec 2026 18:00:00 GMT"}, 45),
    ("not json", {}, 45),
])
def test_wait_follows_the_provider(body, headers, want):
    assert gateway.retry_after(httpx.Response(429, text=body, headers=headers)) == want


def test_the_wait_reaches_the_failure(monkeypatch):
    monkeypatch.setattr(gateway.httpx, "post", lambda *a, **k: httpx.Response(429, text='{"retryDelay": "50650s"}'))
    with pytest.raises(gateway.ModelFailure) as e:
        gateway.openai_route("p", "http://x", "k", "m", 0, 0).call([], 10, 5)
    assert e.value.verdict == "rate_limited" and "retry_after=3600" in str(e.value)

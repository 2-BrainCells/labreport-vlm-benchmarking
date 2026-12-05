"""DeepInfraClient with a fake OpenAI client: no network, no key needed."""

from types import SimpleNamespace

import pytest

from labbench.eval.adapters.deepinfra import DeepInfraClient

CFG = {
    "provider": {"base_url": "http://unused.invalid", "api_key_env": "LABBENCH_TEST_KEY"},
    "models": [{"id": "m", "price_in_per_m": 1.0, "price_out_per_m": 10.0}],
    "generation": {"max_retries": 2},
}
MESSAGES = [{"role": "user", "content": "q"}]


def _reply(text: str, estimated_cost: float | None = None):
    usage = SimpleNamespace(prompt_tokens=100, completion_tokens=5)
    if estimated_cost is not None:
        usage.estimated_cost = estimated_cost
    choice = SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")
    return SimpleNamespace(choices=[choice], usage=usage)


@pytest.fixture
def client(monkeypatch, tmp_path):
    """A client whose API returns the queued replies in order; `.calls` counts requests."""
    monkeypatch.setenv("LABBENCH_TEST_KEY", "x")
    c = DeepInfraClient(CFG, cache_dir=tmp_path / "cache")
    c.queue, c.calls = [], 0

    def create(**_):
        c.calls += 1
        return c.queue.pop(0)

    c.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return c


def test_answer_is_cached(client):
    client.queue = [_reply('{"flag": "H"}')]
    first = client.chat("m", MESSAGES)
    second = client.chat("m", MESSAGES)
    assert (first["cached"], second["cached"], client.calls) == (False, True, 1)
    assert first["finish_reason"] == "stop"
    assert first["cost_usd"] == pytest.approx((100 * 1.0 + 5 * 10.0) / 1e6)


def test_empty_reply_is_retried_and_all_attempts_are_billed(client):
    client.queue = [_reply(""), _reply('{"flag": "H"}')]
    out = client.chat("m", MESSAGES)
    assert (out["text"], client.calls) == ('{"flag": "H"}', 2)
    assert out["cost_usd"] == pytest.approx(2 * 150 / 1e6)


def test_persistent_empty_reply_is_not_cached(client):
    client.queue = [_reply("")] * 3 + [_reply('{"flag": "L"}')]
    assert client.chat("m", MESSAGES)["text"] == ""  # 1 try + 2 retries, all empty
    assert client.chat("m", MESSAGES)["text"] == '{"flag": "L"}'  # asked again, not replayed
    assert client.calls == 4


def test_provider_cost_preferred_over_price_table(client):
    client.queue = [_reply('{"flag": "H"}', estimated_cost=0.123)]
    assert client.chat("m", MESSAGES)["cost_usd"] == 0.123

from app.services.metrics import estimate_tokens, estimate_cost


def test_token_estimator_handles_cjk_and_ascii(monkeypatch):
    assert estimate_tokens("\u4f60\u597d") >= 2
    assert estimate_tokens("hello world") >= 2
    monkeypatch.setenv("LLM_INPUT_PRICE_PER_1M", "1")
    monkeypatch.setenv("LLM_OUTPUT_PRICE_PER_1M", "2")
    assert estimate_cost(1_000_000, 1_000_000) == 3

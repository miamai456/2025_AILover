from app.services.llm import resolve_model


def test_deepseek_model_aliases():
    assert resolve_model("deepseek", "flash") == "deepseek-v4-flash"
    assert resolve_model("deepseek", "pro") == "deepseek-v4-pro"
    assert resolve_model("deepseek", "deepseek-v4-flash") == "deepseek-v4-flash"

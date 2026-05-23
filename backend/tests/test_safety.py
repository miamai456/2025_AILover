from app.services.safety import assess_chat_text


def test_empty_message_blocked():
    result = assess_chat_text("   ")
    assert not result.allowed
    assert result.category == "empty"

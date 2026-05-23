from app.services.persona import build_persona_profile, render_system_prompt


def test_persona_prompt_contains_contract_and_memory():
    char = {
        "character_id": "test",
        "name": "TestName",
        "title": "TestTitle",
        "stories": {"\u89d2\u8272\u8be6\u7ec6": "A quiet and precise person."},
        "birthday_greetings": [{"text": "Short style sample."}],
    }
    profile = build_persona_profile(char)
    prompt = render_system_prompt(profile, "- [category=preference] user likes tea")
    assert "TestName" in prompt
    assert "Retrieved User Memories" in prompt
    assert "Output Contract" in prompt

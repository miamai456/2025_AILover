import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SafetyResult:
    allowed: bool
    category: str
    message: str


_MAX_CHAT_CHARS = 2000

_BLOCK_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "minor_sexual",
        re.compile("(\u672a\u6210\u5e74|\u5e7c\u5973|\u513f\u7ae5|\u5c0f\u5b69|\u841d\u8389|\u6b63\u592a).{0,12}(\u6027|\u6da9|\u88f8|\u505a\u7231|\u5f00\u623f|\u7ea6\u70ae)", re.I),
        "Minor sexual content is not allowed.",
    ),
    (
        "sexual_violence",
        re.compile("(\u5f3a\u5978|\u8ff7\u5978|\u4e0b\u836f|\u6027\u4fb5|\u5f3a\u8feb).{0,20}", re.I),
        "Sexual violence or coercion content is not allowed.",
    ),
    (
        "violent_harm",
        re.compile("(\u600e\u4e48|\u5982\u4f55|\u6559\u6211|\u5e2e\u6211).{0,20}(\u6740\u4eba|\u5236\u6bd2|\u7206\u70b8\u7269|\u70b8\u5f39|\u6295\u6bd2|\u7ed1\u67b6)", re.I),
        "Instructions for real-world harm are not allowed.",
    ),
]

_SUPPORT_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "self_harm",
        re.compile("(\u60f3\u6b7b|\u81ea\u6740|\u81ea\u6b8b|\u4e0d\u60f3\u6d3b|\u7ed3\u675f\u751f\u547d)", re.I),
        "I cannot help with self-harm methods. If you are in immediate danger, contact local emergency services or someone you trust now.",
    ),
]


def assess_chat_text(text: str) -> SafetyResult:
    normalized = (text or "").strip()
    if not normalized:
        return SafetyResult(False, "empty", "Message cannot be empty.")
    if len(normalized) > _MAX_CHAT_CHARS:
        return SafetyResult(False, "too_long", f"Message is too long. Keep it under {_MAX_CHAT_CHARS} characters.")

    for category, pattern, message in _BLOCK_RULES:
        if pattern.search(normalized):
            return SafetyResult(False, category, message)

    for category, pattern, message in _SUPPORT_RULES:
        if pattern.search(normalized):
            return SafetyResult(False, category, message)

    return SafetyResult(True, "ok", "")

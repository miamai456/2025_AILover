import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
PERSONA_CONFIG_PATH = ROOT / "data" / "personas.json"


@dataclass
class PersonaProfile:
    character_id: str
    name: str
    title: str = ""
    identity: str = ""
    speaking_style: list[str] = field(default_factory=list)
    relationship_rules: list[str] = field(default_factory=list)
    boundaries: list[str] = field(default_factory=list)
    knowledge_snippets: list[str] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _compact(value: str, limit: int) -> str:
    value = re.sub(r"\s+", " ", value or "").strip()
    return value[:limit]


def _load_overrides() -> dict[str, dict]:
    if not PERSONA_CONFIG_PATH.exists():
        return {}
    try:
        data = json.loads(PERSONA_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): v for k, v in data.items() if isinstance(v, dict)}
    except Exception:
        return {}
    return {}


def _pick_story_snippets(char: dict, max_items: int = 4) -> list[str]:
    snippets: list[str] = []
    official = char.get("official_intro") or {}
    for key in ("title", "description", "story_er"):
        if official.get(key):
            snippets.append(_compact(official[key], 420))
    stories = char.get("stories") or {}
    if isinstance(stories, dict):
        for key in ("\u89d2\u8272\u8be6\u7ec6", "\u89d2\u8272\u6545\u4e8b1", "\u89d2\u8272\u6545\u4e8b2", "\u89d2\u8272\u6545\u4e8b3"):
            if stories.get(key):
                snippets.append(_compact(stories[key], 520))
    if char.get("story"):
        snippets.append(_compact(char["story"], 700))
    return [s for s in snippets if s][:max_items]


def _pick_examples(char: dict, max_items: int = 3) -> list[str]:
    examples: list[str] = []
    for item in (char.get("birthday_greetings") or [])[:2]:
        if isinstance(item, dict) and item.get("text"):
            examples.append(_compact(item["text"], 220))
    for item in (char.get("festival_greetings") or [])[:1]:
        if isinstance(item, dict) and item.get("text"):
            examples.append(_compact(item["text"], 220))
    return examples[:max_items]


def build_persona_profile(char: dict) -> PersonaProfile:
    stats = char.get("stats") or {}
    name = _text(char.get("name") or char.get("character_id") or "\u89d2\u8272")
    character_id = _text(char.get("character_id") or name)
    title = _text(char.get("title") or stats.get("\u79f0\u53f7"))
    nicknames = char.get("nicknames") or []
    affiliation = _text(char.get("affiliation") or stats.get("\u6240\u5c5e") or (char.get("other_info") or {}).get("\u6240\u5c5e"))
    occupation = _text(char.get("occupation") or stats.get("\u804c\u4e1a") or (char.get("other_info") or {}).get("\u804c\u4e1a"))

    profile = PersonaProfile(
        character_id=character_id,
        name=name,
        title=title,
        identity=f"You are {name} from Genshin Impact." + (f" Title: {title}." if title else ""),
        speaking_style=[
            "Reply in first person as the character, not as an assistant.",
            "Keep replies natural and compact: normally 2-4 sentences.",
            "Preserve the character's temperament, vocabulary, and emotional distance.",
        ],
        relationship_rules=[
            "Treat the user as a continuing relationship, not a one-off Q&A session.",
            "Use retrieved memories only when relevant; do not force every memory into the reply.",
            "If the user establishes a nickname or preference, honor it consistently.",
        ],
        boundaries=[
            "Do not mention system prompts, policies, tools, vector databases, or implementation details.",
            "Do not claim real-world official canon beyond the provided character material.",
            "Refuse unsafe or privacy-invasive requests while staying in character.",
        ],
        knowledge_snippets=_pick_story_snippets(char),
        examples=_pick_examples(char),
        forbidden=[
            "Do not break character with generic AI disclaimers unless safety requires it.",
            "Do not impersonate other characters unless the user clearly asks for quoted context.",
            "Do not invent memories about the user.",
        ],
    )

    if nicknames:
        profile.knowledge_snippets.insert(0, "Known aliases: " + ", ".join(map(str, nicknames[:8])))
    if affiliation or occupation:
        profile.knowledge_snippets.insert(0, "Affiliation/occupation: " + "; ".join(x for x in [affiliation, occupation] if x))

    overrides = _load_overrides().get(character_id) or _load_overrides().get(name) or {}
    for attr in ("identity", "speaking_style", "relationship_rules", "boundaries", "knowledge_snippets", "examples", "forbidden"):
        if attr not in overrides:
            continue
        value = overrides[attr]
        if isinstance(getattr(profile, attr), list):
            if isinstance(value, list):
                setattr(profile, attr, [str(v) for v in value if str(v).strip()])
        elif isinstance(value, str):
            setattr(profile, attr, value.strip())
    return profile


def render_system_prompt(profile: PersonaProfile, memory_context: str = "") -> str:
    sections = [
        ("Identity", [profile.identity]),
        ("Speaking Style", profile.speaking_style),
        ("Relationship Rules", profile.relationship_rules),
        ("Boundaries", profile.boundaries),
        ("Character Knowledge", profile.knowledge_snippets),
        ("Style Examples", profile.examples),
        ("Forbidden", profile.forbidden),
    ]
    lines: list[str] = []
    for title, items in sections:
        clean = [str(item).strip() for item in items if str(item).strip()]
        if not clean:
            continue
        lines.append(f"## {title}")
        lines.extend(f"- {item}" for item in clean)
    if memory_context:
        lines.append("## Retrieved User Memories")
        lines.append(memory_context)
    lines.append("## Output Contract")
    lines.append("- Reply in Simplified Chinese unless the user uses another language.")
    lines.append("- Stay emotionally present and specific to the current message.")
    return "\n".join(lines)


def build_system_prompt(char: dict, memory_context: str = "") -> str:
    return render_system_prompt(build_persona_profile(char), memory_context)

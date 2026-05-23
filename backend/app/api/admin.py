import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models.base import get_db
from ..models.user import User
from ..models.conversation import Conversation, Message
from ..services.llm import active_model_config
from ..services.metrics import snapshot_metrics
from ..services.persona import PERSONA_CONFIG_PATH, build_persona_profile, render_system_prompt
from ..services.memory import list_memories
from .auth import require_admin
from .characters import load_characters

router = APIRouter()
ROOT = Path(__file__).resolve().parents[3]


class PersonaOverrideRequest(BaseModel):
    identity: str | None = None
    speaking_style: list[str] | None = None
    relationship_rules: list[str] | None = None
    boundaries: list[str] | None = None
    knowledge_snippets: list[str] | None = None
    examples: list[str] | None = None
    forbidden: list[str] | None = None


def _load_persona_overrides() -> dict[str, dict[str, Any]]:
    if not PERSONA_CONFIG_PATH.exists():
        return {}
    try:
        data = json.loads(PERSONA_CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_persona_overrides(data: dict[str, dict[str, Any]]) -> None:
    PERSONA_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    PERSONA_CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _characters_by_id() -> dict[str, dict]:
    return {c.get("character_id"): c for c in load_characters() if c.get("character_id")}


@router.get("/admin/me")
def admin_me(admin: User = Depends(require_admin)):
    return {"username": admin.username, "is_admin": True}


@router.get("/admin/overview")
def admin_overview(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return {
        "users": db.query(User).count(),
        "conversations": db.query(Conversation).count(),
        "messages": db.query(Message).count(),
        "characters": len(load_characters()),
        "model": active_model_config(),
        "metrics": snapshot_metrics(),
    }


@router.get("/admin/users")
def admin_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = (
        db.query(
            User.id,
            User.username,
            User.created_at,
            func.count(func.distinct(Conversation.id)).label("conversation_count"),
            func.count(Message.id).label("message_count"),
        )
        .outerjoin(Conversation, Conversation.user_id == User.id)
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .group_by(User.id, User.username, User.created_at)
        .order_by(User.created_at.desc())
        .all()
    )
    return [
        {
            "id": row.id,
            "username": row.username,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "conversation_count": int(row.conversation_count or 0),
            "message_count": int(row.message_count or 0),
        }
        for row in rows
    ]


@router.get("/admin/conversations")
def admin_conversations(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    limit: int = Query(30, ge=1, le=200),
):
    chars = _characters_by_id()
    rows = (
        db.query(Conversation, User.username)
        .join(User, User.id == Conversation.user_id)
        .order_by(Conversation.created_at.desc())
        .limit(limit)
        .all()
    )
    result = []
    for conv, username in rows:
        messages = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at.desc()).limit(6).all()
        result.append({
            "conversation_id": conv.id,
            "username": username,
            "character_id": conv.character_id,
            "character_name": (chars.get(conv.character_id) or {}).get("name") or conv.character_id,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "recent_messages": [
                {"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat() if m.created_at else None}
                for m in reversed(messages)
            ],
        })
    return result


@router.get("/admin/characters/{character_id}/persona")
def admin_character_persona(character_id: str, admin: User = Depends(require_admin)):
    char = _characters_by_id().get(character_id)
    if not char:
        raise HTTPException(404, "Character not found")
    overrides = _load_persona_overrides()
    profile = build_persona_profile(char)
    return {
        "character_id": character_id,
        "character_name": char.get("name") or character_id,
        "override": overrides.get(character_id, {}),
        "profile": profile.__dict__,
        "prompt_preview": render_system_prompt(profile, ""),
    }


@router.put("/admin/characters/{character_id}/persona")
def admin_save_character_persona(character_id: str, req: PersonaOverrideRequest, admin: User = Depends(require_admin)):
    if character_id not in _characters_by_id():
        raise HTTPException(404, "Character not found")
    payload = {key: value for key, value in req.model_dump().items() if value not in (None, [], "")}
    overrides = _load_persona_overrides()
    if payload:
        overrides[character_id] = payload
    else:
        overrides.pop(character_id, None)
    _save_persona_overrides(overrides)
    return {"saved": True, "character_id": character_id, "override": overrides.get(character_id, {})}


@router.delete("/admin/characters/{character_id}/persona")
def admin_delete_character_persona(character_id: str, admin: User = Depends(require_admin)):
    overrides = _load_persona_overrides()
    existed = character_id in overrides
    overrides.pop(character_id, None)
    _save_persona_overrides(overrides)
    return {"deleted": existed}


@router.get("/admin/users/{user_id}/memories/{character_id}")
def admin_user_memories(user_id: int, character_id: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if not db.query(User).filter(User.id == user_id).first():
        raise HTTPException(404, "User not found")
    return list_memories(user_id, character_id, include_expired=True)

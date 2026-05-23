from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks, Request
from fastapi.responses import StreamingResponse, Response
import json
import time
import uuid
import os
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..models.base import get_db
from ..models.user import User
from ..models.conversation import Conversation, Message
from ..services.llm import build_system_prompt, chat_stream
from ..services.rate_limit import check_rate_limit
from ..services.memory import (
    search_memory,
    extract_and_save_memory,
    list_memories,
    update_memory,
    delete_memory,
    delete_character_memories,
    delete_user_memory_collections,
)
from ..services.safety import assess_chat_text
from ..services.observability import log_event
from ..services.metrics import record_chat_metrics, record_chat_error, snapshot_metrics, prometheus_text
from .characters import load_characters
from .auth import require_user

router = APIRouter()


class ChatRequest(BaseModel):
    character_id: str
    content: str


class MemoryUpdateRequest(BaseModel):
    text: str
    category: str = "other"
    weight: float = 0.5
    ttl_days: int | None = None


def _sse(event: str, payload: dict | str) -> str:
    data = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return f"event: {event}\ndata: {data}\n\n"


def _find_character(character_id: str) -> dict | None:
    chars = load_characters()
    return next((c for c in chars if c.get("character_id") == character_id), None)


@router.post("/chat")
def post_chat(
    req: ChatRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    request_id = str(uuid.uuid4())
    if not check_rate_limit(f"chat:{user.id}"):
        log_event("chat.rate_limited", request_id=request_id, user_id=user.id)
        raise HTTPException(429, "Too many requests. Please try again later.")

    character_id = req.character_id
    content = (req.content or "").strip()
    safety = assess_chat_text(content)
    if not safety.allowed:
        log_event("chat.safety_block", request_id=request_id, user_id=user.id, category=safety.category)
        raise HTTPException(400, {"code": safety.category, "message": safety.message, "request_id": request_id})
    if not character_id:
        raise HTTPException(400, "Missing character_id")

    char = _find_character(character_id)
    if not char:
        raise HTTPException(404, "Character not found")

    conv = db.query(Conversation).filter(
        Conversation.user_id == user.id,
        Conversation.character_id == character_id,
    ).first()
    if not conv:
        conv = Conversation(user_id=user.id, character_id=character_id)
        db.add(conv)
        db.commit()
        db.refresh(conv)

    history = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at).limit(40).all()
    messages = [{"role": m.role, "content": m.content} for m in history]
    messages.append({"role": "user", "content": content})

    user_msg = Message(conversation_id=conv.id, role="user", content=content)
    db.add(user_msg)
    db.commit()

    related_memories = search_memory(user.id, character_id, content, top_k=3)
    system_prompt = build_system_prompt(char, related_memories)
    log_event("chat.start", request_id=request_id, user_id=user.id, character_id=character_id, has_memories=bool(related_memories), prompt_chars=len(system_prompt))

    timeout_seconds = int(os.getenv("LLM_STREAM_TIMEOUT_SECONDS", "90"))
    heartbeat_seconds = int(os.getenv("SSE_HEARTBEAT_SECONDS", "15"))

    def generate():
        reply_parts = []
        started = time.monotonic()
        last_send = started
        yield _sse("meta", {"request_id": request_id, "character_id": character_id})
        try:
            for chunk in chat_stream(messages, system_prompt):
                now = time.monotonic()
                if now - started > timeout_seconds:
                    yield _sse("error", {"code": "llm_timeout", "message": "Model response timed out. Please retry.", "request_id": request_id})
                    break
                if now - last_send >= heartbeat_seconds:
                    yield _sse("heartbeat", {"request_id": request_id})
                    last_send = now
                if chunk:
                    reply_parts.append(chunk)
                    yield _sse("chunk", {"chunk": chunk, "request_id": request_id})
                    last_send = time.monotonic()
        except Exception as e:
            record_chat_error()
            log_event("chat.error", request_id=request_id, user_id=user.id, character_id=character_id, error=str(e))
            yield _sse("error", {"code": "llm_error", "message": str(e), "request_id": request_id})

        reply = "".join(reply_parts).strip()
        if reply:
            duration_ms = round((time.monotonic() - started) * 1000, 2)
            metric_event = record_chat_metrics(request_id, character_id, content, system_prompt, reply, duration_ms)
            log_event("chat.complete", request_id=request_id, user_id=user.id, character_id=character_id, duration_ms=duration_ms, reply_chars=len(reply), input_tokens_est=metric_event["input_tokens_est"], output_tokens_est=metric_event["output_tokens_est"], cost_est=metric_event["cost_est"])
            asst_msg = Message(conversation_id=conv.id, role="assistant", content=reply)
            db.add(asst_msg)
            db.commit()
            background_tasks.add_task(extract_and_save_memory, user.id, character_id, content, reply)
        yield _sse("done", {"request_id": request_id})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"X-Request-ID": request_id, "Cache-Control": "no-cache"},
    )


@router.get("/metrics")
def get_metrics(user: User = Depends(require_user)):
    return snapshot_metrics()


@router.get("/metrics/prometheus")
def get_prometheus_metrics(user: User = Depends(require_user)):
    return Response(prometheus_text(), media_type="text/plain; version=0.0.4")


@router.get("/conversations")
def list_conversations(user: User = Depends(require_user), db: Session = Depends(get_db)):
    convs = db.query(Conversation).filter(Conversation.user_id == user.id).order_by(Conversation.created_at.desc()).all()
    chars = {c.get("character_id"): c for c in load_characters()}
    result = []
    for conv in convs:
        last = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at.desc()).first()
        char = chars.get(conv.character_id) or {}
        result.append({
            "character_id": conv.character_id,
            "character_name": char.get("name") or conv.character_id,
            "last_message": last.content if last else "",
            "last_role": last.role if last else "",
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
        })
    return result


@router.get("/conversations/{character_id}/messages")
def get_messages(character_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(
        Conversation.user_id == user.id,
        Conversation.character_id == character_id,
    ).first()
    if not conv:
        return []
    msgs = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at).all()
    return [{"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat() if m.created_at else None} for m in msgs]


@router.delete("/conversations/{character_id}")
def delete_conversation(character_id: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(
        Conversation.user_id == user.id,
        Conversation.character_id == character_id,
    ).first()
    if not conv:
        return {"deleted_messages": 0, "deleted_memories": 0}
    deleted_messages = db.query(Message).filter(Message.conversation_id == conv.id).delete(synchronize_session=False)
    db.delete(conv)
    db.commit()
    deleted_memories = delete_character_memories(user.id, character_id)
    return {"deleted_messages": deleted_messages, "deleted_memories": deleted_memories}


@router.get("/memories/{character_id}")
def get_memories(character_id: str, user: User = Depends(require_user)):
    if not _find_character(character_id):
        raise HTTPException(404, "Character not found")
    return list_memories(user.id, character_id)


@router.patch("/memories/{character_id}/{memory_id}")
def edit_memory(character_id: str, memory_id: str, req: MemoryUpdateRequest, user: User = Depends(require_user)):
    ok = update_memory(user.id, character_id, memory_id, req.text, req.category, req.weight, req.ttl_days)
    if not ok:
        raise HTTPException(404, "Memory not found or invalid")
    return {"updated": True}


@router.delete("/memories/{character_id}/{memory_id}")
def remove_memory(character_id: str, memory_id: str, user: User = Depends(require_user)):
    ok = delete_memory(user.id, character_id, memory_id)
    if not ok:
        raise HTTPException(500, "Failed to delete memory")
    return {"deleted": True}


@router.delete("/memories/{character_id}")
def remove_character_memories(character_id: str, user: User = Depends(require_user)):
    return {"deleted": delete_character_memories(user.id, character_id)}


@router.get("/privacy/export")
def export_user_data(user: User = Depends(require_user), db: Session = Depends(get_db)):
    convs = db.query(Conversation).filter(Conversation.user_id == user.id).order_by(Conversation.created_at).all()
    conversations = []
    for conv in convs:
        msgs = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at).all()
        conversations.append({
            "character_id": conv.character_id,
            "created_at": conv.created_at.isoformat() if conv.created_at else None,
            "messages": [
                {"id": m.id, "role": m.role, "content": m.content, "created_at": m.created_at.isoformat() if m.created_at else None}
                for m in msgs
            ],
            "memories": list_memories(user.id, conv.character_id),
        })
    return {"user": {"id": user.id, "username": user.username}, "conversations": conversations}


@router.delete("/privacy/account")
def delete_account(user: User = Depends(require_user), db: Session = Depends(get_db)):
    user_id = user.id
    convs = db.query(Conversation).filter(Conversation.user_id == user_id).all()
    conv_ids = [conv.id for conv in convs]
    deleted_messages = 0
    if conv_ids:
        deleted_messages = db.query(Message).filter(Message.conversation_id.in_(conv_ids)).delete(synchronize_session=False)
    deleted_conversations = db.query(Conversation).filter(Conversation.user_id == user_id).delete(synchronize_session=False)
    db.delete(user)
    db.commit()
    deleted_memory_collections = delete_user_memory_collections(user_id)
    return {
        "deleted": True,
        "deleted_messages": deleted_messages,
        "deleted_conversations": deleted_conversations,
        "deleted_memory_collections": deleted_memory_collections,
    }

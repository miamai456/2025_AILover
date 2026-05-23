import hashlib
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, List

import chromadb
import dashscope
from chromadb.api.types import EmbeddingFunction

MEMORY_TTL_DAYS = int(os.getenv("MEMORY_TTL_DAYS", "365"))
MEMORY_DEDUPE_WINDOW_DAYS = int(os.getenv("MEMORY_DEDUPE_WINDOW_DAYS", "30"))
MEMORY_MAX_TEXT_CHARS = int(os.getenv("MEMORY_MAX_TEXT_CHARS", "500"))
CHROMA_DATA_PATH = os.path.join(os.path.dirname(__file__), "../../../data/chroma")
os.makedirs(CHROMA_DATA_PATH, exist_ok=True)


class DashScopeEmbeddingFunction(EmbeddingFunction):
    def __call__(self, input: List[str]) -> List[List[float]]:
        dashscope.api_key = os.getenv("DASHSCOPE_API_KEY", "")
        resp = dashscope.TextEmbedding.call(
            model=dashscope.TextEmbedding.Models.text_embedding_v2,
            input=input,
        )
        if resp.status_code == 200:
            return [emb["embedding"] for emb in resp.output["embeddings"]]
        print(f"Embedding failed: {resp}")
        return [[0.0] * 1536 for _ in input]


chroma_client = chromadb.PersistentClient(path=CHROMA_DATA_PATH)
embedding_func = DashScopeEmbeddingFunction()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _timestamp(value: str | None) -> float:
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _safe_category(value: str) -> str:
    allowed = {"preference", "profile", "relationship", "event", "boundary", "emotion", "todo", "other"}
    value = (value or "other").strip().lower()
    return value if value in allowed else "other"


def _safe_weight(value: Any) -> float:
    try:
        weight = float(value)
    except Exception:
        weight = 0.5
    return max(0.0, min(1.0, weight))


def _memory_hash(text: str, category: str) -> str:
    normalized = " ".join((text or "").lower().split())
    return hashlib.sha256(f"{category}:{normalized}".encode("utf-8")).hexdigest()[:24]


def get_memory_collection(user_id: int, character_id: str):
    safe_char_id = hashlib.md5(character_id.encode("utf-8")).hexdigest()
    collection_name = f"memory_{user_id}_{safe_char_id}"
    return chroma_client.get_or_create_collection(
        name=collection_name,
        embedding_function=embedding_func,
        metadata={"user_id": str(user_id), "character_id_hash": safe_char_id},
    )


def _active(metadata: dict) -> bool:
    expires_at = metadata.get("expires_at")
    return not expires_at or _timestamp(expires_at) > time.time()


def _format_memory(doc: str, meta: dict, distance: float | None = None) -> str:
    category = meta.get("category", "other")
    weight = float(meta.get("weight", 0.5) or 0.5)
    reason = f"category={category}, weight={weight:.2f}"
    if distance is not None:
        reason += f", distance={distance:.3f}"
    return f"- [{reason}] {doc}"


def search_memory(user_id: int, character_id: str, query: str, top_k: int = 3) -> str:
    try:
        collection = get_memory_collection(user_id, character_id)
        count = collection.count()
        if count == 0:
            return ""
        results = collection.query(
            query_texts=[query],
            n_results=min(max(top_k * 3, top_k), count),
            include=["documents", "metadatas", "distances"],
        )
        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]
        ranked = []
        for doc, meta, distance in zip(docs, metas, distances):
            meta = meta or {}
            if not _active(meta):
                continue
            weight = float(meta.get("weight", 0.5) or 0.5)
            score = (1.0 - float(distance or 0.0)) + weight * 0.35
            ranked.append((score, doc, meta, distance))
        ranked.sort(key=lambda item: item[0], reverse=True)
        selected = ranked[:top_k]
        if not selected:
            return ""
        _touch_memories(collection, [item[2].get("id") for item in selected if item[2].get("id")])
        return "\n".join(_format_memory(doc, meta, distance) for _, doc, meta, distance in selected)
    except Exception as e:
        print(f"Search memory error: {e}")
        return ""


def _touch_memories(collection, ids: list[str]) -> None:
    if not ids:
        return
    try:
        data = collection.get(ids=ids, include=["metadatas", "documents"])
        metadatas = []
        for meta in data.get("metadatas") or []:
            meta = dict(meta or {})
            meta["hit_count"] = int(meta.get("hit_count", 0) or 0) + 1
            meta["last_accessed_at"] = _iso(_now())
            metadatas.append(meta)
        if data.get("ids"):
            collection.update(ids=data["ids"], metadatas=metadatas)
    except Exception as e:
        print(f"Touch memory error: {e}")


def add_memory(
    user_id: int,
    character_id: str,
    memory_text: str,
    category: str = "other",
    weight: float = 0.5,
    ttl_days: int | None = None,
    source: str = "chat_extraction",
) -> str | None:
    memory_text = " ".join((memory_text or "").split())[:MEMORY_MAX_TEXT_CHARS]
    if not memory_text:
        return None
    category = _safe_category(category)
    weight = _safe_weight(weight)
    now = _now()
    ttl = MEMORY_TTL_DAYS if ttl_days is None else ttl_days
    expires_at = _iso(now + timedelta(days=max(1, ttl))) if ttl > 0 else ""
    content_hash = _memory_hash(memory_text, category)
    doc_id = str(uuid.uuid4())
    metadata = {
        "id": doc_id,
        "category": category,
        "weight": weight,
        "source": source,
        "content_hash": content_hash,
        "created_at": _iso(now),
        "updated_at": _iso(now),
        "last_accessed_at": "",
        "expires_at": expires_at,
        "hit_count": 0,
    }
    try:
        collection = get_memory_collection(user_id, character_id)
        existing = collection.get(where={"content_hash": content_hash}, include=["metadatas"])
        if existing.get("ids"):
            existing_id = existing["ids"][0]
            existing_meta = dict((existing.get("metadatas") or [{}])[0] or {})
            created_at = _timestamp(existing_meta.get("created_at"))
            if created_at and time.time() - created_at < MEMORY_DEDUPE_WINDOW_DAYS * 86400:
                existing_meta["weight"] = max(float(existing_meta.get("weight", 0.5) or 0.5), weight)
                existing_meta["updated_at"] = _iso(now)
                collection.update(ids=[existing_id], metadatas=[existing_meta])
                return existing_id
        collection.add(documents=[memory_text], ids=[doc_id], metadatas=[metadata])
        return doc_id
    except Exception as e:
        print(f"Add memory error: {e}")
        return None


def list_memories(user_id: int, character_id: str, include_expired: bool = False) -> list[dict]:
    try:
        collection = get_memory_collection(user_id, character_id)
        data = collection.get(include=["documents", "metadatas"])
        ids = data.get("ids") or []
        docs = data.get("documents") or []
        metas = data.get("metadatas") or []
        items = []
        for idx, memory_id in enumerate(ids):
            meta = dict(metas[idx] or {}) if idx < len(metas) else {}
            if not include_expired and not _active(meta):
                continue
            items.append({
                "id": memory_id,
                "text": docs[idx] if idx < len(docs) else "",
                "category": meta.get("category", "other"),
                "weight": float(meta.get("weight", 0.5) or 0.5),
                "source": meta.get("source", ""),
                "created_at": meta.get("created_at", ""),
                "updated_at": meta.get("updated_at", ""),
                "expires_at": meta.get("expires_at", ""),
                "hit_count": int(meta.get("hit_count", 0) or 0),
            })
        return sorted(items, key=lambda item: (item["weight"], item["created_at"]), reverse=True)
    except Exception as e:
        print(f"List memory error: {e}")
        return []


def update_memory(user_id: int, character_id: str, memory_id: str, text: str, category: str, weight: float, ttl_days: int | None = None) -> bool:
    text = " ".join((text or "").split())[:MEMORY_MAX_TEXT_CHARS]
    if not text:
        return False
    try:
        collection = get_memory_collection(user_id, character_id)
        current = collection.get(ids=[memory_id], include=["metadatas"])
        if not current.get("ids"):
            return False
        meta = dict((current.get("metadatas") or [{}])[0] or {})
        meta.update({
            "id": memory_id,
            "category": _safe_category(category),
            "weight": _safe_weight(weight),
            "content_hash": _memory_hash(text, _safe_category(category)),
            "updated_at": _iso(_now()),
            "source": meta.get("source") or "manual_edit",
        })
        if ttl_days is not None:
            meta["expires_at"] = _iso(_now() + timedelta(days=max(1, ttl_days))) if ttl_days > 0 else ""
        collection.update(ids=[memory_id], documents=[text], metadatas=[meta])
        return True
    except Exception as e:
        print(f"Update memory error: {e}")
        return False


def delete_memory(user_id: int, character_id: str, memory_id: str) -> bool:
    try:
        collection = get_memory_collection(user_id, character_id)
        collection.delete(ids=[memory_id])
        return True
    except Exception as e:
        print(f"Delete memory error: {e}")
        return False


def delete_character_memories(user_id: int, character_id: str) -> int:
    try:
        collection = get_memory_collection(user_id, character_id)
        ids = collection.get().get("ids") or []
        if ids:
            collection.delete(ids=ids)
        return len(ids)
    except Exception as e:
        print(f"Delete character memories error: {e}")
        return 0


def delete_user_memory_collections(user_id: int) -> int:
    prefix = f"memory_{user_id}_"
    deleted = 0
    try:
        for collection in chroma_client.list_collections():
            name = getattr(collection, "name", collection)
            if isinstance(name, str) and name.startswith(prefix):
                chroma_client.delete_collection(name)
                deleted += 1
    except Exception as e:
        print(f"Delete user memory collections error: {e}")
    return deleted


def _parse_memory_payload(text: str) -> list[dict]:
    text = (text or "").strip()
    if not text or text.lower() in {"none", "no", "null"} or text == "?":
        return []
    try:
        payload = json.loads(text)
        if isinstance(payload, dict):
            payload = payload.get("memories") or []
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
    except Exception:
        pass
    return [{"text": text, "category": "other", "weight": 0.5}]


def extract_and_save_memory(user_id: int, character_id: str, last_user_msg: str, last_ai_reply: str):
    api_key = os.getenv("DASHSCOPE_API_KEY", "")
    if not api_key:
        return
    dashscope.api_key = api_key
    prompt = f"""
Extract durable user memories from one chat turn. Return strict JSON only:
{{"memories":[{{"text":"third-person memory", "category":"preference|profile|relationship|event|boundary|emotion|todo|other", "weight":0.0-1.0, "ttl_days":1-3650}}]}}
Rules:
- Return {{"memories":[]}} for casual chatter or facts about the character, not the user.
- Prefer stable preferences, relationship agreements, personal profile facts, boundaries, recurring emotional signals, and explicit future todos.
- Do not store sensitive secrets, credentials, exact addresses, or unsafe content.
User: {last_user_msg}
Assistant: {last_ai_reply}
"""
    try:
        resp = dashscope.Generation.call(
            model=os.getenv("LLM_MODEL", "qwen-plus"),
            messages=[{"role": "user", "content": prompt}],
            result_format="message",
        )
        if resp.status_code != 200:
            return
        content = resp.output["choices"][0]["message"]["content"].strip()
        for item in _parse_memory_payload(content):
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            add_memory(
                user_id=user_id,
                character_id=character_id,
                memory_text=text,
                category=str(item.get("category") or "other"),
                weight=_safe_weight(item.get("weight", 0.5)),
                ttl_days=int(item.get("ttl_days", MEMORY_TTL_DAYS) or MEMORY_TTL_DAYS),
            )
    except Exception as e:
        print(f"Extract memory error: {e}")

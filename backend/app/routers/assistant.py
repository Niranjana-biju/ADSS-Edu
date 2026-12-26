from datetime import datetime, timezone
import json
import re
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, sessionmaker

from app.database import get_db
from app.models import (
    AssistantConversation,
    AssistantMessage,
    DocumentEmbedding,
    User,
)
from app.schemas import (
    AssistantAskRequest,
    AssistantAskResponse,
    AssistantConversationCreate,
    AssistantConversationDetail,
    AssistantConversationSummary,
    AssistantConversationUpdate,
    AssistantMessageResponse,
    AssistantSourceCitation,
    OllamaStatusResponse,
)
from app.security import require_faculty_or_hod
from app.services.ollama_client import OllamaClient
from app.services.rag_service import answer_question, reindex_all_verified, stream_answer_question

router = APIRouter(prefix="/api/assistant", tags=["AI Assistant"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _auto_title(question: str) -> str:
    cleaned = re.sub(r"\s+", " ", (question or "").strip())
    if not cleaned:
        return "New Conversation"
    if len(cleaned) <= 72:
        return cleaned
    trimmed = cleaned[:69].rsplit(" ", 1)[0].rstrip(",;:")
    return (trimmed or cleaned[:69]) + "..."


def _get_owned_conversation(
    db: Session, conversation_id: int, current_user: User
) -> AssistantConversation:
    conv = (
        db.query(AssistantConversation)
        .filter(AssistantConversation.id == conversation_id)
        .first()
    )
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    if conv.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access another user's conversation.",
        )
    return conv


def _load_recent_history(
    db: Session, conversation_id: int, max_messages: int = 6
) -> List[Dict[str, str]]:
    """Load recent turns from the SAME conversation, trimmed to keep CPU inference fast."""
    rows = (
        db.query(AssistantMessage)
        .filter(AssistantMessage.conversation_id == conversation_id)
        .order_by(AssistantMessage.created_at.desc(), AssistantMessage.id.desc())
        .limit(max_messages)
        .all()
    )
    rows.reverse()
    return [
        {"role": r.role, "content": (r.content or "")[:360]}
        for r in rows
    ]


def _serialize_message(msg: AssistantMessage) -> AssistantMessageResponse:
    refs_raw = msg.source_references or []
    refs: List[AssistantSourceCitation] = []
    for item in refs_raw:
        if isinstance(item, dict):
            try:
                refs.append(AssistantSourceCitation(**item))
            except Exception:
                continue
    return AssistantMessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        source_references=refs,
        retrieval_mode=msg.retrieval_mode,
        model_used=msg.model_used,
        cached=bool(msg.cached),
        elapsed_ms=msg.elapsed_ms,
        warning=msg.warning,
        created_at=msg.created_at,
    )


def _prepare_conversation(
    db: Session,
    current_user: User,
    question: str,
    conversation_id: Optional[int],
) -> tuple[AssistantConversation, List[Dict[str, str]], AssistantMessage]:
    """Validate ownership (or create new conversation), load prior context, and persist user message."""
    if conversation_id is not None:
        conv = _get_owned_conversation(db, conversation_id, current_user)
        history = _load_recent_history(db, conv.id, max_messages=6)
        if conv.title == "New Conversation" and not history:
            conv.title = _auto_title(question)
    else:
        conv = AssistantConversation(
            user_id=current_user.id,
            title=_auto_title(question),
        )
        db.add(conv)
        db.flush()
        history = []

    user_msg = AssistantMessage(
        conversation_id=conv.id,
        role="user",
        content=question,
        created_at=_utcnow(),
    )
    db.add(user_msg)
    conv.updated_at = _utcnow()
    db.commit()
    db.refresh(conv)
    db.refresh(user_msg)
    return conv, history, user_msg


def _sse_pack(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _parse_sse_frame(frame: str) -> tuple[str, Optional[dict]]:
    event_name = "message"
    data_str = ""
    for line in frame.split("\n"):
        if line.startswith("event:"):
            event_name = line[6:].strip()
        elif line.startswith("data:"):
            data_str += line[5:].strip()
    if not data_str:
        return event_name, None
    try:
        return event_name, json.loads(data_str)
    except json.JSONDecodeError:
        return event_name, None


@router.get("/status", response_model=OllamaStatusResponse)
async def assistant_status(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    client = OllamaClient()
    info = await client.check_status()
    chunk_count = (
        db.query(DocumentEmbedding.id)
        .filter(DocumentEmbedding.department_id == current_user.department_id)
        .count()
    )
    embedded_count = (
        db.query(DocumentEmbedding.id)
        .filter(
            DocumentEmbedding.department_id == current_user.department_id,
            DocumentEmbedding.embedding_json.isnot(None),
        )
        .count()
    )
    return OllamaStatusResponse(
        available=info["available"],
        base_url=info["base_url"],
        configured_model=info["configured_model"],
        configured_embed_model=info["configured_embed_model"],
        model_installed=info["model_installed"],
        embed_model_installed=info["embed_model_installed"],
        available_models=info["available_models"],
        pgvector_enabled=False,
        rag_backend="postgresql_json_cosine",
        indexed_chunks=chunk_count,
        embedded_chunks=embedded_count,
        message=info["message"],
    )


# --- Persistent Private Chat History Endpoints ---

@router.get("/conversations", response_model=List[AssistantConversationSummary])
def list_conversations(
    search: Optional[str] = Query(default=None, max_length=200),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    count_sq = (
        db.query(
            AssistantMessage.conversation_id,
            func.count(AssistantMessage.id).label("msg_count"),
        )
        .group_by(AssistantMessage.conversation_id)
        .subquery()
    )

    q = (
        db.query(
            AssistantConversation,
            func.coalesce(count_sq.c.msg_count, 0).label("msg_count"),
        )
        .outerjoin(count_sq, AssistantConversation.id == count_sq.c.conversation_id)
        .filter(AssistantConversation.user_id == current_user.id)
    )

    if search and search.strip():
        pat = f"%{search.strip()}%"
        msg_match_ids = (
            db.query(AssistantMessage.conversation_id)
            .join(AssistantConversation, AssistantMessage.conversation_id == AssistantConversation.id)
            .filter(
                AssistantConversation.user_id == current_user.id,
                AssistantMessage.content.ilike(pat),
            )
            .distinct()
            .subquery()
        )
        q = q.filter(
            or_(
                AssistantConversation.title.ilike(pat),
                AssistantConversation.id.in_(db.query(msg_match_ids.c.conversation_id)),
            )
        )

    rows = q.order_by(AssistantConversation.updated_at.desc(), AssistantConversation.id.desc()).all()
    return [
        AssistantConversationSummary(
            id=conv.id,
            title=conv.title,
            message_count=int(msg_count or 0),
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv, msg_count in rows
    ]


@router.post("/conversations", response_model=AssistantConversationSummary, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: AssistantConversationCreate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    title = (payload.title or "").strip() or "New Conversation"
    conv = AssistantConversation(user_id=current_user.id, title=title[:200])
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return AssistantConversationSummary(
        id=conv.id,
        title=conv.title,
        message_count=0,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("/conversations/{conversation_id}", response_model=AssistantConversationDetail)
def get_conversation(
    conversation_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    conv = _get_owned_conversation(db, conversation_id, current_user)
    msgs = (
        db.query(AssistantMessage)
        .filter(AssistantMessage.conversation_id == conv.id)
        .order_by(AssistantMessage.created_at.asc(), AssistantMessage.id.asc())
        .all()
    )
    return AssistantConversationDetail(
        id=conv.id,
        title=conv.title,
        message_count=len(msgs),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[_serialize_message(m) for m in msgs],
    )


@router.patch("/conversations/{conversation_id}", response_model=AssistantConversationSummary)
def rename_conversation(
    conversation_id: int,
    payload: AssistantConversationUpdate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    conv = _get_owned_conversation(db, conversation_id, current_user)
    conv.title = payload.title.strip()[:200]
    conv.updated_at = _utcnow()
    db.commit()
    db.refresh(conv)
    msg_count = (
        db.query(func.count(AssistantMessage.id))
        .filter(AssistantMessage.conversation_id == conv.id)
        .scalar()
    ) or 0
    return AssistantConversationSummary(
        id=conv.id,
        title=conv.title,
        message_count=int(msg_count),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    conv = _get_owned_conversation(db, conversation_id, current_user)
    db.delete(conv)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Assistant Ask & Streaming Endpoints (persists messages & sources!) ---

@router.post("/ask", response_model=AssistantAskResponse)
async def ask_assistant(
    payload: AssistantAskRequest,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    question = payload.question.strip()
    conv, history, user_msg = _prepare_conversation(db, current_user, question, payload.conversation_id)

    resp = await answer_question(
        db=db,
        department_id=current_user.department_id,
        question=question,
        thread_id=payload.thread_id,
        current_user=current_user,
        conversation_history=history,
    )

    asst_msg = AssistantMessage(
        conversation_id=conv.id,
        role="assistant",
        content=resp.answer,
        source_references=[s.model_dump() for s in resp.sources],
        retrieval_mode=resp.retrieval_mode,
        model_used=resp.model_used,
        cached=bool(resp.cached),
        elapsed_ms=resp.elapsed_ms,
        warning=resp.warning,
        created_at=_utcnow(),
    )
    db.add(asst_msg)
    conv.updated_at = _utcnow()
    db.commit()
    db.refresh(asst_msg)

    resp.conversation_id = conv.id
    resp.conversation_title = conv.title
    resp.user_message_id = user_msg.id
    resp.assistant_message_id = asst_msg.id
    return resp


@router.post("/ask/stream")
async def ask_assistant_stream(
    payload: AssistantAskRequest,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    question = payload.question.strip()
    # Validate ownership & persist user turn BEFORE starting SSE stream so 403/404 work cleanly
    conv, history, user_msg = _prepare_conversation(db, current_user, question, payload.conversation_id)
    conv_id = conv.id
    conv_title = conv.title
    user_msg_id = user_msg.id
    dept_id = current_user.department_id
    bind = db.get_bind()
    SaveSession = sessionmaker(autocommit=False, autoflush=False, bind=bind)

    async def event_wrapper():
        collected_tokens: List[str] = []
        meta_info: dict = {}
        warning_text: Optional[str] = None
        elapsed_ms: Optional[int] = None
        saved_asst_id: Optional[int] = None

        async for frame in stream_answer_question(
            db=db,
            department_id=dept_id,
            question=question,
            thread_id=payload.thread_id,
            current_user=current_user,
            conversation_history=history,
        ):
            ev_name, data = _parse_sse_frame(frame)
            if ev_name == "meta" and data is not None:
                meta_info = data
                data["conversation_id"] = conv_id
                data["conversation_title"] = conv_title
                data["user_message_id"] = user_msg_id
                yield _sse_pack("meta", data)
            elif ev_name == "token" and data is not None:
                collected_tokens.append(data.get("text", ""))
                yield frame
            elif ev_name == "error" and data is not None:
                warning_text = data.get("warning")
                elapsed_ms = data.get("elapsed_ms")
                yield frame
            elif ev_name == "done" and data is not None:
                elapsed_ms = data.get("elapsed_ms")
                full_text = "".join(collected_tokens).strip()
                if full_text:
                    save_db = SaveSession()
                    try:
                        asst_msg = AssistantMessage(
                            conversation_id=conv_id,
                            role="assistant",
                            content=full_text,
                            source_references=meta_info.get("sources") or [],
                            retrieval_mode=meta_info.get("retrieval_mode"),
                            model_used=meta_info.get("model_used"),
                            cached=bool(data.get("cached", meta_info.get("cached", False))),
                            elapsed_ms=elapsed_ms,
                            warning=warning_text,
                            created_at=_utcnow(),
                        )
                        save_db.add(asst_msg)
                        c_row = save_db.query(AssistantConversation).filter(AssistantConversation.id == conv_id).first()
                        if c_row:
                            c_row.updated_at = _utcnow()
                        save_db.commit()
                        save_db.refresh(asst_msg)
                        saved_asst_id = asst_msg.id
                    finally:
                        save_db.close()
                data["conversation_id"] = conv_id
                data["assistant_message_id"] = saved_asst_id
                yield _sse_pack("done", data)
            else:
                yield frame

        # Persist fallback text when stream ended with an error event (no 'done' event)
        if saved_asst_id is None and warning_text and collected_tokens:
            save_db = SaveSession()
            try:
                asst_msg = AssistantMessage(
                    conversation_id=conv_id,
                    role="assistant",
                    content="".join(collected_tokens).strip(),
                    source_references=meta_info.get("sources") or [],
                    retrieval_mode=meta_info.get("retrieval_mode"),
                    model_used=meta_info.get("model_used"),
                    cached=False,
                    elapsed_ms=elapsed_ms,
                    warning=warning_text,
                    created_at=_utcnow(),
                )
                save_db.add(asst_msg)
                c_row = save_db.query(AssistantConversation).filter(AssistantConversation.id == conv_id).first()
                if c_row:
                    c_row.updated_at = _utcnow()
                save_db.commit()
            finally:
                save_db.close()

    return StreamingResponse(
        event_wrapper(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/reindex")
async def trigger_reindex(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    return await reindex_all_verified(db)

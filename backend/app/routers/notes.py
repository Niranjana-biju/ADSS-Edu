from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import ActionItem, PersonalNote, User
from app.schemas import PersonalNoteCreate, PersonalNoteResponse, PersonalNoteUpdate
from app.security import require_faculty

router = APIRouter(prefix="/api/notes", tags=["Personal Notes"])


def _to_note_response(n: PersonalNote) -> PersonalNoteResponse:
    return PersonalNoteResponse(
        id=n.id,
        owner_id=n.owner_id,
        action_item_id=n.action_item_id,
        action_item_title=n.action_item.task_description[:120] if n.action_item else None,
        title=n.title,
        content=n.content,
        created_at=n.created_at,
        updated_at=n.updated_at,
    )


def _get_owned_note(note_id: int, current_user: User, db: Session) -> PersonalNote:
    note = (
        db.query(PersonalNote)
        .options(joinedload(PersonalNote.action_item))
        .filter(PersonalNote.id == note_id)
        .first()
    )
    if not note:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
    if note.owner_id != current_user.id:
        # Strict privacy: even HOD and other faculty members are blocked
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Personal notes are private to their owner.",
        )
    return note


@router.get("", response_model=List[PersonalNoteResponse])
def list_my_notes(
    action_item_id: Optional[int] = Query(default=None),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    """Return ONLY the logged-in user's private notes."""
    q = (
        db.query(PersonalNote)
        .options(joinedload(PersonalNote.action_item))
        .filter(PersonalNote.owner_id == current_user.id)
    )
    if action_item_id is not None:
        q = q.filter(PersonalNote.action_item_id == action_item_id)
    notes = q.order_by(PersonalNote.updated_at.desc()).all()
    if search:
        s = search.strip().lower()
        notes = [
            n
            for n in notes
            if s in (n.title or "").lower()
            or s in n.content.lower()
            or s in (n.action_item.task_description.lower() if n.action_item else "")
        ]
    return [_to_note_response(n) for n in notes]


@router.post("", response_model=PersonalNoteResponse, status_code=status.HTTP_201_CREATED)
def create_note(
    payload: PersonalNoteCreate,
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    if payload.action_item_id is not None:
        if not db.get(ActionItem, payload.action_item_id):
            raise HTTPException(status_code=400, detail="Linked action item does not exist.")
    note = PersonalNote(
        owner_id=current_user.id,
        action_item_id=payload.action_item_id,
        title=payload.title.strip() if payload.title else None,
        content=payload.content.strip(),
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return _to_note_response(note)


@router.get("/{note_id}", response_model=PersonalNoteResponse)
def get_note(
    note_id: int,
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    return _to_note_response(_get_owned_note(note_id, current_user, db))


@router.patch("/{note_id}", response_model=PersonalNoteResponse)
def update_note(
    note_id: int,
    payload: PersonalNoteUpdate,
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    note = _get_owned_note(note_id, current_user, db)
    if payload.title is not None:
        note.title = payload.title.strip() or None
    if payload.content is not None:
        note.content = payload.content.strip()
    db.commit()
    db.refresh(note)
    return _to_note_response(note)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(
    note_id: int,
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    note = _get_owned_note(note_id, current_user, db)
    db.delete(note)
    db.commit()

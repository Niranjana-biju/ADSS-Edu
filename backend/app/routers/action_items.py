from datetime import date, datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    ActionItem,
    ActionItemHistory,
    ActionItemStatus,
    IssuePriority,
    User,
    UserRole,
)
from app.schemas import (
    ActionItemCreate,
    ActionItemDetailResponse,
    ActionItemHistoryResponse,
    ActionItemResponse,
    ActionItemUpdate,
)
from app.security import require_faculty_or_hod

router = APIRouter(prefix="/api/action-items", tags=["Action Items"])


def _normalize_status_value(st: ActionItemStatus) -> ActionItemStatus:
    """Normalize legacy statuses cleanly to the active 4-state workflow."""
    if st in (ActionItemStatus.PENDING, ActionItemStatus.OVERDUE):
        return ActionItemStatus.NOT_STARTED
    return st


def _is_overdue(a: ActionItem, today: date) -> bool:
    return (
        a.due_date is not None
        and a.due_date < today
        and a.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
    )


def _is_assigned_to_user(a: ActionItem, user: User) -> bool:
    if a.owner_user_id is not None:
        return a.owner_user_id == user.id
    if a.owner_name:
        return a.owner_name.strip().lower() == user.full_name.strip().lower()
    return False


def _can_edit_task(a: ActionItem, user: User) -> bool:
    if user.role == UserRole.HOD:
        return True
    return _is_assigned_to_user(a, user)


def _to_response(a: ActionItem, today: date, current_user: User) -> ActionItemResponse:
    norm_status = _normalize_status_value(a.status)
    return ActionItemResponse(
        id=a.id,
        task_description=a.task_description,
        owner_name=a.owner_name,
        owner_user_id=a.owner_user_id,
        priority=a.priority or IssuePriority.MEDIUM,
        due_date=a.due_date,
        due_date_text=a.due_date_text,
        status=norm_status,
        is_overdue=_is_overdue(a, today),
        can_edit=_can_edit_task(a, current_user),
        can_reassign=current_user.role == UserRole.HOD,
        progress_notes=a.progress_notes,
        meeting_id=a.meeting_id,
        meeting_title=a.meeting.title if a.meeting else None,
        issue_id=a.issue_id,
        issue_code=a.issue.issue_code if a.issue else None,
        thread_id=a.thread_id,
        thread_title=a.thread.title if a.thread else None,
        source_reference=a.source_reference,
        completed_at=a.completed_at,
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


def _invalidate_assistant_cache() -> None:
    try:
        from app.services.rag_service import invalidate_query_cache
        invalidate_query_cache()
    except Exception:
        pass


@router.get("", response_model=List[ActionItemResponse])
def list_action_items(
    response: Response,
    search: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    priority: Optional[IssuePriority] = Query(default=None),
    scope: str = Query(default="all", pattern="^(my|all)$"),
    overdue_only: bool = Query(default=False),
    owner: Optional[str] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    today = date.today()
    q = (
        db.query(ActionItem)
        .options(
            joinedload(ActionItem.meeting),
            joinedload(ActionItem.issue),
            joinedload(ActionItem.thread),
        )
    )
    if priority:
        q = q.filter(ActionItem.priority == priority)
    if status_filter:
        sf = status_filter.strip().lower()
        if sf == "not_started":
            q = q.filter(
                ActionItem.status.in_(
                    [ActionItemStatus.NOT_STARTED, ActionItemStatus.PENDING, ActionItemStatus.OVERDUE]
                )
            )
        elif sf in ("in_progress", "completed", "blocked", "cancelled"):
            q = q.filter(ActionItem.status == ActionItemStatus(sf))

    items = q.order_by(ActionItem.due_date.asc().nulls_last(), ActionItem.id.desc()).all()

    filtered = []
    search_low = search.strip().lower() if search else None
    owner_low = owner.strip().lower() if owner else None

    for a in items:
        if scope == "my" and not _is_assigned_to_user(a, current_user):
            continue
        if overdue_only and not _is_overdue(a, today):
            continue
        if owner_low and owner_low not in (a.owner_name or "").lower():
            continue
        if search_low:
            hay = " ".join(
                [
                    a.task_description or "",
                    a.owner_name or "",
                    a.meeting.title if a.meeting else "",
                    a.issue.issue_code if a.issue else "",
                ]
            ).lower()
            if search_low not in hay:
                continue
        filtered.append(a)

    response.headers["X-Total-Count"] = str(len(filtered))
    if limit is not None:
        filtered = filtered[offset : offset + limit]
    return [_to_response(a, today, current_user) for a in filtered]


@router.get("/{item_id}", response_model=ActionItemDetailResponse)
def get_action_item_detail(
    item_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    a = (
        db.query(ActionItem)
        .options(
            joinedload(ActionItem.meeting),
            joinedload(ActionItem.issue),
            joinedload(ActionItem.thread),
            joinedload(ActionItem.history),
        )
        .filter(ActionItem.id == item_id)
        .first()
    )
    if not a:
        raise HTTPException(status_code=404, detail="Action item not found.")

    base = _to_response(a, date.today(), current_user)
    return ActionItemDetailResponse(
        **base.model_dump(),
        history=[ActionItemHistoryResponse.model_validate(h) for h in a.history],
    )


@router.post("", response_model=ActionItemResponse, status_code=status.HTTP_201_CREATED)
def create_action_item(
    payload: ActionItemCreate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    owner_user_id = payload.owner_user_id
    owner_name = payload.owner_name.strip() if payload.owner_name else None

    if owner_user_id is not None:
        owner_u = db.query(User).filter(
            User.id == owner_user_id,
            User.department_id == current_user.department_id,
            User.is_active.is_(True),
        ).first()
        if not owner_u:
            raise HTTPException(status_code=400, detail="Assigned faculty user not found.")
        if current_user.role != UserRole.HOD and owner_u.id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the Head of Department can assign tasks to other faculty members.",
            )
        owner_name = owner_u.full_name
    elif current_user.role == UserRole.FACULTY and not owner_name:
        # Default faculty-created tasks to themselves so they own & can update them
        owner_user_id = current_user.id
        owner_name = current_user.full_name
    elif owner_name:
        matched = db.query(User).filter(
            User.department_id == current_user.department_id,
            User.is_active.is_(True),
        ).all()
        for u in matched:
            if u.full_name.strip().lower() == owner_name.lower():
                owner_user_id = u.id
                owner_name = u.full_name
                break

    norm_status = _normalize_status_value(payload.status)
    a = ActionItem(
        task_description=payload.task_description.strip(),
        owner_name=owner_name,
        owner_user_id=owner_user_id,
        created_by_id=current_user.id,
        priority=payload.priority,
        due_date=payload.due_date,
        due_date_text=payload.due_date_text or (payload.due_date.isoformat() if payload.due_date else None),
        meeting_id=payload.meeting_id,
        issue_id=payload.issue_id,
        thread_id=payload.thread_id,
        status=norm_status,
        progress_notes=payload.progress_notes,
        source_reference=payload.source_reference or "Manual Entry",
        completed_at=datetime.now(timezone.utc) if norm_status == ActionItemStatus.COMPLETED else None,
    )
    db.add(a)
    db.flush()

    db.add(
        ActionItemHistory(
            action_item_id=a.id,
            changed_by_id=current_user.id,
            changed_by_name=current_user.full_name,
            event_type="created",
            new_status=norm_status.value,
            new_owner=owner_name,
            notes=payload.progress_notes,
        )
    )
    db.commit()
    db.refresh(a)
    _invalidate_assistant_cache()
    return _to_response(a, date.today(), current_user)


@router.patch("/{item_id}", response_model=ActionItemDetailResponse)
def update_action_item(
    item_id: int,
    payload: ActionItemUpdate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    a = (
        db.query(ActionItem)
        .options(
            joinedload(ActionItem.meeting),
            joinedload(ActionItem.issue),
            joinedload(ActionItem.thread),
            joinedload(ActionItem.history),
        )
        .filter(ActionItem.id == item_id)
        .first()
    )
    if not a:
        raise HTTPException(status_code=404, detail="Action item not found.")

    # Strict ownership enforcement on the backend
    reassigning = (
        (payload.owner_user_id is not None and payload.owner_user_id != a.owner_user_id)
        or (
            payload.owner_name is not None
            and payload.owner_name.strip().lower() != (a.owner_name or "").strip().lower()
        )
    )
    if reassigning and current_user.role != UserRole.HOD:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Head of Department can reassign action items.",
        )

    if not _can_edit_task(a, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned faculty member or the Head of Department can update this action item.",
        )

    prev_status = _normalize_status_value(a.status).value
    prev_owner = a.owner_name
    now = datetime.now(timezone.utc)
    history_entries: List[ActionItemHistory] = []

    if reassigning:
        if payload.owner_user_id is not None:
            new_owner_u = db.query(User).filter(
                User.id == payload.owner_user_id,
                User.department_id == current_user.department_id,
                User.is_active.is_(True),
            ).first()
            if not new_owner_u:
                raise HTTPException(status_code=400, detail="Selected owner not found in department.")
            a.owner_user_id = new_owner_u.id
            a.owner_name = new_owner_u.full_name
        elif payload.owner_name is not None:
            clean_name = payload.owner_name.strip()
            a.owner_name = clean_name or None
            a.owner_user_id = None
            if clean_name:
                match_u = db.query(User).filter(
                    User.department_id == current_user.department_id,
                    User.is_active.is_(True),
                ).all()
                for u in match_u:
                    if u.full_name.strip().lower() == clean_name.lower():
                        a.owner_user_id = u.id
                        a.owner_name = u.full_name
                        break
        history_entries.append(
            ActionItemHistory(
                action_item_id=a.id,
                changed_by_id=current_user.id,
                changed_by_name=current_user.full_name,
                event_type="reassigned",
                previous_owner=prev_owner,
                new_owner=a.owner_name,
                notes=payload.change_note,
                created_at=now,
            )
        )

    if payload.task_description is not None:
        a.task_description = payload.task_description.strip()
    if payload.priority is not None:
        a.priority = payload.priority
    if payload.due_date is not None:
        a.due_date = payload.due_date
        a.due_date_text = payload.due_date.isoformat()
    elif payload.due_date_text is not None:
        a.due_date_text = payload.due_date_text
    if payload.progress_notes is not None:
        a.progress_notes = payload.progress_notes.strip()
    if payload.issue_id is not None:
        a.issue_id = payload.issue_id
    if payload.thread_id is not None:
        a.thread_id = payload.thread_id

    if payload.status is not None:
        new_st = _normalize_status_value(payload.status)
        if new_st.value != prev_status:
            a.status = new_st
            a.completed_at = now if new_st == ActionItemStatus.COMPLETED else None
            history_entries.append(
                ActionItemHistory(
                    action_item_id=a.id,
                    changed_by_id=current_user.id,
                    changed_by_name=current_user.full_name,
                    event_type="status_changed",
                    previous_status=prev_status,
                    new_status=new_st.value,
                    notes=payload.change_note or payload.progress_notes,
                    created_at=now,
                )
            )
    elif payload.progress_notes is not None and not history_entries:
        history_entries.append(
            ActionItemHistory(
                action_item_id=a.id,
                changed_by_id=current_user.id,
                changed_by_name=current_user.full_name,
                event_type="updated",
                previous_status=prev_status,
                new_status=prev_status,
                notes=payload.progress_notes,
                created_at=now,
            )
        )

    for entry in history_entries:
        db.add(entry)

    db.commit()
    db.refresh(a)
    _invalidate_assistant_cache()
    base = _to_response(a, date.today(), current_user)
    return ActionItemDetailResponse(
        **base.model_dump(),
        history=[ActionItemHistoryResponse.model_validate(h) for h in a.history],
    )

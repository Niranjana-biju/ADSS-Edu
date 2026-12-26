from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database import get_db
from app.models import DecisionHistory, Issue, IssuePriority, IssueStatus, Meeting, Thread, User, UserRole
from app.schemas import IssueCreate, IssueDetailResponse, IssueResponse, IssueUpdate
from app.security import require_faculty_or_hod
from app.services.code_gen import next_issue_code
from app.services.rag_service import index_issue, invalidate_query_cache

router = APIRouter(prefix="/api/issues", tags=["Issues"])


def _can_edit_issue(i: Issue, user: User) -> bool:
    if user.role == UserRole.HOD:
        return True
    if i.created_by_id == user.id:
        return True
    if i.assigned_user_id is not None and i.assigned_user_id == user.id:
        return True
    if i.responsible_person and i.responsible_person.strip().lower() == user.full_name.strip().lower():
        return True
    return False


def _to_issue_response(i: Issue, current_user: User) -> IssueResponse:
    return IssueResponse(
        id=i.id,
        issue_code=i.issue_code,
        title=i.title,
        description=i.description,
        thread_id=i.thread_id,
        thread_title=i.thread.title if i.thread else None,
        meeting_id=i.meeting_id,
        meeting_title=i.meeting.title if i.meeting else None,
        responsible_person=i.responsible_person,
        priority=i.priority,
        status=i.status,
        source_reference=i.source_reference,
        is_from_mom=i.is_from_mom,
        created_by_name=i.created_by.full_name if i.created_by else None,
        proposal_count=len(i.proposals),
        can_edit=_can_edit_issue(i, current_user),
        created_at=i.created_at,
        updated_at=i.updated_at,
    )


@router.get("", response_model=List[IssueResponse])
def list_issues(
    response: Response,
    search: Optional[str] = Query(default=None),
    status_filter: Optional[IssueStatus] = Query(default=None, alias="status"),
    priority: Optional[IssuePriority] = Query(default=None),
    thread_id: Optional[int] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Issue)
        .options(
            joinedload(Issue.thread),
            joinedload(Issue.meeting),
            joinedload(Issue.created_by),
            selectinload(Issue.proposals),
        )
        .filter(Issue.department_id == current_user.department_id)
    )
    if status_filter:
        q = q.filter(Issue.status == status_filter)
    if priority:
        q = q.filter(Issue.priority == priority)
    if thread_id:
        q = q.filter(Issue.thread_id == thread_id)
    issues = q.order_by(Issue.updated_at.desc()).all()
    if search:
        s = search.strip().lower()
        issues = [
            i
            for i in issues
            if s in i.title.lower()
            or s in i.description.lower()
            or s in i.issue_code.lower()
            or s in (i.responsible_person or "").lower()
            or s in (i.thread.title.lower() if i.thread else "")
        ]
    response.headers["X-Total-Count"] = str(len(issues))
    if limit is not None:
        issues = issues[offset : offset + limit]
    return [_to_issue_response(i, current_user) for i in issues]


@router.post("", response_model=IssueResponse, status_code=status.HTTP_201_CREATED)
async def create_issue(
    payload: IssueCreate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    if payload.thread_id and not db.get(Thread, payload.thread_id):
        raise HTTPException(status_code=400, detail="Referenced thread does not exist.")
    if payload.meeting_id and not db.get(Meeting, payload.meeting_id):
        raise HTTPException(status_code=400, detail="Referenced meeting does not exist.")

    issue = Issue(
        issue_code=next_issue_code(db),
        department_id=current_user.department_id,
        thread_id=payload.thread_id,
        meeting_id=payload.meeting_id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        responsible_person=payload.responsible_person.strip() if payload.responsible_person else None,
        priority=payload.priority,
        status=payload.status,
        source_reference=payload.source_reference.strip() if payload.source_reference else "Manual Entry",
        is_from_mom=bool(payload.meeting_id),
        created_by_id=current_user.id,
    )
    db.add(issue)
    db.flush()
    db.add(
        DecisionHistory(
            department_id=current_user.department_id,
            event_type="issue_created",
            title=f"Created {issue.issue_code}: {issue.title}",
            description=f"Priority: {issue.priority.value}. Responsible: {issue.responsible_person or 'Unassigned'}.",
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            thread_id=issue.thread_id,
            meeting_id=issue.meeting_id,
            issue_id=issue.id,
        )
    )
    db.commit()
    db.refresh(issue)
    await index_issue(db, issue, generate_vector=True)
    db.commit()
    invalidate_query_cache()
    return _to_issue_response(issue, current_user)


@router.get("/{issue_id}", response_model=IssueDetailResponse)
def get_issue(
    issue_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    i = (
        db.query(Issue)
        .options(
            joinedload(Issue.thread),
            joinedload(Issue.meeting),
            joinedload(Issue.created_by),
            selectinload(Issue.proposals),
            selectinload(Issue.action_items),
        )
        .filter(Issue.id == issue_id, Issue.department_id == current_user.department_id)
        .first()
    )
    if not i:
        raise HTTPException(status_code=404, detail="Issue not found.")

    events = (
        db.query(DecisionHistory)
        .filter(DecisionHistory.issue_id == i.id)
        .order_by(DecisionHistory.event_date.desc())
        .limit(20)
        .all()
    )

    base = _to_issue_response(i, current_user)
    return IssueDetailResponse(
        **base.model_dump(),
        mom_document_id=i.meeting.mom_document_id if i.meeting else None,
        linked_proposals=[
            {
                "id": p.id,
                "proposal_code": p.proposal_code,
                "title": p.title,
                "status": p.status.value,
                "submitted_at": p.submitted_at.isoformat() if p.submitted_at else None,
            }
            for p in i.proposals
        ],
        linked_action_items=[
            {
                "id": a.id,
                "task_description": a.task_description,
                "owner_name": a.owner_name,
                "status": a.status.value,
                "due_date": a.due_date.isoformat() if a.due_date else None,
            }
            for a in i.action_items
        ],
        history=[
            {
                "id": e.id,
                "event_type": e.event_type,
                "title": e.title,
                "description": e.description,
                "actor_name": e.actor_name,
                "event_date": e.event_date.isoformat(),
            }
            for e in events
        ],
    )


@router.patch("/{issue_id}", response_model=IssueResponse)
async def update_issue(
    issue_id: int,
    payload: IssueUpdate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    i = (
        db.query(Issue)
        .options(
            joinedload(Issue.thread),
            joinedload(Issue.meeting),
            joinedload(Issue.created_by),
            selectinload(Issue.proposals),
        )
        .filter(Issue.id == issue_id, Issue.department_id == current_user.department_id)
        .first()
    )
    if not i:
        raise HTTPException(status_code=404, detail="Issue not found.")
    if not _can_edit_issue(i, current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned faculty member, issue creator, or Head of Department can update this issue.",
        )

    prev_status = i.status.value
    for field in ("title", "description", "thread_id", "meeting_id", "responsible_person", "priority", "status", "source_reference"):
        val = getattr(payload, field)
        if val is not None:
            setattr(i, field, val.strip() if type(val) is str else val)

    if payload.status is not None and payload.status.value != prev_status:
        db.add(
            DecisionHistory(
                department_id=current_user.department_id,
                event_type="issue_status_changed",
                title=f"Updated {i.issue_code} status: {prev_status.replace('_', ' ').title()} → {i.status.value.replace('_', ' ').title()}",
                description=f"{current_user.full_name} changed status of '{i.title}'.",
                actor_id=current_user.id,
                actor_name=current_user.full_name,
                thread_id=i.thread_id,
                meeting_id=i.meeting_id,
                issue_id=i.id,
            )
        )

    db.commit()
    db.refresh(i)
    await index_issue(db, i, generate_vector=True)
    db.commit()
    invalidate_query_cache()
    return _to_issue_response(i, current_user)

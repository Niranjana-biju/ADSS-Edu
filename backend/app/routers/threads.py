from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Thread, ThreadStatus, User
from app.schemas import ThreadCreate, ThreadDetailResponse, ThreadResponse, ThreadTimelineEvent, ThreadUpdate
from app.security import require_faculty_or_hod
from app.services.code_gen import next_thread_code

router = APIRouter(prefix="/api/threads", tags=["Threads"])


def _to_thread_response(t: Thread) -> ThreadResponse:
    return ThreadResponse(
        id=t.id,
        code=t.code,
        title=t.title,
        description=t.description,
        category=t.category,
        status=t.status,
        created_by_name=t.created_by.full_name if t.created_by else None,
        meetings_count=len(t.meetings),
        issues_count=len(t.issues),
        proposals_count=len(t.proposals),
        policies_count=len(t.policies),
        created_at=t.created_at,
        updated_at=t.updated_at,
        closed_at=t.closed_at,
    )


@router.get("", response_model=List[ThreadResponse])
def list_threads(
    search: Optional[str] = Query(default=None),
    status_filter: Optional[ThreadStatus] = Query(default=None, alias="status"),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    q = db.query(Thread).filter(Thread.department_id == current_user.department_id)
    if status_filter:
        q = q.filter(Thread.status == status_filter)
    threads = q.order_by(Thread.updated_at.desc()).all()
    if search:
        s = search.strip().lower()
        threads = [
            t
            for t in threads
            if s in t.title.lower() or s in (t.description or "").lower() or s in (t.category or "").lower() or s in t.code.lower()
        ]
    return [_to_thread_response(t) for t in threads]


@router.post("", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
def create_thread(
    payload: ThreadCreate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    t = Thread(
        department_id=current_user.department_id,
        code=next_thread_code(db),
        title=payload.title.strip(),
        description=payload.description.strip() if payload.description else None,
        category=payload.category.strip() if payload.category else None,
        status=ThreadStatus.OPEN,
        created_by_id=current_user.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return _to_thread_response(t)


@router.get("/{thread_id}", response_model=ThreadDetailResponse)
def get_thread_detail(
    thread_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    t = db.query(Thread).filter(Thread.id == thread_id, Thread.department_id == current_user.department_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Thread not found.")

    timeline: List[ThreadTimelineEvent] = []
    for m in t.meetings:
        ts = datetime(m.meeting_date.year, m.meeting_date.month, m.meeting_date.day, tzinfo=timezone.utc) if m.meeting_date else m.created_at
        timeline.append(
            ThreadTimelineEvent(
                event_type="meeting",
                event_id=m.id,
                title=m.title,
                subtitle=m.summary[:160] if m.summary else (m.venue or "Verified MOM meeting"),
                status="verified" if m.is_verified else "unverified",
                timestamp=ts,
                reference_code=m.mom_document.original_filename if m.mom_document else None,
            )
        )
    for i in t.issues:
        timeline.append(
            ThreadTimelineEvent(
                event_type="issue",
                event_id=i.id,
                title=i.title,
                subtitle=i.responsible_person or "Unassigned",
                status=i.status.value,
                timestamp=i.created_at,
                reference_code=i.issue_code,
            )
        )
    for p in t.proposals:
        timeline.append(
            ThreadTimelineEvent(
                event_type="proposal",
                event_id=p.id,
                title=p.title,
                subtitle=f"Submitted by {p.submitted_by.full_name}" if p.submitted_by else None,
                status=p.status.value,
                timestamp=p.submitted_at or p.created_at,
                reference_code=p.proposal_code,
            )
        )
    for pol in t.policies:
        timeline.append(
            ThreadTimelineEvent(
                event_type="policy",
                event_id=pol.id,
                title=pol.title,
                subtitle=f"Approved by {pol.approved_by.full_name}" if pol.approved_by else "Approved policy",
                status="approved",
                timestamp=pol.approved_at,
                reference_code=pol.policy_code,
            )
        )
    timeline.sort(key=lambda e: e.timestamp, reverse=True)

    base = _to_thread_response(t)
    return ThreadDetailResponse(
        **base.model_dump(),
        timeline=timeline,
        meetings=[
            {
                "id": m.id,
                "mom_document_id": m.mom_document_id,
                "title": m.title,
                "meeting_date": m.meeting_date.isoformat() if m.meeting_date else m.meeting_date_text,
                "venue": m.venue,
                "chairperson": m.chairperson,
            }
            for m in t.meetings
        ],
        issues=[
            {
                "id": i.id,
                "issue_code": i.issue_code,
                "title": i.title,
                "status": i.status.value,
                "priority": i.priority.value,
                "responsible_person": i.responsible_person,
            }
            for i in t.issues
        ],
        proposals=[
            {
                "id": p.id,
                "proposal_code": p.proposal_code,
                "title": p.title,
                "status": p.status.value,
                "latest_remarks": p.latest_remarks,
            }
            for p in t.proposals
        ],
        policies=[
            {
                "id": pol.id,
                "policy_code": pol.policy_code,
                "title": pol.title,
                "approved_at": pol.approved_at.isoformat(),
                "approved_by_name": pol.approved_by.full_name if pol.approved_by else None,
            }
            for pol in t.policies
        ],
    )


@router.patch("/{thread_id}", response_model=ThreadResponse)
def update_thread(
    thread_id: int,
    payload: ThreadUpdate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    t = db.query(Thread).filter(Thread.id == thread_id, Thread.department_id == current_user.department_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Thread not found.")

    if payload.title is not None:
        t.title = payload.title.strip()
    if payload.description is not None:
        t.description = payload.description.strip()
    if payload.category is not None:
        t.category = payload.category.strip()
    if payload.status is not None:
        t.status = payload.status
        t.closed_at = datetime.now(timezone.utc) if payload.status == ThreadStatus.CLOSED else None

    db.commit()
    db.refresh(t)
    return _to_thread_response(t)

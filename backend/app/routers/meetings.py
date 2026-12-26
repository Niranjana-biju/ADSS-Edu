from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Meeting, MomDocument, User
from app.security import require_faculty_or_hod

router = APIRouter(prefix="/api/meetings", tags=["Meetings"])


@router.get("")
def list_meetings(
    search: Optional[str] = Query(default=None),
    thread_id: Optional[int] = Query(default=None),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Meeting)
        .join(MomDocument)
        .filter(MomDocument.department_id == current_user.department_id, Meeting.is_verified.is_(True))
    )
    if thread_id:
        q = q.filter(Meeting.thread_id == thread_id)
    meetings = q.order_by(Meeting.meeting_date.desc().nulls_last(), Meeting.id.desc()).all()

    if search:
        s = search.strip().lower()
        meetings = [
            m
            for m in meetings
            if s in m.title.lower()
            or s in (m.theme or "").lower()
            or s in (m.summary or "").lower()
            or s in (m.chairperson or "").lower()
        ]

    return [
        {
            "id": m.id,
            "mom_document_id": m.mom_document_id,
            "mom_filename": m.mom_document.original_filename if m.mom_document else None,
            "thread_id": m.thread_id,
            "thread_title": m.thread.title if m.thread else None,
            "title": m.title,
            "theme": m.theme,
            "meeting_date": m.meeting_date.isoformat() if m.meeting_date else m.meeting_date_text,
            "start_time": m.start_time,
            "end_time": m.end_time,
            "venue": m.venue,
            "chairperson": m.chairperson,
            "summary": m.summary,
            "issues_count": len(m.issues),
            "decisions_count": len(m.decisions),
            "action_items_count": len(m.action_items),
        }
        for m in meetings
    ]


@router.get("/{meeting_id}")
def get_meeting(
    meeting_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    m = (
        db.query(Meeting)
        .join(MomDocument)
        .filter(Meeting.id == meeting_id, MomDocument.department_id == current_user.department_id)
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Meeting not found.")

    return {
        "id": m.id,
        "mom_document_id": m.mom_document_id,
        "mom_filename": m.mom_document.original_filename if m.mom_document else None,
        "thread_id": m.thread_id,
        "thread_title": m.thread.title if m.thread else None,
        "title": m.title,
        "theme": m.theme,
        "meeting_date": m.meeting_date.isoformat() if m.meeting_date else m.meeting_date_text,
        "start_time": m.start_time,
        "end_time": m.end_time,
        "venue": m.venue,
        "chairperson": m.chairperson,
        "summary": m.summary,
        "discussion_points": m.discussion_points or [],
        "concerns": m.concerns or [],
        "proposed_solutions": m.proposed_solutions or [],
        "proposals_mentioned": m.proposals_mentioned or [],
        "policies_mentioned": m.policies_mentioned or [],
        "source_excerpt": m.source_excerpt,
        "attendees": [
            {"id": a.id, "name": a.name, "role": a.role, "attendance_status": a.attendance_status}
            for a in m.attendees
        ],
        "decisions": [
            {
                "id": d.id,
                "title": d.title,
                "details": d.details,
                "decision_status": d.decision_status.value,
                "effective_date": d.effective_date.isoformat() if d.effective_date else d.effective_date_text,
                "source_reference": d.source_reference,
            }
            for d in m.decisions
        ],
        "issues": [
            {
                "id": i.id,
                "issue_code": i.issue_code,
                "title": i.title,
                "status": i.status.value,
                "priority": i.priority.value,
            }
            for i in m.issues
        ],
        "action_items": [
            {
                "id": a.id,
                "task_description": a.task_description,
                "owner_name": a.owner_name,
                "due_date": a.due_date.isoformat() if a.due_date else a.due_date_text,
                "status": a.status.value,
            }
            for a in m.action_items
        ],
    }

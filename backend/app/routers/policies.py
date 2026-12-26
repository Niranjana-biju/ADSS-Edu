from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import DecisionHistory, Policy, User
from app.schemas import DecisionHistoryResponse, PolicyResponse
from app.security import require_faculty_or_hod

router = APIRouter(prefix="/api/policies", tags=["Policies & Decision History"])


def _to_policy_response(pol: Policy) -> PolicyResponse:
    return PolicyResponse(
        id=pol.id,
        policy_code=pol.policy_code,
        proposal_id=pol.proposal_id,
        proposal_code=pol.proposal.proposal_code if pol.proposal else None,
        proposal_title=pol.proposal.title if pol.proposal else None,
        issue_id=pol.issue_id,
        issue_code=pol.issue.issue_code if pol.issue else None,
        issue_title=pol.issue.title if pol.issue else None,
        thread_id=pol.thread_id,
        thread_title=pol.thread.title if pol.thread else None,
        source_meeting_id=pol.source_meeting_id,
        source_meeting_title=pol.source_meeting.title if pol.source_meeting else None,
        title=pol.title,
        summary=pol.summary,
        approved_solution=pol.approved_solution,
        approved_by_name=pol.approved_by.full_name if pol.approved_by else None,
        approval_remarks=pol.approval_remarks,
        approved_at=pol.approved_at,
        effective_date=pol.effective_date,
        is_active=pol.is_active,
    )


@router.get("", response_model=List[PolicyResponse])
def list_policies(
    search: Optional[str] = Query(default=None),
    thread_id: Optional[int] = Query(default=None),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    q = db.query(Policy).filter(Policy.department_id == current_user.department_id)
    if thread_id:
        q = q.filter(Policy.thread_id == thread_id)
    policies = q.order_by(Policy.approved_at.desc()).all()
    if search:
        s = search.strip().lower()
        policies = [
            p
            for p in policies
            if s in p.title.lower()
            or s in p.policy_code.lower()
            or s in p.summary.lower()
            or s in p.approved_solution.lower()
            or s in (p.source_meeting.title.lower() if p.source_meeting else "")
        ]
    return [_to_policy_response(p) for p in policies]


@router.get("/history", response_model=List[DecisionHistoryResponse])
def list_decision_history(
    search: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    thread_id: Optional[int] = Query(default=None),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    q = db.query(DecisionHistory).filter(DecisionHistory.department_id == current_user.department_id)
    if event_type:
        q = q.filter(DecisionHistory.event_type == event_type)
    if thread_id:
        q = q.filter(DecisionHistory.thread_id == thread_id)
    events = q.order_by(DecisionHistory.event_date.desc()).all()
    if search:
        s = search.strip().lower()
        events = [
            e
            for e in events
            if s in e.title.lower() or s in e.description.lower() or s in (e.actor_name or "").lower()
        ]
    return events


@router.get("/{policy_id}", response_model=PolicyResponse)
def get_policy(
    policy_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    pol = db.query(Policy).filter(
        Policy.id == policy_id,
        Policy.department_id == current_user.department_id,
    ).first()
    if not pol:
        raise HTTPException(status_code=404, detail="Policy not found.")
    return _to_policy_response(pol)

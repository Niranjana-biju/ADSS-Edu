from datetime import date
from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy import case
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    ActionItem,
    ActionItemStatus,
    DecisionHistory,
    Issue,
    IssuePriority,
    IssueStatus,
    Proposal,
    ProposalStatus,
    User,
    UserRole,
)
from app.security import require_faculty_or_hod, require_hod

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

ACTIVE_ISSUE_STATUSES = [IssueStatus.OPEN, IssueStatus.IN_REVIEW, IssueStatus.IN_PROGRESS]
PENDING_PROPOSAL_STATUSES = [ProposalStatus.DRAFT, ProposalStatus.SUBMITTED, ProposalStatus.CHANGES_REQUESTED]
ACTIVE_ACTION_STATUSES = [
    ActionItemStatus.NOT_STARTED,
    ActionItemStatus.IN_PROGRESS,
    ActionItemStatus.BLOCKED,
    ActionItemStatus.PENDING,
    ActionItemStatus.OVERDUE,
]


def _is_overdue(item: ActionItem, today: date) -> bool:
    return (
        item.due_date is not None
        and item.due_date < today
        and item.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
    )


def _norm_status(st: ActionItemStatus) -> str:
    if st in (ActionItemStatus.PENDING, ActionItemStatus.OVERDUE):
        return ActionItemStatus.NOT_STARTED.value
    return st.value


def _priority_order():
    return case(
        (Issue.priority == IssuePriority.CRITICAL, 0),
        (Issue.priority == IssuePriority.HIGH, 1),
        (Issue.priority == IssuePriority.MEDIUM, 2),
        else_=3,
    )


def _build_counts(db: Session, dept_id: int, today: date, is_hod: bool) -> dict:
    open_issues_count = (
        db.query(Issue.id)
        .filter(Issue.department_id == dept_id, Issue.status.in_(ACTIVE_ISSUE_STATUSES))
        .count()
    )
    pending_prop_statuses = [ProposalStatus.SUBMITTED] if is_hod else PENDING_PROPOSAL_STATUSES
    pending_proposals_count = (
        db.query(Proposal.id)
        .filter(Proposal.department_id == dept_id, Proposal.status.in_(pending_prop_statuses))
        .count()
    )
    upcoming_deadlines_count = (
        db.query(ActionItem.id)
        .filter(
            ActionItem.status.in_(ACTIVE_ACTION_STATUSES),
            ActionItem.due_date.isnot(None),
            ActionItem.due_date >= today,
        )
        .count()
    )
    overdue_actions_count = (
        db.query(ActionItem.id)
        .filter(
            ActionItem.status.in_(ACTIVE_ACTION_STATUSES),
            ActionItem.due_date.isnot(None),
            ActionItem.due_date < today,
        )
        .count()
    )
    return {
        "open_issues": open_issues_count,
        "pending_proposals": pending_proposals_count,
        "upcoming_deadlines": upcoming_deadlines_count,
        "overdue_actions": overdue_actions_count,
        # Backwards-compatible aliases
        "awaiting_review": (
            pending_proposals_count
            if is_hod
            else db.query(Proposal.id)
            .filter(Proposal.department_id == dept_id, Proposal.status == ProposalStatus.SUBMITTED)
            .count()
        ),
    }


def _top_priority_issues(db: Session, dept_id: int, limit: int = 5) -> List[dict]:
    rows = (
        db.query(Issue)
        .options(joinedload(Issue.meeting))
        .filter(Issue.department_id == dept_id, Issue.status.in_(ACTIVE_ISSUE_STATUSES))
        .order_by(_priority_order(), Issue.updated_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": i.id,
            "issue_code": i.issue_code,
            "title": i.title,
            "priority": i.priority.value,
            "status": i.status.value,
            "responsible_person": i.responsible_person,
            "updated_at": i.updated_at.isoformat(),
        }
        for i in rows
    ]


def _next_upcoming_deadlines(db: Session, today: date, limit: int = 5) -> List[dict]:
    rows = (
        db.query(ActionItem)
        .filter(
            ActionItem.status.in_(ACTIVE_ACTION_STATUSES),
            ActionItem.due_date.isnot(None),
        )
        .order_by(ActionItem.due_date.asc(), ActionItem.id.asc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": a.id,
            "task_description": a.task_description,
            "owner_name": a.owner_name,
            "priority": (a.priority or IssuePriority.MEDIUM).value,
            "due_date": a.due_date.isoformat() if a.due_date else None,
            "status": _norm_status(a.status),
            "is_overdue": _is_overdue(a, today),
        }
        for a in rows
    ]


def _recent_proposals(db: Session, dept_id: int, is_hod: bool, limit: int = 5) -> List[dict]:
    q = (
        db.query(Proposal)
        .options(joinedload(Proposal.submitted_by))
        .filter(Proposal.department_id == dept_id)
    )
    if is_hod:
        rows = (
            q.order_by(
                case((Proposal.status == ProposalStatus.SUBMITTED, 0), else_=1),
                Proposal.updated_at.desc(),
            )
            .limit(limit)
            .all()
        )
    else:
        rows = q.order_by(Proposal.updated_at.desc()).limit(limit).all()

    return [
        {
            "id": p.id,
            "proposal_code": p.proposal_code,
            "title": p.title,
            "status": p.status.value,
            "submitted_by_name": p.submitted_by.full_name if p.submitted_by else None,
            "submitted_at": (p.submitted_at or p.updated_at).isoformat(),
            "updated_at": p.updated_at.isoformat(),
        }
        for p in rows
    ]


def _recent_activity(db: Session, dept_id: int, limit: int = 5) -> List[dict]:
    rows = (
        db.query(DecisionHistory)
        .filter(DecisionHistory.department_id == dept_id)
        .order_by(DecisionHistory.event_date.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": d.id,
            "event_type": d.event_type,
            "title": d.title,
            "actor_name": d.actor_name,
            "event_date": d.event_date.isoformat(),
        }
        for d in rows
    ]


# --- Independent lightweight endpoints for non-blocking parallel loading ---

@router.get("/counts")
def dashboard_counts(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    return _build_counts(db, current_user.department_id, date.today(), current_user.role == UserRole.HOD)


@router.get("/top-issues")
def dashboard_top_issues(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    return _top_priority_issues(db, current_user.department_id, limit=5)


@router.get("/upcoming-deadlines")
def dashboard_upcoming_deadlines(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    return _next_upcoming_deadlines(db, date.today(), limit=5)


@router.get("/recent-proposals")
def dashboard_recent_proposals(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    return _recent_proposals(db, current_user.department_id, current_user.role == UserRole.HOD, limit=5)


@router.get("/recent-activity")
def dashboard_recent_activity(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    return _recent_activity(db, current_user.department_id, limit=5)


# --- Consolidated endpoints (preserved for backwards compatibility & tests) ---

@router.get("/faculty")
def faculty_dashboard(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    today = date.today()
    dept_id = current_user.department_id
    return {
        "counts": _build_counts(db, dept_id, today, is_hod=False),
        "top_priority_issues": _top_priority_issues(db, dept_id, 5),
        "upcoming_action_deadlines": _next_upcoming_deadlines(db, today, 5),
        "recent_proposals": _recent_proposals(db, dept_id, is_hod=False, limit=5),
        "recent_activity": _recent_activity(db, dept_id, 5),
    }


@router.get("/hod")
def hod_dashboard(
    current_user: User = Depends(require_hod),
    db: Session = Depends(get_db),
):
    today = date.today()
    dept_id = current_user.department_id
    return {
        "counts": _build_counts(db, dept_id, today, is_hod=True),
        "top_priority_issues": _top_priority_issues(db, dept_id, 5),
        "upcoming_action_deadlines": _next_upcoming_deadlines(db, today, 5),
        "recent_proposals": _recent_proposals(db, dept_id, is_hod=True, limit=5),
        "recent_activity": _recent_activity(db, dept_id, 5),
    }

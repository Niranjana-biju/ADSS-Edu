from collections import Counter
from datetime import date
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    ActionItem,
    ActionItemStatus,
    DecisionHistory,
    Issue,
    IssueStatus,
    Policy,
    Proposal,
    ProposalStatus,
    User,
)
from app.security import require_faculty_or_hod

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get("")
def get_analytics(
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    dept_id = current_user.department_id
    today = date.today()

    issues = db.query(Issue).filter(Issue.department_id == dept_id).all()
    issue_counts = Counter(i.status.value for i in issues)
    issues_by_status = [
        {"status": s.value, "label": s.value.replace("_", " ").title(), "count": issue_counts.get(s.value, 0)}
        for s in IssueStatus
    ]

    proposals = db.query(Proposal).filter(Proposal.department_id == dept_id).all()
    prop_counts = Counter(p.status.value for p in proposals)
    proposals_by_status = [
        {"status": s.value, "label": s.value.replace("_", " ").title(), "count": prop_counts.get(s.value, 0)}
        for s in ProposalStatus
    ]

    actions = db.query(ActionItem).all()
    completed = sum(1 for a in actions if a.status == ActionItemStatus.COMPLETED)
    blocked = sum(1 for a in actions if a.status == ActionItemStatus.BLOCKED)
    overdue = sum(
        1
        for a in actions
        if a.due_date and a.due_date < today and a.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
    )
    in_progress = sum(1 for a in actions if a.status == ActionItemStatus.IN_PROGRESS)
    pending = sum(
        1
        for a in actions
        if a.status in (ActionItemStatus.NOT_STARTED, ActionItemStatus.PENDING, ActionItemStatus.OVERDUE)
        and not (a.due_date and a.due_date < today)
    )
    action_items_summary = {
        "total": len(actions),
        "completed": completed,
        "in_progress": in_progress,
        "pending": pending,
        "blocked": blocked,
        "overdue": overdue,
    }

    history = (
        db.query(DecisionHistory)
        .filter(DecisionHistory.department_id == dept_id)
        .order_by(DecisionHistory.event_date.asc())
        .all()
    )
    by_month = Counter(h.event_date.strftime("%Y-%m") for h in history)
    event_type_counts = Counter(h.event_type for h in history)
    decision_trends = [
        {"month": m, "events": count}
        for m, count in sorted(by_month.items())
    ]

    policies_count = db.query(Policy).filter(Policy.department_id == dept_id).count()

    return {
        "totals": {
            "issues": len(issues),
            "proposals": len(proposals),
            "action_items": len(actions),
            "approved_policies": policies_count,
            "decision_events": len(history),
        },
        "issues_by_status": issues_by_status,
        "proposals_by_status": proposals_by_status,
        "action_items_summary": action_items_summary,
        "decision_trends": decision_trends,
        "decision_events_by_type": [
            {"type": k, "label": k.replace("_", " ").title(), "count": v}
            for k, v in event_type_counts.most_common()
        ],
    }

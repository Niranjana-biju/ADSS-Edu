from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database import get_db
from app.models import (
    DecisionHistory,
    Issue,
    IssueStatus,
    Meeting,
    Policy,
    Proposal,
    ProposalReview,
    ProposalStatus,
    ReviewAction,
    User,
)
from app.schemas import (
    ProposalCreate,
    ProposalDetailResponse,
    ProposalResponse,
    ProposalReviewRequest,
    ProposalReviewResponse,
    ProposalUpdate,
)
from app.security import require_faculty_or_hod, require_hod
from app.services.code_gen import next_policy_code, next_proposal_code
from app.services.rag_service import index_policy, index_proposal, invalidate_query_cache

router = APIRouter(prefix="/api/proposals", tags=["Proposals"])


def _to_proposal_response(p: Proposal) -> ProposalResponse:
    return ProposalResponse(
        id=p.id,
        proposal_code=p.proposal_code,
        issue_id=p.issue_id,
        issue_code=p.issue.issue_code if p.issue else None,
        issue_title=p.issue.title if p.issue else None,
        thread_id=p.thread_id,
        thread_title=p.thread.title if p.thread else None,
        supporting_meeting_id=p.supporting_meeting_id,
        supporting_meeting_title=p.supporting_meeting.title if p.supporting_meeting else None,
        supporting_mom_id=p.supporting_meeting.mom_document_id if p.supporting_meeting else None,
        title=p.title,
        description=p.description,
        proposed_solution=p.proposed_solution,
        expected_impact=p.expected_impact,
        status=p.status,
        revision_number=p.revision_number,
        latest_remarks=p.latest_remarks,
        submitted_by_id=p.submitted_by_id,
        submitted_by_name=p.submitted_by.full_name if p.submitted_by else None,
        submitted_at=p.submitted_at,
        reviewed_by_name=p.reviewed_by.full_name if p.reviewed_by else None,
        reviewed_at=p.reviewed_at,
        policy_id=p.policy.id if p.policy else None,
        policy_code=p.policy.policy_code if p.policy else None,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


@router.get("", response_model=List[ProposalResponse])
def list_proposals(
    response: Response,
    search: Optional[str] = Query(default=None),
    status_filter: Optional[ProposalStatus] = Query(default=None, alias="status"),
    issue_id: Optional[int] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Proposal)
        .options(
            joinedload(Proposal.issue),
            joinedload(Proposal.thread),
            joinedload(Proposal.supporting_meeting),
            joinedload(Proposal.submitted_by),
            joinedload(Proposal.reviewed_by),
            joinedload(Proposal.policy),
        )
        .filter(Proposal.department_id == current_user.department_id)
    )
    if status_filter:
        q = q.filter(Proposal.status == status_filter)
    if issue_id:
        q = q.filter(Proposal.issue_id == issue_id)
    proposals = q.order_by(Proposal.updated_at.desc()).all()
    if search:
        s = search.strip().lower()
        proposals = [
            p
            for p in proposals
            if s in p.title.lower()
            or s in p.proposal_code.lower()
            or s in p.description.lower()
            or s in (p.issue.issue_code.lower() if p.issue else "")
            or s in (p.submitted_by.full_name.lower() if p.submitted_by else "")
        ]
    response.headers["X-Total-Count"] = str(len(proposals))
    if limit is not None:
        proposals = proposals[offset : offset + limit]
    return [_to_proposal_response(p) for p in proposals]


@router.post("", response_model=ProposalResponse, status_code=status.HTTP_201_CREATED)
async def create_proposal(
    payload: ProposalCreate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    issue = db.query(Issue).filter(
        Issue.id == payload.issue_id,
        Issue.department_id == current_user.department_id,
    ).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Linked issue not found.")

    meeting_id = payload.supporting_meeting_id or issue.meeting_id
    if meeting_id and not db.get(Meeting, meeting_id):
        raise HTTPException(status_code=400, detail="Referenced supporting meeting does not exist.")

    thread_id = payload.thread_id or issue.thread_id
    now = datetime.now(timezone.utc)
    initial_status = ProposalStatus.SUBMITTED if payload.submit_now else ProposalStatus.DRAFT

    p = Proposal(
        proposal_code=next_proposal_code(db),
        department_id=current_user.department_id,
        issue_id=issue.id,
        thread_id=thread_id,
        supporting_meeting_id=meeting_id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        proposed_solution=payload.proposed_solution.strip(),
        expected_impact=payload.expected_impact.strip() if payload.expected_impact else None,
        status=initial_status,
        revision_number=1,
        submitted_by_id=current_user.id,
        submitted_at=now if payload.submit_now else None,
    )
    db.add(p)
    db.flush()

    if payload.submit_now:
        issue.status = IssueStatus.IN_REVIEW
        db.add(
            DecisionHistory(
                department_id=current_user.department_id,
                event_type="proposal_submitted",
                title=f"Submitted {p.proposal_code}: {p.title}",
                description=f"Linked to issue {issue.issue_code} by {current_user.full_name}.",
                actor_id=current_user.id,
                actor_name=current_user.full_name,
                thread_id=thread_id,
                meeting_id=meeting_id,
                issue_id=issue.id,
                proposal_id=p.id,
            )
        )

    db.commit()
    db.refresh(p)
    await index_proposal(db, p, generate_vector=True)
    invalidate_query_cache()
    return _to_proposal_response(p)


@router.get("/{proposal_id}", response_model=ProposalDetailResponse)
def get_proposal_detail(
    proposal_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    p = db.query(Proposal).filter(
        Proposal.id == proposal_id,
        Proposal.department_id == current_user.department_id,
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Proposal not found.")

    base = _to_proposal_response(p)
    issue_details = None
    if p.issue:
        issue_details = {
            "id": p.issue.id,
            "issue_code": p.issue.issue_code,
            "title": p.issue.title,
            "description": p.issue.description,
            "priority": p.issue.priority.value,
            "status": p.issue.status.value,
            "responsible_person": p.issue.responsible_person,
            "source_reference": p.issue.source_reference,
        }
    meeting_details = None
    if p.supporting_meeting:
        m = p.supporting_meeting
        meeting_details = {
            "id": m.id,
            "mom_document_id": m.mom_document_id,
            "mom_filename": m.mom_document.original_filename if m.mom_document else None,
            "title": m.title,
            "theme": m.theme,
            "meeting_date": m.meeting_date.isoformat() if m.meeting_date else m.meeting_date_text,
            "venue": m.venue,
            "chairperson": m.chairperson,
            "summary": m.summary,
            "source_excerpt": m.source_excerpt,
            "decisions": [
                {
                    "id": d.id,
                    "title": d.title,
                    "details": d.details,
                    "decision_status": d.decision_status.value,
                }
                for d in m.decisions
            ],
        }

    reviews = [
        ProposalReviewResponse(
            id=r.id,
            action=r.action,
            remarks=r.remarks,
            previous_status=r.previous_status,
            new_status=r.new_status,
            revision_number=r.revision_number,
            reviewer_name=r.reviewer.full_name if r.reviewer else None,
            created_at=r.created_at,
        )
        for r in p.reviews
    ]

    return ProposalDetailResponse(
        **base.model_dump(),
        issue_details=issue_details,
        meeting_details=meeting_details,
        reviews=reviews,
    )


@router.patch("/{proposal_id}", response_model=ProposalResponse)
async def update_proposal(
    proposal_id: int,
    payload: ProposalUpdate,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    p = db.query(Proposal).filter(
        Proposal.id == proposal_id,
        Proposal.department_id == current_user.department_id,
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Proposal not found.")
    if p.status not in (ProposalStatus.DRAFT, ProposalStatus.CHANGES_REQUESTED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only Draft or Changes Requested proposals can be edited.",
        )

    for field in ("title", "description", "proposed_solution", "expected_impact", "supporting_meeting_id", "thread_id"):
        val = getattr(payload, field)
        if val is not None:
            setattr(p, field, val.strip() if isinstance(val, str) else val)

    db.commit()
    db.refresh(p)
    await index_proposal(db, p, generate_vector=True)
    invalidate_query_cache()
    return _to_proposal_response(p)


@router.post("/{proposal_id}/submit", response_model=ProposalResponse)
async def submit_proposal(
    proposal_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    p = db.query(Proposal).filter(
        Proposal.id == proposal_id,
        Proposal.department_id == current_user.department_id,
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Proposal not found.")
    if p.status not in (ProposalStatus.DRAFT, ProposalStatus.CHANGES_REQUESTED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Proposal in '{p.status.value}' status cannot be submitted.",
        )

    is_resubmit = p.status == ProposalStatus.CHANGES_REQUESTED
    if is_resubmit:
        p.revision_number += 1
    p.status = ProposalStatus.SUBMITTED
    p.submitted_at = datetime.now(timezone.utc)
    if p.issue and p.issue.status == IssueStatus.OPEN:
        p.issue.status = IssueStatus.IN_REVIEW

    db.add(
        DecisionHistory(
            department_id=current_user.department_id,
            event_type="proposal_resubmitted" if is_resubmit else "proposal_submitted",
            title=f"{'Resubmitted' if is_resubmit else 'Submitted'} {p.proposal_code}: {p.title}",
            description=f"Revision {p.revision_number} submitted for HOD review by {current_user.full_name}.",
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            thread_id=p.thread_id,
            meeting_id=p.supporting_meeting_id,
            issue_id=p.issue_id,
            proposal_id=p.id,
        )
    )
    db.commit()
    db.refresh(p)
    await index_proposal(db, p, generate_vector=True)
    invalidate_query_cache()
    return _to_proposal_response(p)


@router.post("/{proposal_id}/review", response_model=ProposalDetailResponse)
async def review_proposal(
    proposal_id: int,
    payload: ProposalReviewRequest,
    current_user: User = Depends(require_hod),
    db: Session = Depends(get_db),
):
    """HOD-only review action: Approve, Reject, or Request Changes.
    Remarks are mandatory for rejection and change requests.
    Approval converts the proposal into a Policy record WITHOUT creating duplicates.
    """
    p = db.query(Proposal).filter(
        Proposal.id == proposal_id,
        Proposal.department_id == current_user.department_id,
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Proposal not found.")
    if p.status != ProposalStatus.SUBMITTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only submitted proposals awaiting review can be reviewed (current status: {p.status.value}).",
        )

    remarks = (payload.remarks or "").strip()
    if payload.action in (ReviewAction.REJECT, ReviewAction.REQUEST_CHANGES) and not remarks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Review remarks are required when rejecting or requesting changes.",
        )

    now = datetime.now(timezone.utc)
    prev_status = p.status

    if payload.action == ReviewAction.APPROVE:
        new_status = ProposalStatus.APPROVED
        event_type = "policy_approved"
    elif payload.action == ReviewAction.REJECT:
        new_status = ProposalStatus.REJECTED
        event_type = "proposal_rejected"
    else:
        new_status = ProposalStatus.CHANGES_REQUESTED
        event_type = "proposal_changes_requested"

    p.status = new_status
    p.latest_remarks = remarks or None
    p.reviewed_by_id = current_user.id
    p.reviewed_at = now

    review = ProposalReview(
        proposal_id=p.id,
        reviewer_id=current_user.id,
        action=payload.action,
        remarks=remarks or None,
        previous_status=prev_status,
        new_status=new_status,
        revision_number=p.revision_number,
        created_at=now,
    )
    db.add(review)

    policy: Optional[Policy] = None
    if payload.action == ReviewAction.APPROVE:
        # Duplicate-safe policy conversion: check existing by proposal_id
        existing_policy = db.query(Policy).filter(Policy.proposal_id == p.id).first()
        if not existing_policy:
            policy = Policy(
                policy_code=next_policy_code(db),
                department_id=p.department_id,
                proposal_id=p.id,
                issue_id=p.issue_id,
                thread_id=p.thread_id,
                source_meeting_id=p.supporting_meeting_id,
                title=p.title,
                summary=p.description,
                approved_solution=p.proposed_solution,
                approved_by_id=current_user.id,
                approval_remarks=remarks or None,
                approved_at=now,
                effective_date=payload.effective_date,
                is_active=True,
            )
            db.add(policy)
            db.flush()
        else:
            policy = existing_policy

        if p.issue:
            p.issue.status = IssueStatus.RESOLVED

        hist_title = f"Approved {policy.policy_code}: {p.title}"
        hist_desc = (
            f"HOD {current_user.full_name} approved {p.proposal_code} and recorded policy {policy.policy_code}."
            + (f" Remarks: {remarks}" if remarks else "")
        )
    elif payload.action == ReviewAction.REJECT:
        hist_title = f"Rejected {p.proposal_code}: {p.title}"
        hist_desc = f"HOD {current_user.full_name} rejected {p.proposal_code}. Remarks: {remarks}"
    else:
        hist_title = f"Changes Requested on {p.proposal_code}: {p.title}"
        hist_desc = f"HOD {current_user.full_name} requested changes on {p.proposal_code}. Remarks: {remarks}"

    db.add(
        DecisionHistory(
            department_id=p.department_id,
            event_type=event_type,
            title=hist_title,
            description=hist_desc,
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            thread_id=p.thread_id,
            meeting_id=p.supporting_meeting_id,
            issue_id=p.issue_id,
            proposal_id=p.id,
            policy_id=policy.id if policy else None,
            event_date=now,
        )
    )

    db.commit()
    db.refresh(p)
    await index_proposal(db, p, generate_vector=True)
    if policy:
        db.refresh(policy)
        await index_policy(db, policy, generate_vector=True)
    invalidate_query_cache()

    return get_proposal_detail(proposal_id=p.id, current_user=current_user, db=db)

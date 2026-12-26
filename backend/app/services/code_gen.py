from sqlalchemy.orm import Session
from app.models import Issue, Policy, Proposal, Thread


def next_issue_code(db: Session) -> str:
    last = db.query(Issue.id).order_by(Issue.id.desc()).first()
    num = (last[0] if last else 0) + 1
    while db.query(Issue).filter(Issue.issue_code == f"ISS-{num:03d}").first():
        num += 1
    return f"ISS-{num:03d}"


def next_proposal_code(db: Session) -> str:
    last = db.query(Proposal.id).order_by(Proposal.id.desc()).first()
    num = (last[0] if last else 0) + 1
    while db.query(Proposal).filter(Proposal.proposal_code == f"PROP-{num:03d}").first():
        num += 1
    return f"PROP-{num:03d}"


def next_policy_code(db: Session) -> str:
    last = db.query(Policy.id).order_by(Policy.id.desc()).first()
    num = (last[0] if last else 0) + 1
    while db.query(Policy).filter(Policy.policy_code == f"POL-{num:03d}").first():
        num += 1
    return f"POL-{num:03d}"


def next_thread_code(db: Session) -> str:
    last = db.query(Thread.id).order_by(Thread.id.desc()).first()
    num = (last[0] if last else 0) + 1
    while db.query(Thread).filter(Thread.code == f"THR-{num:03d}").first():
        num += 1
    return f"THR-{num:03d}"

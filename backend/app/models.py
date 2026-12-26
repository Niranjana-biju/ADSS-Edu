from datetime import date, datetime, timezone
import enum
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRole(str, enum.Enum):
    FACULTY = "faculty"
    HOD = "hod"


class ThreadStatus(str, enum.Enum):
    OPEN = "open"
    CLOSED = "closed"


class ExtractionStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    AWAITING_VERIFICATION = "awaiting_verification"
    VERIFIED = "verified"
    FAILED = "failed"
    MANUAL_ENTRY = "manual_entry"


class IssuePriority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IssueStatus(str, enum.Enum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


class DecisionStatus(str, enum.Enum):
    SUGGESTION = "suggestion"
    DISCUSSION = "discussion"
    APPROVED_IN_PRINCIPLE = "approved_in_principle"
    APPROVED = "approved"
    DEFERRED = "deferred"
    REJECTED = "rejected"


class ActionItemStatus(str, enum.Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    # Legacy values retained for non-destructive PostgreSQL enum compatibility
    PENDING = "pending"
    OVERDUE = "overdue"
    CANCELLED = "cancelled"


class ProposalStatus(str, enum.Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    CHANGES_REQUESTED = "changes_requested"
    APPROVED = "approved"
    REJECTED = "rejected"


class ReviewAction(str, enum.Enum):
    APPROVE = "approve"
    REJECT = "reject"
    REQUEST_CHANGES = "request_changes"


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    users: Mapped[List["User"]] = relationship(back_populates="department")
    threads: Mapped[List["Thread"]] = relationship(back_populates="department")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole, name="user_role"), nullable=False, index=True)
    designation: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    college_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    department: Mapped["Department"] = relationship(back_populates="users")


class Thread(Base):
    __tablename__ = "threads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[ThreadStatus] = mapped_column(Enum(ThreadStatus, name="thread_status"), default=ThreadStatus.OPEN, nullable=False, index=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    department: Mapped["Department"] = relationship(back_populates="threads")
    created_by: Mapped["User"] = relationship()
    meetings: Mapped[List["Meeting"]] = relationship(back_populates="thread")
    issues: Mapped[List["Issue"]] = relationship(back_populates="thread")
    proposals: Mapped[List["Proposal"]] = relationship(back_populates="thread")
    policies: Mapped[List["Policy"]] = relationship(back_populates="thread")


class MomDocument(Base):
    """Stores the original uploaded file separately from extracted & verified records."""
    __tablename__ = "mom_documents"
    __table_args__ = (
        Index("ix_mom_dept_created", "department_id", "created_at"),
        Index("ix_mom_dept_status", "department_id", "extraction_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_ext: Mapped[str] = mapped_column(String(16), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title_hint: Mapped[Optional[str]] = mapped_column(String(250), nullable=True)
    raw_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    page_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extraction_status: Mapped[ExtractionStatus] = mapped_column(
        Enum(ExtractionStatus, name="extraction_status"),
        default=ExtractionStatus.UPLOADED,
        nullable=False,
        index=True,
    )
    extraction_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extraction_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    raw_extracted_payload: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    meeting_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    # Persistent background extraction job progress
    job_status: Mapped[str] = mapped_column(String(40), default="uploaded", nullable=False, index=True)
    job_current_meeting: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    job_total_meetings: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    job_current_label: Mapped[Optional[str]] = mapped_column(String(250), nullable=True)
    job_progress_message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    job_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    job_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    uploaded_by: Mapped["User"] = relationship(foreign_keys=[uploaded_by_id])
    verified_by: Mapped[Optional["User"]] = relationship(foreign_keys=[verified_by_id])
    meetings: Mapped[List["Meeting"]] = relationship(back_populates="mom_document", cascade="all, delete-orphan")


class Meeting(Base):
    __tablename__ = "meetings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    mom_document_id: Mapped[int] = mapped_column(ForeignKey("mom_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True, index=True)
    sequence_index: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    theme: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    meeting_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    meeting_date_text: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    start_time: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    end_time: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    venue: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    chairperson: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    discussion_points: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    concerns: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    proposed_solutions: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    proposals_mentioned: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    policies_mentioned: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    source_excerpt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    mom_document: Mapped["MomDocument"] = relationship(back_populates="meetings")
    thread: Mapped[Optional["Thread"]] = relationship(back_populates="meetings")
    attendees: Mapped[List["Attendee"]] = relationship(back_populates="meeting", cascade="all, delete-orphan")
    issues: Mapped[List["Issue"]] = relationship(back_populates="meeting")
    decisions: Mapped[List["Decision"]] = relationship(back_populates="meeting", cascade="all, delete-orphan")
    action_items: Mapped[List["ActionItem"]] = relationship(back_populates="meeting")


class Attendee(Base):
    __tablename__ = "attendees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    attendance_status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    meeting: Mapped["Meeting"] = relationship(back_populates="attendees")


class Issue(Base):
    __tablename__ = "issues"
    __table_args__ = (
        Index("ix_issue_dept_status_priority", "department_id", "status", "priority"),
        Index("ix_issue_dept_updated", "department_id", "updated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    issue_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True, index=True)
    meeting_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    responsible_person: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    assigned_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    priority: Mapped[IssuePriority] = mapped_column(Enum(IssuePriority, name="issue_priority"), default=IssuePriority.MEDIUM, nullable=False)
    status: Mapped[IssueStatus] = mapped_column(Enum(IssueStatus, name="issue_status"), default=IssueStatus.OPEN, nullable=False, index=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    is_from_mom: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    thread: Mapped[Optional["Thread"]] = relationship(back_populates="issues")
    meeting: Mapped[Optional["Meeting"]] = relationship(back_populates="issues")
    created_by: Mapped["User"] = relationship(foreign_keys=[created_by_id])
    proposals: Mapped[List["Proposal"]] = relationship(back_populates="issue")
    action_items: Mapped[List["ActionItem"]] = relationship(back_populates="issue")


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, index=True)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    details: Mapped[str] = mapped_column(Text, nullable=False)
    decision_status: Mapped[DecisionStatus] = mapped_column(
        Enum(DecisionStatus, name="decision_status"),
        default=DecisionStatus.DISCUSSION,
        nullable=False,
        index=True,
    )
    effective_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    effective_date_text: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    meeting: Mapped["Meeting"] = relationship(back_populates="decisions")
    thread: Mapped[Optional["Thread"]] = relationship()


class ActionItem(Base):
    __tablename__ = "action_items"
    __table_args__ = (
        Index("ix_action_status_due", "status", "due_date"),
        Index("ix_action_owner_user", "owner_user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    meeting_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True, index=True)
    issue_id: Mapped[Optional[int]] = mapped_column(ForeignKey("issues.id", ondelete="SET NULL"), nullable=True, index=True)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True, index=True)
    task_description: Mapped[str] = mapped_column(Text, nullable=False)
    owner_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    owner_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    priority: Mapped[IssuePriority] = mapped_column(
        Enum(IssuePriority, name="issue_priority"),
        default=IssuePriority.MEDIUM,
        nullable=False,
        index=True,
    )
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    due_date_text: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    status: Mapped[ActionItemStatus] = mapped_column(
        Enum(ActionItemStatus, name="action_item_status"),
        default=ActionItemStatus.NOT_STARTED,
        nullable=False,
        index=True,
    )
    progress_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    meeting: Mapped[Optional["Meeting"]] = relationship(back_populates="action_items")
    issue: Mapped[Optional["Issue"]] = relationship(back_populates="action_items")
    thread: Mapped[Optional["Thread"]] = relationship()
    owner_user: Mapped[Optional["User"]] = relationship(foreign_keys=[owner_user_id])
    created_by: Mapped[Optional["User"]] = relationship(foreign_keys=[created_by_id])
    history: Mapped[List["ActionItemHistory"]] = relationship(
        back_populates="action_item",
        cascade="all, delete-orphan",
        order_by="ActionItemHistory.created_at.desc()",
    )


class ActionItemHistory(Base):
    """Audit trail for action item status updates, progress notes, and reassignments."""
    __tablename__ = "action_item_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    action_item_id: Mapped[int] = mapped_column(
        ForeignKey("action_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    changed_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    changed_by_name: Mapped[str] = mapped_column(String(150), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    new_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    previous_owner: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    new_owner: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    action_item: Mapped["ActionItem"] = relationship(back_populates="history")
    changed_by: Mapped[Optional["User"]] = relationship()


class Proposal(Base):
    __tablename__ = "proposals"
    __table_args__ = (
        Index("ix_proposal_dept_status_updated", "department_id", "status", "updated_at"),
        Index("ix_proposal_submitted_by", "submitted_by_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    proposal_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    issue_id: Mapped[int] = mapped_column(ForeignKey("issues.id", ondelete="RESTRICT"), nullable=False, index=True)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True, index=True)
    supporting_meeting_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_solution: Mapped[str] = mapped_column(Text, nullable=False)
    expected_impact: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[ProposalStatus] = mapped_column(
        Enum(ProposalStatus, name="proposal_status"),
        default=ProposalStatus.DRAFT,
        nullable=False,
        index=True,
    )
    revision_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    latest_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    submitted_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    issue: Mapped["Issue"] = relationship(back_populates="proposals")
    thread: Mapped[Optional["Thread"]] = relationship(back_populates="proposals")
    supporting_meeting: Mapped[Optional["Meeting"]] = relationship()
    submitted_by: Mapped["User"] = relationship(foreign_keys=[submitted_by_id])
    reviewed_by: Mapped[Optional["User"]] = relationship(foreign_keys=[reviewed_by_id])
    reviews: Mapped[List["ProposalReview"]] = relationship(back_populates="proposal", cascade="all, delete-orphan", order_by="ProposalReview.created_at.desc()")
    policy: Mapped[Optional["Policy"]] = relationship(back_populates="proposal", uselist=False)


class ProposalReview(Base):
    __tablename__ = "proposal_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    action: Mapped[ReviewAction] = mapped_column(Enum(ReviewAction, name="review_action"), nullable=False)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    previous_status: Mapped[ProposalStatus] = mapped_column(Enum(ProposalStatus, name="proposal_status"), nullable=False)
    new_status: Mapped[ProposalStatus] = mapped_column(Enum(ProposalStatus, name="proposal_status"), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    proposal: Mapped["Proposal"] = relationship(back_populates="reviews")
    reviewer: Mapped["User"] = relationship()


class Policy(Base):
    """Created exclusively when an HOD approves a proposal (never auto-created from MOM text)."""
    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint("proposal_id", name="uq_policy_proposal_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    policy_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    proposal_id: Mapped[int] = mapped_column(ForeignKey("proposals.id", ondelete="RESTRICT"), nullable=False)
    issue_id: Mapped[int] = mapped_column(ForeignKey("issues.id", ondelete="RESTRICT"), nullable=False)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True, index=True)
    source_meeting_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    approved_solution: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approval_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    effective_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    proposal: Mapped["Proposal"] = relationship(back_populates="policy")
    issue: Mapped["Issue"] = relationship()
    thread: Mapped[Optional["Thread"]] = relationship(back_populates="policies")
    source_meeting: Mapped[Optional["Meeting"]] = relationship()
    approved_by: Mapped["User"] = relationship()


class DecisionHistory(Base):
    __tablename__ = "decision_history"
    __table_args__ = (
        Index("ix_history_dept_date", "department_id", "event_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True, index=True)
    meeting_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True)
    issue_id: Mapped[Optional[int]] = mapped_column(ForeignKey("issues.id", ondelete="SET NULL"), nullable=True)
    proposal_id: Mapped[Optional[int]] = mapped_column(ForeignKey("proposals.id", ondelete="SET NULL"), nullable=True)
    policy_id: Mapped[Optional[int]] = mapped_column(ForeignKey("policies.id", ondelete="SET NULL"), nullable=True)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    event_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    actor: Mapped[Optional["User"]] = relationship()


class DocumentEmbedding(Base):
    """Stores chunked verified records & JSON vector embeddings for Python cosine similarity RAG."""
    __tablename__ = "document_embeddings"
    __table_args__ = (
        Index("ix_doc_emb_source", "source_type", "source_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)  # meeting, issue, decision, action_item, proposal, policy
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_title: Mapped[str] = mapped_column(String(300), nullable=False)
    meeting_id: Mapped[Optional[int]] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), nullable=True)
    thread_id: Mapped[Optional[int]] = mapped_column(ForeignKey("threads.id", ondelete="SET NULL"), nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    embedding_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PersonalNote(Base):
    """Strictly private notes belonging to a single owner (never readable by peers or HOD)."""
    __tablename__ = "personal_notes"
    __table_args__ = (
        Index("ix_personal_notes_owner_updated", "owner_id", "updated_at"),
        Index("ix_personal_notes_owner_task", "owner_id", "action_item_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    action_item_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("action_items.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner: Mapped["User"] = relationship()
    action_item: Mapped[Optional["ActionItem"]] = relationship()


class AssistantConversation(Base):
    """Persistent, strictly private AI Assistant conversation belonging to a single user."""
    __tablename__ = "assistant_conversations"
    __table_args__ = (
        Index("ix_assistant_conv_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New Conversation")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user: Mapped["User"] = relationship()
    messages: Mapped[List["AssistantMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AssistantMessage.created_at.asc(), AssistantMessage.id.asc()",
    )


class AssistantMessage(Base):
    """Individual user or assistant turn with persisted verified source references and metadata."""
    __tablename__ = "assistant_messages"
    __table_args__ = (
        Index("ix_assistant_msg_conv_created", "conversation_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # 'user' | 'assistant'
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_references: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    retrieval_mode: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    cached: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    elapsed_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    warning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    conversation: Mapped["AssistantConversation"] = relationship(back_populates="messages")

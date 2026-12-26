from datetime import date, datetime
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models import (
    ActionItemStatus,
    DecisionStatus,
    ExtractionStatus,
    IssuePriority,
    IssueStatus,
    ProposalStatus,
    ReviewAction,
    ThreadStatus,
    UserRole,
)


# --- Auth & Users ---

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class FacultyRegisterRequest(BaseModel):
    """Public self-registration payload: strictly Faculty-only, rejects extra fields like role."""
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)
    college_name: str = Field(min_length=2, max_length=200)
    department: str = Field(min_length=2, max_length=150)

    @field_validator("full_name", "college_name", "department", mode="before")
    @classmethod
    def strip_required_text(cls, v: Any) -> Any:
        if isinstance(v, str):
            return " ".join(v.strip().split())
        return v

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not any(ch.isalpha() for ch in v) or not any(ch.isdigit() for ch in v):
            raise ValueError("Password must be at least 8 characters and include both letters and numbers.")
        return v

    @model_validator(mode="after")
    def check_passwords_match(self) -> "FacultyRegisterRequest":
        if self.password != self.confirm_password:
            raise ValueError("Password and confirm password do not match.")
        return self


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str
    role: UserRole
    designation: Optional[str] = None
    college_name: Optional[str] = None
    department_id: int
    department_name: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary


class DemoAccountInfo(BaseModel):
    label: str
    role: UserRole
    email: str
    password: str
    full_name: str
    designation: Optional[str] = None


# --- Ollama Structured Extraction Schemas ---

class ExtractedAttendee(BaseModel):
    name: str = ""
    role: Optional[str] = None
    attendance_status: Optional[str] = None


class ExtractedIssue(BaseModel):
    title: str = ""
    description: str = ""
    responsible_person: Optional[str] = None
    priority: IssuePriority = IssuePriority.MEDIUM
    source_reference: Optional[str] = None

    @field_validator("priority", mode="before")
    @classmethod
    def normalize_priority(cls, v: Any) -> IssuePriority:
        if isinstance(v, IssuePriority):
            return v
        s = str(v or "medium").strip().lower()
        mapping = {"low": "low", "medium": "medium", "med": "medium", "high": "high", "critical": "critical", "urgent": "critical"}
        return IssuePriority(mapping.get(s, "medium"))


class ExtractedDecision(BaseModel):
    title: str = ""
    details: str = ""
    decision_status: DecisionStatus = DecisionStatus.DISCUSSION
    effective_date: Optional[str] = None
    source_reference: Optional[str] = None

    @field_validator("decision_status", mode="before")
    @classmethod
    def normalize_decision_status(cls, v: Any) -> DecisionStatus:
        if isinstance(v, DecisionStatus):
            return v
        s = str(v or "discussion").strip().lower().replace("-", "_").replace(" ", "_")
        if "principle" in s:
            return DecisionStatus.APPROVED_IN_PRINCIPLE
        if s in ("approved", "final", "final_approval", "decided", "resolved"):
            return DecisionStatus.APPROVED
        if "suggest" in s or "recommend" in s or "propos" in s:
            return DecisionStatus.SUGGESTION
        if "defer" in s or "postpone" in s or "pending" in s:
            return DecisionStatus.DEFERRED
        if "reject" in s or "declin" in s:
            return DecisionStatus.REJECTED
        return DecisionStatus.DISCUSSION


class ExtractedActionItem(BaseModel):
    task_description: str = ""
    owner_name: Optional[str] = None
    due_date: Optional[str] = None
    related_issue: Optional[str] = None
    status: ActionItemStatus = ActionItemStatus.PENDING
    source_reference: Optional[str] = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_action_status(cls, v: Any) -> ActionItemStatus:
        if isinstance(v, ActionItemStatus):
            if v in (ActionItemStatus.PENDING, ActionItemStatus.OVERDUE):
                return ActionItemStatus.NOT_STARTED
            return v
        s = str(v or "not_started").strip().lower().replace("-", "_").replace(" ", "_")
        if s in ("completed", "done", "closed"):
            return ActionItemStatus.COMPLETED
        if s in ("in_progress", "ongoing", "active"):
            return ActionItemStatus.IN_PROGRESS
        if s in ("blocked", "stalled", "on_hold", "waiting"):
            return ActionItemStatus.BLOCKED
        if s == "cancelled":
            return ActionItemStatus.CANCELLED
        return ActionItemStatus.NOT_STARTED


class ExtractedReference(BaseModel):
    title: str = ""
    description: Optional[str] = None
    status: Optional[str] = None
    effective_date: Optional[str] = None
    source_reference: Optional[str] = None


class ExtractedMeeting(BaseModel):
    sequence_index: int = 1
    title: str = ""
    theme: Optional[str] = None
    meeting_date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    venue: Optional[str] = None
    chairperson: Optional[str] = None
    attendees: List[ExtractedAttendee] = Field(default_factory=list)
    summary: Optional[str] = None
    issues_raised: List[ExtractedIssue] = Field(default_factory=list)
    discussion_points: List[str] = Field(default_factory=list)
    concerns: List[str] = Field(default_factory=list)
    proposed_solutions: List[str] = Field(default_factory=list)
    decisions_taken: List[ExtractedDecision] = Field(default_factory=list)
    action_items: List[ExtractedActionItem] = Field(default_factory=list)
    proposals_mentioned: List[ExtractedReference] = Field(default_factory=list)
    policies_mentioned: List[ExtractedReference] = Field(default_factory=list)
    source_excerpt: Optional[str] = None
    suggested_thread_title: Optional[str] = None
    extraction_warnings: List[str] = Field(default_factory=list)
    thread_id: Optional[int] = None


# --- Verification Save Payload ---

class VerifyMomRequest(BaseModel):
    meetings: List[ExtractedMeeting] = Field(min_length=1)


# --- MOM Document Responses ---

class MomDocumentListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    original_filename: str
    file_ext: str
    file_size_bytes: int
    title_hint: Optional[str] = None
    extraction_status: ExtractionStatus
    extraction_error: Optional[str] = None
    extraction_model: Optional[str] = None
    meeting_count: int
    is_verified: bool
    uploaded_by_name: Optional[str] = None
    verified_by_name: Optional[str] = None
    meeting_titles: List[str] = Field(default_factory=list)
    meeting_dates: List[Optional[str]] = Field(default_factory=list)
    job_status: str = "uploaded"
    job_current_meeting: int = 0
    job_total_meetings: int = 0
    job_current_label: Optional[str] = None
    job_progress_message: Optional[str] = None
    job_started_at: Optional[datetime] = None
    job_completed_at: Optional[datetime] = None
    created_at: datetime
    verified_at: Optional[datetime] = None


class MomDocumentDetail(MomDocumentListItem):
    raw_text: Optional[str] = None
    page_count: Optional[int] = None
    file_hash: str
    extracted_meetings: List[ExtractedMeeting] = Field(default_factory=list)
    saved_meeting_ids: List[int] = Field(default_factory=list)


# --- Threads ---

class ThreadCreate(BaseModel):
    title: str = Field(min_length=3, max_length=250)
    description: Optional[str] = None
    category: Optional[str] = None


class ThreadUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=250)
    description: Optional[str] = None
    category: Optional[str] = None
    status: Optional[ThreadStatus] = None


class ThreadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    title: str
    description: Optional[str] = None
    category: Optional[str] = None
    status: ThreadStatus
    created_by_name: Optional[str] = None
    meetings_count: int = 0
    issues_count: int = 0
    proposals_count: int = 0
    policies_count: int = 0
    created_at: datetime
    updated_at: datetime
    closed_at: Optional[datetime] = None


class ThreadTimelineEvent(BaseModel):
    event_type: str
    event_id: int
    title: str
    subtitle: Optional[str] = None
    status: Optional[str] = None
    timestamp: datetime
    reference_code: Optional[str] = None


class ThreadDetailResponse(ThreadResponse):
    timeline: List[ThreadTimelineEvent] = Field(default_factory=list)
    meetings: List[dict] = Field(default_factory=list)
    issues: List[dict] = Field(default_factory=list)
    proposals: List[dict] = Field(default_factory=list)
    policies: List[dict] = Field(default_factory=list)


# --- Issues ---

class IssueCreate(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(min_length=5)
    thread_id: Optional[int] = None
    meeting_id: Optional[int] = None
    responsible_person: Optional[str] = None
    priority: IssuePriority = IssuePriority.MEDIUM
    status: IssueStatus = IssueStatus.OPEN
    source_reference: Optional[str] = None


class IssueUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=300)
    description: Optional[str] = None
    thread_id: Optional[int] = None
    meeting_id: Optional[int] = None
    responsible_person: Optional[str] = None
    priority: Optional[IssuePriority] = None
    status: Optional[IssueStatus] = None
    source_reference: Optional[str] = None


class IssueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    issue_code: str
    title: str
    description: str
    thread_id: Optional[int] = None
    thread_title: Optional[str] = None
    meeting_id: Optional[int] = None
    meeting_title: Optional[str] = None
    responsible_person: Optional[str] = None
    priority: IssuePriority
    status: IssueStatus
    source_reference: Optional[str] = None
    is_from_mom: bool
    created_by_name: Optional[str] = None
    proposal_count: int = 0
    can_edit: bool = False
    created_at: datetime
    updated_at: datetime


class IssueDetailResponse(IssueResponse):
    mom_document_id: Optional[int] = None
    linked_proposals: List[dict] = Field(default_factory=list)
    linked_action_items: List[dict] = Field(default_factory=list)
    history: List[dict] = Field(default_factory=list)


# --- Action Items ---

class ActionItemCreate(BaseModel):
    task_description: str = Field(min_length=3)
    owner_name: Optional[str] = None
    owner_user_id: Optional[int] = None
    priority: IssuePriority = IssuePriority.MEDIUM
    due_date: Optional[date] = None
    due_date_text: Optional[str] = None
    meeting_id: Optional[int] = None
    issue_id: Optional[int] = None
    thread_id: Optional[int] = None
    status: ActionItemStatus = ActionItemStatus.NOT_STARTED
    progress_notes: Optional[str] = None
    source_reference: Optional[str] = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_create_status(cls, v: Any) -> ActionItemStatus:
        if isinstance(v, ActionItemStatus):
            return ActionItemStatus.NOT_STARTED if v in (ActionItemStatus.PENDING, ActionItemStatus.OVERDUE) else v
        s = str(v or "not_started").strip().lower().replace("-", "_").replace(" ", "_")
        mapping = {
            "not_started": ActionItemStatus.NOT_STARTED,
            "pending": ActionItemStatus.NOT_STARTED,
            "in_progress": ActionItemStatus.IN_PROGRESS,
            "completed": ActionItemStatus.COMPLETED,
            "blocked": ActionItemStatus.BLOCKED,
        }
        return mapping.get(s, ActionItemStatus.NOT_STARTED)


class ActionItemUpdate(BaseModel):
    task_description: Optional[str] = None
    owner_name: Optional[str] = None
    owner_user_id: Optional[int] = None
    priority: Optional[IssuePriority] = None
    due_date: Optional[date] = None
    due_date_text: Optional[str] = None
    status: Optional[ActionItemStatus] = None
    progress_notes: Optional[str] = None
    issue_id: Optional[int] = None
    thread_id: Optional[int] = None
    change_note: Optional[str] = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_update_status(cls, v: Any) -> Optional[ActionItemStatus]:
        if v is None:
            return None
        if isinstance(v, ActionItemStatus):
            return ActionItemStatus.NOT_STARTED if v in (ActionItemStatus.PENDING, ActionItemStatus.OVERDUE) else v
        s = str(v).strip().lower().replace("-", "_").replace(" ", "_")
        mapping = {
            "not_started": ActionItemStatus.NOT_STARTED,
            "pending": ActionItemStatus.NOT_STARTED,
            "in_progress": ActionItemStatus.IN_PROGRESS,
            "completed": ActionItemStatus.COMPLETED,
            "blocked": ActionItemStatus.BLOCKED,
            "cancelled": ActionItemStatus.CANCELLED,
        }
        if s not in mapping:
            raise ValueError("Invalid action item status. Use: not_started, in_progress, completed, or blocked.")
        return mapping[s]


class ActionItemHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    event_type: str
    changed_by_name: str
    previous_status: Optional[str] = None
    new_status: Optional[str] = None
    previous_owner: Optional[str] = None
    new_owner: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class ActionItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    task_description: str
    owner_name: Optional[str] = None
    owner_user_id: Optional[int] = None
    priority: IssuePriority = IssuePriority.MEDIUM
    due_date: Optional[date] = None
    due_date_text: Optional[str] = None
    status: ActionItemStatus
    is_overdue: bool = False
    can_edit: bool = False
    can_reassign: bool = False
    progress_notes: Optional[str] = None
    meeting_id: Optional[int] = None
    meeting_title: Optional[str] = None
    issue_id: Optional[int] = None
    issue_code: Optional[str] = None
    thread_id: Optional[int] = None
    thread_title: Optional[str] = None
    source_reference: Optional[str] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class ActionItemDetailResponse(ActionItemResponse):
    history: List[ActionItemHistoryResponse] = Field(default_factory=list)


# --- Private Personal Notes ---

class PersonalNoteCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    content: str = Field(min_length=1, max_length=5000)
    action_item_id: Optional[int] = None


class PersonalNoteUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    content: Optional[str] = Field(default=None, min_length=1, max_length=5000)


class PersonalNoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    owner_id: int
    action_item_id: Optional[int] = None
    action_item_title: Optional[str] = None
    title: Optional[str] = None
    content: str
    created_at: datetime
    updated_at: datetime


class MomJobStatusResponse(BaseModel):
    id: int
    original_filename: str
    extraction_status: ExtractionStatus
    extraction_error: Optional[str] = None
    is_verified: bool
    job_status: str
    job_current_meeting: int
    job_total_meetings: int
    job_current_label: Optional[str] = None
    job_progress_message: Optional[str] = None
    job_started_at: Optional[datetime] = None
    job_completed_at: Optional[datetime] = None


# --- Proposals & Reviews ---

class ProposalCreate(BaseModel):
    issue_id: int
    supporting_meeting_id: Optional[int] = None
    thread_id: Optional[int] = None
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(min_length=5)
    proposed_solution: str = Field(min_length=5)
    expected_impact: Optional[str] = None
    submit_now: bool = False


class ProposalUpdate(BaseModel):
    supporting_meeting_id: Optional[int] = None
    thread_id: Optional[int] = None
    title: Optional[str] = Field(default=None, min_length=3, max_length=300)
    description: Optional[str] = None
    proposed_solution: Optional[str] = None
    expected_impact: Optional[str] = None


class ProposalReviewRequest(BaseModel):
    action: ReviewAction
    remarks: Optional[str] = None
    effective_date: Optional[date] = None


class ProposalReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    action: ReviewAction
    remarks: Optional[str] = None
    previous_status: ProposalStatus
    new_status: ProposalStatus
    revision_number: int
    reviewer_name: Optional[str] = None
    created_at: datetime


class ProposalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    proposal_code: str
    issue_id: int
    issue_code: Optional[str] = None
    issue_title: Optional[str] = None
    thread_id: Optional[int] = None
    thread_title: Optional[str] = None
    supporting_meeting_id: Optional[int] = None
    supporting_meeting_title: Optional[str] = None
    supporting_mom_id: Optional[int] = None
    title: str
    description: str
    proposed_solution: str
    expected_impact: Optional[str] = None
    status: ProposalStatus
    revision_number: int
    latest_remarks: Optional[str] = None
    submitted_by_id: int
    submitted_by_name: Optional[str] = None
    submitted_at: Optional[datetime] = None
    reviewed_by_name: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    policy_id: Optional[int] = None
    policy_code: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ProposalDetailResponse(ProposalResponse):
    issue_details: Optional[dict] = None
    meeting_details: Optional[dict] = None
    reviews: List[ProposalReviewResponse] = Field(default_factory=list)


# --- Policies & Decision History ---

class PolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    policy_code: str
    proposal_id: int
    proposal_code: Optional[str] = None
    proposal_title: Optional[str] = None
    issue_id: int
    issue_code: Optional[str] = None
    issue_title: Optional[str] = None
    thread_id: Optional[int] = None
    thread_title: Optional[str] = None
    source_meeting_id: Optional[int] = None
    source_meeting_title: Optional[str] = None
    title: str
    summary: str
    approved_solution: str
    approved_by_name: Optional[str] = None
    approval_remarks: Optional[str] = None
    approved_at: datetime
    effective_date: Optional[date] = None
    is_active: bool


class DecisionHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    event_type: str
    title: str
    description: str
    actor_name: Optional[str] = None
    thread_id: Optional[int] = None
    meeting_id: Optional[int] = None
    issue_id: Optional[int] = None
    proposal_id: Optional[int] = None
    policy_id: Optional[int] = None
    event_date: datetime
    metadata_json: Optional[dict] = None


# --- AI Assistant ---

class AssistantAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1500)
    thread_id: Optional[int] = None
    conversation_id: Optional[int] = None


class AssistantSourceCitation(BaseModel):
    source_type: str
    source_id: int
    source_title: str
    meeting_id: Optional[int] = None
    meeting_title: Optional[str] = None
    meeting_date: Optional[str] = None
    excerpt: str
    relevance_score: float


class AssistantAskResponse(BaseModel):
    question: str
    answer: str
    sources: List[AssistantSourceCitation] = Field(default_factory=list)
    retrieval_mode: str  # direct_db, cache, vector_json, lexical_fallback
    model_used: Optional[str] = None
    grounded: bool = True
    cached: bool = False
    elapsed_ms: Optional[int] = None
    warning: Optional[str] = None
    conversation_id: Optional[int] = None
    conversation_title: Optional[str] = None
    user_message_id: Optional[int] = None
    assistant_message_id: Optional[int] = None


class AssistantConversationCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)


class AssistantConversationUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class AssistantMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    conversation_id: int
    role: str
    content: str
    source_references: List[AssistantSourceCitation] = Field(default_factory=list)
    retrieval_mode: Optional[str] = None
    model_used: Optional[str] = None
    cached: bool = False
    elapsed_ms: Optional[int] = None
    warning: Optional[str] = None
    created_at: datetime


class AssistantConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class AssistantConversationDetail(AssistantConversationSummary):
    messages: List[AssistantMessageResponse] = Field(default_factory=list)


class OllamaStatusResponse(BaseModel):
    available: bool
    base_url: str
    configured_model: str
    configured_embed_model: str
    model_installed: bool
    embed_model_installed: bool
    available_models: List[str] = Field(default_factory=list)
    pgvector_enabled: bool = False
    rag_backend: str = "postgresql_json_cosine"
    indexed_chunks: int
    embedded_chunks: int = 0
    message: str

import calendar
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json
import logging
import math
import re
import time
from typing import Any, AsyncGenerator, Dict, List, Optional, Set, Tuple
try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models import (
    ActionItem,
    ActionItemStatus,
    Decision,
    DecisionStatus,
    DocumentEmbedding,
    Issue,
    IssueStatus,
    Meeting,
    MomDocument,
    Policy,
    Proposal,
    ProposalStatus,
    User,
)
from app.schemas import AssistantAskResponse, AssistantSourceCitation
from app.services.ollama_client import (
    OllamaClient,
    OllamaError,
    OllamaModelMissingError,
    OllamaTimeoutError,
    OllamaUnavailableError,
)

logger = logging.getLogger(__name__)

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "what", "which", "who", "when", "where",
    "why", "how", "in", "on", "at", "of", "for", "to", "from", "by", "with", "about", "into",
    "still", "has", "have", "had", "be", "been", "being", "do", "does", "did", "can", "could",
    "any", "all", "and", "or", "not", "this", "that", "these", "those", "me", "us", "my", "our",
    "we", "you", "it", "its", "their", "them", "tell", "show", "give", "list", "there", "here",
    "need", "needs", "require", "requires", "related", "regarding", "taken", "made", "been",
    "would", "should", "will", "please", "find", "get",
}

# Record-type indicator words (stripped when deciding if a query has a topic qualifier)
GENERIC_QUERY_WORDS = STOPWORDS | {
    "issue", "issues", "problem", "problems", "task", "tasks", "action", "item", "items",
    "proposal", "proposals", "policy", "policies", "decision", "decisions", "meeting", "meetings",
    "mom", "moms", "minutes", "faculty", "member", "members", "owner", "owners", "status",
    "count", "number", "many", "total", "overdue", "blocked", "completed", "pending", "open",
    "closed", "resolved", "progress", "review", "draft", "approved", "rejected", "submitted",
    "awaiting", "approval", "hod", "department", "departmental", "deadline", "deadlines",
    "current", "currently", "existing", "active", "changes", "requested", "change", "assigned",
    "today", "tomorrow", "now", "due", "yet", "date", "dates", "day", "days", "week", "month", "year",
}

# Domain synonym map: separates DIRECT terms from SUPPORTING / INDIRECTLY related terms.
DOMAIN_TERMS: Dict[str, Dict[str, List[str]]] = {
    "curriculum": {
        "triggers": [
            "curriculum", "syllabus", "syllabi", "ltp", "l-t-p", "1-1-1", "3-0-0",
            "lecture", "practical", "course outcome", "course outcomes", "co-po",
            "course overlap", "course structure", "elective", "electives",
            "deduplication", "cs208", "ai204", "cse101", "cse102", "cs301",
            "core programming", "revamp", "restructuring", "module", "modules",
        ],
        "direct": [
            "curriculum", "syllabus", "syllabi", "ltp", "l-t-p", "1-1-1", "3-0-0",
            "lecture hours", "practical hours", "course outcome", "course outcomes",
            "co-po", "overlap", "deduplication", "course structure", "elective",
            "electives", "cs208", "ai204", "cse101", "cse102", "cs301", "revamp",
            "harmonization", "core programming",
        ],
        "supporting": [
            "lab slot", "lab capacity", "labs 3", "block c", "contact hours",
            "lab weighting", "course shell", "course shells", "credit", "semester v",
            "odd semester", "bos", "outcome-based",
        ],
    },
    "attendance": {
        "triggers": [
            "attendance", "presence", "participation", "absentee", "roll call",
            "mandatory session", "mandatory sessions", "training attendance",
        ],
        "direct": [
            "attendance monitoring", "attendance tracking", "track attendance",
            "monitor attendance", "attendance", "presence", "roll call", "absentee",
            "participation tracking",
        ],
        "supporting": [
            "participation", "mandatory session", "mandatory sessions", "workshop",
            "workshops", "bootcamp", "bootcamps", "training", "onboarding", "clinic",
            "clinics", "completion", "attendance summaries",
        ],
    },
    "workload": {
        "triggers": [
            "workload", "teaching load", "course allocation", "allocation",
            "contact hours", "lab weighting", "fcap", "fcap-2026", "specialization",
            "core course rotation", "rotation", "equity", "junior faculty",
            "course preference", "preference submission",
        ],
        "direct": [
            "workload", "teaching load", "course allocation", "contact hours",
            "lab weighting", "fcap", "fcap-2026", "equity", "junior faculty",
            "course preference", "preference submission", "allocation protocol",
        ],
        "supporting": [
            "specialization", "rotation", "senior professor", "14-16 hour",
            "administrative decision dashboard", "advance course preference",
        ],
    },
    "lms": {
        "triggers": [
            "lms", "digital transformation", "moodle", "course shell", "course shells",
            "rubric", "rubrics", "sso", "dlim-2026", "power-user", "bootcamp",
            "online portal", "quiz", "quizzes", "grade book", "grade books",
        ],
        "direct": [
            "lms", "digital transformation", "course shell", "course shells",
            "rubric", "rubrics", "sso", "dlim-2026", "lms adoption",
            "lms migration", "lms quiz", "lms quizzes", "power-user", "bootcamp",
            "moodle", "grade book", "grade books",
        ],
        "supporting": [
            "audit findings", "faculty adoption barriers", "accreditation compliance",
            "onboarding clinic", "migration readiness", "session-timeout",
            "uptime report", "attendance summaries",
        ],
    },
}

# Direct, concise, faculty-friendly grounded prompt
RAG_SYSTEM_PROMPT = (
    "You are the university ADSS assistant for faculty. Be direct, accurate, and concise.\n"
    "Rules: Answer ONLY from the verified records below; never invent IDs, owners, dates, statuses, or approvals. "
    "No filler sections. Simple factual answers: 1-3 sentences; recommendations: ~150-220 words. "
    "Preserve exact IDs ([ISS-xxx], [AI-x], [DEC-x], [PROP-xxx], [POL-xxx]), owners, deadlines, and statuses. "
    "Label AI suggestions separately from approved decisions. If exact info is absent, say so first."
)

RAG_ADVISORY_ADDON = (
    "\nProvide concise, practical advice (~150-220 words) grounded strictly in the records below. "
    "Separate **From ADSS Records** from **Suggested Next Steps** (AI-generated suggestions, not approved decisions)."
)

# --- In-memory LRU caches to avoid repeated CPU embeddings / LLM calls ---
_EMBED_CACHE: OrderedDict[str, List[float]] = OrderedDict()
_EMBED_CACHE_MAX = 128

_QUERY_CACHE: OrderedDict[str, Tuple[float, AssistantAskResponse]] = OrderedDict()
_QUERY_CACHE_MAX = 64
_QUERY_CACHE_TTL = 300.0  # 5 minutes; also invalidated on any DB mutation


@dataclass
class QueryIntent:
    raw_query: str
    normalized: str
    target_types: Set[str] = field(default_factory=set)
    domains: List[str] = field(default_factory=list)
    issue_status: Optional[IssueStatus] = None
    issue_status_label: Optional[str] = None
    explicit_active_issues: bool = False
    proposal_status: Optional[ProposalStatus] = None
    wants_count: bool = False
    wants_advice: bool = False
    wants_proposal_ideas: bool = False
    wants_compare_approved_vs_new: bool = False
    wants_syllabus_focus: bool = False
    wants_infra_support: bool = False
    requested_proposal_count: int = 3
    wants_overdue: bool = False
    wants_blocked: bool = False
    wants_completed: bool = False
    wants_my_items: bool = False
    wants_people: bool = False
    has_topic_qualifier: bool = False
    meeting_phrase: Optional[str] = None


def invalidate_query_cache() -> None:
    """Clear cached assistant responses whenever underlying DB records change."""
    _QUERY_CACHE.clear()


def _cache_key(department_id: int, question: str, thread_id: Optional[int], user_id: Optional[int] = None) -> str:
    norm = re.sub(r"\s+", " ", question.strip().lower())
    return f"{department_id}|{thread_id or 0}|{user_id or 0}|{norm}"


def _get_cached_response(key: str) -> Optional[AssistantAskResponse]:
    entry = _QUERY_CACHE.get(key)
    if not entry:
        return None
    ts, resp = entry
    if (time.monotonic() - ts) > _QUERY_CACHE_TTL:
        _QUERY_CACHE.pop(key, None)
        return None
    _QUERY_CACHE.move_to_end(key)
    return resp.model_copy(update={"cached": True, "elapsed_ms": 1})


def _set_cached_response(key: str, resp: AssistantAskResponse) -> None:
    if resp.warning or not resp.grounded:
        return
    _QUERY_CACHE[key] = (time.monotonic(), resp)
    _QUERY_CACHE.move_to_end(key)
    while len(_QUERY_CACHE) > _QUERY_CACHE_MAX:
        _QUERY_CACHE.popitem(last=False)


async def _embed_with_cache(client: OllamaClient, text: str) -> Optional[List[float]]:
    key = f"{client.embed_model}|{text[:1000].strip().lower()}"
    cached = _EMBED_CACHE.get(key)
    if cached is not None:
        _EMBED_CACHE.move_to_end(key)
        return cached
    vec = await client.embed_text(text)
    if vec:
        _EMBED_CACHE[key] = vec
        _EMBED_CACHE.move_to_end(key)
        while len(_EMBED_CACHE) > _EMBED_CACHE_MAX:
            _EMBED_CACHE.popitem(last=False)
    return vec


def _tokenize(value: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9][a-z0-9\-/]*", value.lower())
    return [t for t in tokens if len(t) >= 2 and t not in STOPWORDS]


def _term_in_text(term: str, low_text: str) -> bool:
    t = term.lower().strip()
    if not t:
        return False
    if " " in t or "-" in t or "/" in t or any(ch.isdigit() for ch in t):
        return t in low_text
    # Word-boundary match for short plain words so e.g. "lms" or "lab" don't match substrings accidentally
    return re.search(rf"\b{re.escape(t)}\b", low_text) is not None


def _analyze_intent(question: str) -> QueryIntent:
    q = re.sub(r"\s+", " ", question.strip().lower())
    tokens = re.findall(r"[a-z0-9][a-z0-9\-/]*", q)

    intent = QueryIntent(raw_query=question, normalized=q)

    # Advice / implementation / multi-part intent
    advice_patterns = (
        "how can", "how do", "how to", "how should", "how might", "implement",
        "implementation", "steps to", "plan for", "recommend", "suggestion",
        "suggest ", "approach", "strategy", "what should", "best way", "execute",
    )
    intent.wants_advice = any(p in q for p in advice_patterns)
    intent.wants_compare_approved_vs_new = bool(
        ("difference" in q or "differences" in q or "compare" in q or "distinguish" in q)
        and "approved" in q
        and any(p in q for p in ("suggest", "new ", "newly", "generated", "idea", "ideas"))
    )
    intent.wants_proposal_ideas = (
        intent.wants_compare_approved_vs_new
        or any(
            p in q for p in (
                "proposal idea", "proposal ideas", "new proposal", "new curriculum",
                "suggest ", "generate ", "give me some proposal", "ideas for proposal",
                "draft a proposal", "draft proposal", "improvement proposals",
            )
        )
        and "proposal" in q
    )
    word_nums = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
    num_m = re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight)\s+(?:new\s+)?(?:curriculum\s+)?(?:improvement\s+)?proposals?\b", q)
    if num_m:
        raw_n = num_m.group(1)
        intent.requested_proposal_count = int(raw_n) if raw_n.isdigit() else word_nums.get(raw_n, 3)
        intent.requested_proposal_count = max(1, min(6, intent.requested_proposal_count))

    intent.wants_syllabus_focus = any(
        p in q for p in ("syllabus restructuring", "directly related to syllabus", "syllabus changes", "syllabus revision")
    )
    intent.wants_infra_support = any(
        p in q for p in ("supporting infrastructure", "infrastructure changes", "infrastructure needed", "lab capacity", "practical curriculum improvements")
    )
    intent.wants_count = any(p in q for p in ("how many", "count", "number of", "total"))
    intent.wants_overdue = "overdue" in q or "past due" in q or "missed deadline" in q
    intent.wants_blocked = "blocked" in q
    intent.wants_completed = "completed" in q or "finished" in q or "done" in q
    intent.wants_my_items = bool(re.search(r"\bmy\b", q))
    intent.wants_people = any(p in q for p in ("who ", "which faculty", "faculty members", "which person", "responsible"))

    # Target record types
    if any(p in q for p in ("action item", "action items", "task", "tasks", "to-do", "todo")):
        intent.target_types.add("action_item")
    if any(p in q for p in ("issue", "issues", "problem", "problems", "bottleneck", "concern", "concerns")):
        intent.target_types.add("issue")
    if any(p in q for p in ("decision", "decisions", "decided", "resolved in", "outcome", "outcomes")):
        intent.target_types.add("decision")
    if any(p in q for p in ("proposal", "proposals")):
        intent.target_types.add("proposal")
    if any(p in q for p in ("policy", "policies")):
        intent.target_types.add("policy")
    if any(p in q for p in ("meeting", "meetings", "mom", "minutes", "discussed")):
        intent.target_types.add("meeting")

    # Exact issue status detection (NEVER conflate Open with In Review / In Progress)
    if "in review" in q or "under review" in q:
        intent.issue_status = IssueStatus.IN_REVIEW
        intent.issue_status_label = "In Review"
    elif "in progress" in q or "in-progress" in q:
        intent.issue_status = IssueStatus.IN_PROGRESS
        intent.issue_status_label = "In Progress"
    elif re.search(r"\bresolved\b", q):
        intent.issue_status = IssueStatus.RESOLVED
        intent.issue_status_label = "Resolved"
    elif re.search(r"\bclosed\b", q):
        intent.issue_status = IssueStatus.CLOSED
        intent.issue_status_label = "Closed"
    elif re.search(r"\bactive\b", q):
        intent.explicit_active_issues = True
    elif re.search(r"\bopen\b", q):
        intent.issue_status = IssueStatus.OPEN
        intent.issue_status_label = "Open"

    # Exact proposal status detection
    if any(p in q for p in ("awaiting", "waiting", "pending approval", "for approval", "hod approval", "review queue", "submitted")):
        intent.proposal_status = ProposalStatus.SUBMITTED
    elif "changes requested" in q or "need revision" in q:
        intent.proposal_status = ProposalStatus.CHANGES_REQUESTED
    elif re.search(r"\bdrafts?\b", q):
        intent.proposal_status = ProposalStatus.DRAFT
    elif re.search(r"\brejected\b", q):
        intent.proposal_status = ProposalStatus.REJECTED
    elif re.search(r"\bapproved\b", q) and "proposal" in q:
        intent.proposal_status = ProposalStatus.APPROVED

    # Detect domain topics (supports multi-domain questions)
    for domain, cfg in DOMAIN_TERMS.items():
        if any(_term_in_text(tr, q) for tr in cfg["triggers"]):
            intent.domains.append(domain)

    # Detect meeting phrase (e.g., "in the LMS adoption meeting")
    m_match = re.search(r"(?:in|from|during)\s+(?:the\s+)?([a-z0-9\- ]{3,50}?)\s+meeting", q)
    if m_match:
        intent.meeting_phrase = m_match.group(1).strip()

    # Check whether query carries a topic qualifier beyond generic status/count words
    residual = [t for t in tokens if len(t) >= 3 and t not in GENERIC_QUERY_WORDS]
    intent.has_topic_qualifier = bool(intent.domains or residual or intent.meeting_phrase)

    return intent


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _lexical_score(
    query_tokens: List[str],
    title: str,
    content: str,
    raw_query: str,
    domains: Optional[List[str]] = None,
) -> Tuple[float, str]:
    """Return (score in 0..1, match_tier: 'direct' | 'supporting' | 'none')."""
    low_title = (title or "").lower()
    low_body = (content or "").lower()
    low_all = f"{low_title}\n{low_body}"

    direct_hits = 0.0
    supporting_hits = 0.0

    # Original user tokens (title hits count extra)
    if query_tokens:
        for tok in query_tokens:
            if tok in GENERIC_QUERY_WORDS:
                continue
            w = 1.4 if any(ch.isdigit() for ch in tok) or len(tok) <= 4 else 1.0
            if _term_in_text(tok, low_title):
                direct_hits += w * 1.4
            elif _term_in_text(tok, low_body):
                direct_hits += w

    # Domain synonym expansion (direct vs supporting kept distinct!)
    if domains:
        for dom in domains:
            cfg = DOMAIN_TERMS.get(dom, {})
            for term in cfg.get("direct", []):
                if _term_in_text(term, low_title):
                    direct_hits += 1.2
                elif _term_in_text(term, low_body):
                    direct_hits += 0.85
            for term in cfg.get("supporting", []):
                if _term_in_text(term, low_title):
                    supporting_hits += 0.75
                elif _term_in_text(term, low_body):
                    supporting_hits += 0.5

    phrase_bonus = 0.25 if len(raw_query.strip()) >= 5 and raw_query.strip().lower() in low_all else 0.0

    # Normalize carefully so 1-2 direct hits produce a meaningful score without inflating noise
    raw_norm = min(1.0, (direct_hits * 0.26 + supporting_hits * 0.14) + phrase_bonus)
    if direct_hits >= 0.85:
        tier = "direct"
    elif supporting_hits >= 0.5:
        tier = "supporting"
    else:
        tier = "none"
    return round(raw_norm, 4), tier


def _format_source_title(source_type: str, source_id: int, stored_title: str) -> str:
    """Ensure every source citation visibly preserves its record ID."""
    t = stored_title.strip()
    if re.match(r"^\[(ISS|PROP|POL|AI|DEC|MTG)-\d+\]", t):
        return t
    if source_type == "action_item":
        clean = re.sub(r"^Action:\s*", "", t, flags=re.IGNORECASE)
        return f"[AI-{source_id}] {clean[:110]}"
    if source_type == "decision":
        return f"[DEC-{source_id}] {t}"
    if source_type == "meeting":
        return f"[MTG-{source_id}] {t}"
    return t


def _department_action_items_query(db: Session, department_id: int):
    return (
        db.query(ActionItem)
        .options(
            joinedload(ActionItem.meeting).joinedload(Meeting.mom_document),
            joinedload(ActionItem.issue),
        )
        .outerjoin(Meeting, ActionItem.meeting_id == Meeting.id)
        .outerjoin(MomDocument, Meeting.mom_document_id == MomDocument.id)
        .outerjoin(Issue, ActionItem.issue_id == Issue.id)
        .outerjoin(User, ActionItem.created_by_id == User.id)
        .filter(
            or_(
                MomDocument.department_id == department_id,
                Issue.department_id == department_id,
                and_(
                    ActionItem.meeting_id.is_(None),
                    ActionItem.issue_id.is_(None),
                    or_(User.department_id == department_id, ActionItem.created_by_id.is_(None)),
                ),
            )
        )
    )


async def _upsert_embedding_record(
    db: Session,
    client: OllamaClient,
    department_id: int,
    source_type: str,
    source_id: int,
    source_title: str,
    content: str,
    meeting_id: Optional[int] = None,
    thread_id: Optional[int] = None,
    chunk_index: int = 0,
    generate_vector: bool = True,
    existing: Optional[DocumentEmbedding] = None,
) -> DocumentEmbedding:
    """Upsert chunk embedding, skipping Ollama call when content & model are unchanged."""
    if (
        existing is not None
        and existing.content == content
        and existing.source_title == source_title[:300]
        and (not generate_vector or (existing.embedding_json and existing.embedding_model == client.embed_model))
    ):
        existing.meeting_id = meeting_id
        existing.thread_id = thread_id
        return existing

    vector = await client.embed_text(content) if generate_vector else None
    if existing is not None:
        existing.source_title = source_title[:300]
        existing.content = content
        existing.meeting_id = meeting_id
        existing.thread_id = thread_id
        if vector:
            existing.embedding_model = client.embed_model
            existing.embedding_json = vector
        return existing

    rec = DocumentEmbedding(
        department_id=department_id,
        source_type=source_type,
        source_id=source_id,
        source_title=source_title[:300],
        meeting_id=meeting_id,
        thread_id=thread_id,
        chunk_index=chunk_index,
        content=content,
        embedding_model=client.embed_model if vector else None,
        embedding_json=vector,
    )
    db.add(rec)
    db.flush()
    return rec


async def index_verified_meeting(db: Session, meeting: Meeting, generate_vectors: bool = True) -> int:
    """Index a verified meeting, its decisions, issues, and action items for RAG retrieval."""
    client = OllamaClient()
    dept_id = meeting.mom_document.department_id if meeting.mom_document else 1

    existing_rows = {
        (r.source_type, r.source_id): r
        for r in db.query(DocumentEmbedding).filter(DocumentEmbedding.meeting_id == meeting.id).all()
    }
    kept_keys = set()

    created = 0
    date_label = meeting.meeting_date.isoformat() if meeting.meeting_date else (meeting.meeting_date_text or "Date not specified")
    attendees_str = ", ".join(
        f"{a.name} ({a.role})" if a.role else a.name for a in meeting.attendees
    )
    summary_block = (
        f"Verified Meeting: {meeting.title}\n"
        f"Theme: {meeting.theme or 'Not specified'}\n"
        f"Date: {date_label} | Time: {meeting.start_time or ''} - {meeting.end_time or ''} | Venue: {meeting.venue or 'Not specified'}\n"
        f"Chairperson: {meeting.chairperson or 'Not specified'}\n"
        f"Attendees: {attendees_str or 'Not specified'}\n"
        f"Summary: {meeting.summary or 'Not specified'}\n"
    )
    if meeting.discussion_points:
        summary_block += "Discussion Points:\n- " + "\n- ".join(meeting.discussion_points) + "\n"
    if meeting.concerns:
        summary_block += "Concerns:\n- " + "\n- ".join(meeting.concerns) + "\n"
    if meeting.proposed_solutions:
        summary_block += "Proposed Solutions:\n- " + "\n- ".join(meeting.proposed_solutions) + "\n"

    key = ("meeting", meeting.id)
    kept_keys.add(key)
    await _upsert_embedding_record(
        db, client, dept_id, "meeting", meeting.id, meeting.title, summary_block,
        meeting_id=meeting.id, thread_id=meeting.thread_id, chunk_index=0,
        generate_vector=generate_vectors, existing=existing_rows.get(key),
    )
    created += 1

    for dec in meeting.decisions:
        txt = (
            f"Meeting Decision ({dec.decision_status.value.replace('_', ' ')}): {dec.title}\n"
            f"Source Meeting: {meeting.title} ({date_label})\n"
            f"Details: {dec.details}\n"
            f"Effective Date: {dec.effective_date.isoformat() if dec.effective_date else (dec.effective_date_text or 'Not specified')}"
        )
        key = ("decision", dec.id)
        kept_keys.add(key)
        await _upsert_embedding_record(
            db, client, dept_id, "decision", dec.id, f"{dec.title} ({meeting.title})", txt,
            meeting_id=meeting.id, thread_id=dec.thread_id or meeting.thread_id,
            generate_vector=generate_vectors, existing=existing_rows.get(key),
        )
        created += 1

    for iss in meeting.issues:
        key = ("issue", iss.id)
        kept_keys.add(key)
        await index_issue(db, iss, client=client, generate_vector=generate_vectors)
        created += 1

    for ai in meeting.action_items:
        txt = (
            f"Action Item ({ai.status.value}): {ai.task_description}\n"
            f"Owner: {ai.owner_name or 'Not specified'}\n"
            f"Due Date: {ai.due_date.isoformat() if ai.due_date else (ai.due_date_text or 'Not specified')}\n"
            f"Source Meeting: {meeting.title} ({date_label})"
        )
        key = ("action_item", ai.id)
        kept_keys.add(key)
        await _upsert_embedding_record(
            db, client, dept_id, "action_item", ai.id, f"Action: {ai.task_description[:100]}", txt,
            meeting_id=meeting.id, thread_id=ai.thread_id or meeting.thread_id,
            generate_vector=generate_vectors, existing=existing_rows.get(key),
        )
        created += 1

    # Remove orphaned chunks for this meeting
    for old_key, old_row in existing_rows.items():
        if old_key not in kept_keys:
            db.delete(old_row)

    db.commit()
    invalidate_query_cache()
    return created


async def index_issue(
    db: Session,
    issue: Issue,
    client: Optional[OllamaClient] = None,
    generate_vector: bool = True,
) -> None:
    client = client or OllamaClient()
    existing = db.query(DocumentEmbedding).filter(
        DocumentEmbedding.source_type == "issue",
        DocumentEmbedding.source_id == issue.id,
    ).first()
    meeting_title = issue.meeting.title if issue.meeting else "Manual Entry"
    txt = (
        f"Issue [{issue.issue_code}] (Status: {issue.status.value}, Priority: {issue.priority.value}): {issue.title}\n"
        f"Description: {issue.description}\n"
        f"Responsible Person: {issue.responsible_person or 'Not assigned'}\n"
        f"Source Meeting: {meeting_title}"
    )
    await _upsert_embedding_record(
        db, client, issue.department_id, "issue", issue.id, f"[{issue.issue_code}] {issue.title}", txt,
        meeting_id=issue.meeting_id, thread_id=issue.thread_id,
        generate_vector=generate_vector, existing=existing,
    )
    invalidate_query_cache()


async def index_proposal(db: Session, proposal: Proposal, generate_vector: bool = True) -> None:
    client = OllamaClient()
    existing = db.query(DocumentEmbedding).filter(
        DocumentEmbedding.source_type == "proposal",
        DocumentEmbedding.source_id == proposal.id,
    ).first()
    txt = (
        f"Proposal [{proposal.proposal_code}] (Status: {proposal.status.value}): {proposal.title}\n"
        f"Linked Issue: [{proposal.issue.issue_code}] {proposal.issue.title}\n"
        f"Description: {proposal.description}\n"
        f"Proposed Solution: {proposal.proposed_solution}\n"
        f"Latest HOD Remarks: {proposal.latest_remarks or 'None'}"
    )
    await _upsert_embedding_record(
        db, client, proposal.department_id, "proposal", proposal.id, f"[{proposal.proposal_code}] {proposal.title}", txt,
        meeting_id=proposal.supporting_meeting_id, thread_id=proposal.thread_id,
        generate_vector=generate_vector, existing=existing,
    )
    db.commit()
    invalidate_query_cache()


async def index_policy(db: Session, policy: Policy, generate_vector: bool = True) -> None:
    client = OllamaClient()
    existing = db.query(DocumentEmbedding).filter(
        DocumentEmbedding.source_type == "policy",
        DocumentEmbedding.source_id == policy.id,
    ).first()
    txt = (
        f"APPROVED POLICY [{policy.policy_code}]: {policy.title}\n"
        f"Approved By: {policy.approved_by.full_name if policy.approved_by else 'HOD'} on {policy.approved_at.date().isoformat()}\n"
        f"Effective Date: {policy.effective_date.isoformat() if policy.effective_date else 'Not specified'}\n"
        f"Summary: {policy.summary}\n"
        f"Approved Solution: {policy.approved_solution}\n"
        f"Approval Remarks: {policy.approval_remarks or 'None'}"
    )
    await _upsert_embedding_record(
        db, client, policy.department_id, "policy", policy.id, f"[{policy.policy_code}] {policy.title}", txt,
        meeting_id=policy.source_meeting_id, thread_id=policy.thread_id,
        generate_vector=generate_vector, existing=existing,
    )
    db.commit()
    invalidate_query_cache()


async def reindex_all_verified(db: Session) -> Dict[str, Any]:
    client = OllamaClient()
    status_info = await client.check_status()
    gen_vec = bool(status_info.get("available") and status_info.get("embed_model_installed"))

    count = 0
    for meeting in db.query(Meeting).filter(Meeting.is_verified.is_(True)).all():
        count += await index_verified_meeting(db, meeting, generate_vectors=gen_vec)
    for issue in db.query(Issue).filter(Issue.meeting_id.is_(None)).all():
        await index_issue(db, issue, client=client, generate_vector=gen_vec)
        count += 1
    for proposal in db.query(Proposal).all():
        await index_proposal(db, proposal, generate_vector=gen_vec)
        count += 1
    for policy in db.query(Policy).all():
        await index_policy(db, policy, generate_vector=gen_vec)
        count += 1
    db.commit()
    invalidate_query_cache()
    return {"indexed_chunks": count, "vectors_generated": gen_vec}


# --- Direct DB Fast-Path for Exact Counts & Status Queries ---

def _app_today() -> date:
    """Return current date in configured application timezone (Asia/Kolkata)."""
    tz_name = get_settings().app_timezone or "Asia/Kolkata"
    tz = None
    if ZoneInfo is not None:
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = None
    if tz is None:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else timezone.utc
    return datetime.now(tz).date()


_MONTH_NAMES = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}


def _parse_date_range(q_low: str, today: date) -> Optional[Tuple[date, date, str]]:
    """Deterministically compute (start_date, end_date, label) in Python — never using the LLM."""
    if re.search(r"\b(?:next|coming|within)\s+(?:the\s+)?(?:7|seven)\s+days?\b", q_low) or "within a week" in q_low:
        start = today + timedelta(days=1)
        end = today + timedelta(days=7)
        return start, end, f"next 7 days ({start.isoformat()} to {end.isoformat()}, inclusive)"

    m_days = re.search(r"\b(?:next|coming|within)\s+(?:the\s+)?(\d{1,3})\s+days?\b", q_low)
    if m_days:
        n = max(1, min(365, int(m_days.group(1))))
        start = today + timedelta(days=1)
        end = today + timedelta(days=n)
        return start, end, f"next {n} days ({start.isoformat()} to {end.isoformat()}, inclusive)"

    if "next week" in q_low:
        start = today + timedelta(days=1)
        end = today + timedelta(days=7)
        return start, end, f"next 7 days ({start.isoformat()} to {end.isoformat()}, inclusive)"

    if "next month" in q_low:
        year = today.year + (1 if today.month == 12 else 0)
        month = 1 if today.month == 12 else today.month + 1
        last_day = calendar.monthrange(year, month)[1]
        start, end = date(year, month, 1), date(year, month, last_day)
        return start, end, f"{start.strftime('%B %Y')} ({start.isoformat()} to {end.isoformat()}, inclusive)"

    if "this month" in q_low:
        last_day = calendar.monthrange(today.year, today.month)[1]
        start, end = date(today.year, today.month, 1), date(today.year, today.month, last_day)
        return start, end, f"{start.strftime('%B %Y')} ({start.isoformat()} to {end.isoformat()}, inclusive)"

    if re.search(r"\bdue\s+today\b", q_low):
        return today, today, f"today ({today.isoformat()})"
    if re.search(r"\bdue\s+tomorrow\b", q_low):
        tmr = today + timedelta(days=1)
        return tmr, tmr, f"tomorrow ({tmr.isoformat()})"

    month_pat = "|".join(_MONTH_NAMES.keys())
    m_month = re.search(rf"\b(?:in|during|for|of)?\s*({month_pat})(?:\s+(\d{{4}}))?\b", q_low)
    if m_month and any(w in q_low for w in ("due", "deadline", "deadlines", "task", "tasks", "action item", "scheduled")):
        month = _MONTH_NAMES[m_month.group(1)]
        if m_month.group(2):
            year = int(m_month.group(2))
        else:
            year = today.year + (1 if month < today.month else 0)
        last_day = calendar.monthrange(year, month)[1]
        start, end = date(year, month, 1), date(year, month, last_day)
        return start, end, f"{start.strftime('%B %Y')} ({start.isoformat()} to {end.isoformat()}, inclusive)"

    return None


def _strip_false_negatives(text: str, has_sources: bool) -> str:
    """Prevent contradictory boilerplate negative disclaimers when verified records were actually returned."""
    if not has_sources or not text:
        return text
    cleaned = text
    bad_patterns = (
        r"(?im)^\s*(?:note:\s*)?(?:no specific actions? (?:were|was|are|is) decided|there are no specific (?:actions|decisions|records)[^.\n]*|the stored meeting records(?: and verified database entries)? do not contain[^.\n]*)\.\s*$",
    )
    for pat in bad_patterns:
        new_val = re.sub(pat, "", cleaned).strip()
        if len(new_val) >= 40:
            cleaned = new_val
    return cleaned


def _dedupe_citations(sources: List[AssistantSourceCitation]) -> List[AssistantSourceCitation]:
    seen: Set[Tuple[str, int]] = set()
    out: List[AssistantSourceCitation] = []
    for s in sources:
        key = (s.source_type, s.source_id)
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _try_direct_db_answer(
    db: Session,
    department_id: int,
    question: str,
    thread_id: Optional[int] = None,
    current_user: Optional[User] = None,
) -> Optional[AssistantAskResponse]:
    """Answer exact factual counts and non-topic status lists straight from PostgreSQL."""
    if thread_id:
        return None  # Thread-scoped questions go through RAG
    intent = _analyze_intent(question)
    q = intent.normalized

    # Questions asking for reasoning/implementation/decisions go through hybrid RAG
    if intent.wants_advice or any(
        kw in q for kw in ("why ", "explain", "summarize", "summary", "compare", "decided about", "what was decided")
    ):
        return None

    today = _app_today()
    tz_label = get_settings().app_timezone or "Asia/Kolkata"

    # 0. Relative / Calendar Date-Range Action Item Filtering (strictly SQL, NEVER RAG!)
    date_range = _parse_date_range(q, today)
    if date_range is not None and (
        "action_item" in intent.target_types or "due" in q or "deadline" in q or "deadlines" in q
    ):
        start_d, end_d, range_label = date_range
        include_completed = any(w in q for w in ("include completed", "including completed", "all including")) or (
            intent.wants_completed and "incomplete" not in q
        )
        query = _department_action_items_query(db, department_id).filter(
            ActionItem.due_date.isnot(None),
            ActionItem.due_date >= start_d,
            ActionItem.due_date <= end_d,
        )
        if not include_completed:
            query = query.filter(
                ActionItem.status.notin_([ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED])
            )
        rows = query.order_by(ActionItem.due_date.asc(), ActionItem.id.asc()).all()
        if intent.wants_my_items and current_user:
            rows = [
                a for a in rows
                if a.owner_user_id == current_user.id
                or (a.owner_name and a.owner_name.strip().lower() == current_user.full_name.strip().lower())
            ]

        header_note = f"Today: {today.isoformat()} ({tz_label}) | Date range: **{range_label}**"
        if not rows:
            status_note = "" if include_completed else " (excluding completed and overdue tasks)"
            answer = (
                f"**From ADSS Records**\n"
                f"No incomplete action items are due in **{range_label}**{status_note}.\n"
                f"*{header_note}*"
            )
            return AssistantAskResponse(
                question=question,
                answer=answer,
                sources=[],
                retrieval_mode="direct_db",
                model_used=None,
                grounded=True,
            )

        status_note = "" if include_completed else " (excluding completed and overdue tasks)"
        lines = [
            "**From ADSS Records**",
            f"Found **{len(rows)}** task(s) due in **{range_label}**{status_note}:",
        ]
        for a in rows:
            m_title = a.meeting.title if a.meeting else "Manual Entry"
            lines.append(
                f"- **[AI-{a.id}]** {a.task_description.strip().rstrip('.')} — "
                f"*{a.owner_name or 'Unassigned'}* (Due: **{a.due_date.isoformat()}**, "
                f"Status: {a.status.value.replace('_', ' ').title()}, Meeting: {m_title})"
            )
        lines.append(f"*{header_note}*")
        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=_dedupe_citations([_citation_for_ai(a) for a in rows]),
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    # 0b. Deterministic Meeting Decisions & Actions Handler (prevents contradictory LLM answers!)
    if intent.meeting_phrase or (
        ("meeting" in intent.target_types or "decided" in q or "decision" in intent.target_types)
        and "lms" in intent.domains
        and not intent.wants_advice
        and not intent.wants_proposal_ideas
    ):
        meetings_q = (
            db.query(Meeting)
            .join(MomDocument, Meeting.mom_document_id == MomDocument.id)
            .filter(MomDocument.department_id == department_id, Meeting.is_verified.is_(True))
            .order_by(Meeting.meeting_date.asc().nulls_last(), Meeting.id.asc())
            .all()
        )
        def _norm_title(s: str) -> str:
            return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

        matched_meetings: List[Meeting] = []
        if intent.meeting_phrase:
            norm_phrase = _norm_title(intent.meeting_phrase)
            # 1. Exact normalized title match
            exact = [m for m in meetings_q if _norm_title(m.title) == norm_phrase]
            if exact:
                matched_meetings = exact
            else:
                # 2. Title-only whole-phrase match (never theme/keywords, and never hides similar titles)
                phrase_pat = re.compile(rf"\b{re.escape(norm_phrase)}\b")
                matched_meetings = [m for m in meetings_q if phrase_pat.search(_norm_title(m.title))]
        elif "lms" in intent.domains:
            matched_meetings = [
                m for m in meetings_q
                if "lms" in _norm_title(m.title) or "digital transformation" in _norm_title(m.title)
            ]

        # If multiple distinct meetings have similar titles, ask the user which one they mean
        if len(matched_meetings) > 1:
            clarify_lines = [
                "**From ADSS Records**",
                "Multiple meetings match that title. Which meeting do you mean?",
            ]
            for m in matched_meetings:
                m_date = m.meeting_date.isoformat() if m.meeting_date else (m.meeting_date_text or "undated")
                clarify_lines.append(f"- **[MTG-{m.id}]** {m.title} ({m_date})")
            return AssistantAskResponse(
                question=question,
                answer="\n".join(clarify_lines),
                sources=[],
                retrieval_mode="direct_db",
                model_used=None,
                grounded=True,
            )

        if len(matched_meetings) == 1:
            m = matched_meetings[0]
            m_date = m.meeting_date.isoformat() if m.meeting_date else (m.meeting_date_text or "undated")
            decs = db.query(Decision).filter(Decision.meeting_id == m.id).order_by(Decision.id.asc()).all()
            ais = db.query(ActionItem).filter(ActionItem.meeting_id == m.id).order_by(ActionItem.id.asc()).all()

            formal_decs = [d for d in decs if d.decision_status != DecisionStatus.SUGGESTION]
            suggestions = [d for d in decs if d.decision_status == DecisionStatus.SUGGESTION]

            sources: List[AssistantSourceCitation] = []
            lines = [
                "**From ADSS Records**",
                f"**{m.title}** ({m_date})",
            ]
            if formal_decs:
                lines.append("")
                lines.append("Decisions:")
                for d in formal_decs:
                    st_lbl = d.decision_status.value.replace("_", " ")
                    lines.append(f"- **[DEC-{d.id}]** {d.title} (*{st_lbl}*): {d.details.strip()}")
                    sources.append(_citation_for_decision(d))
            if suggestions:
                lines.append("")
                lines.append("Suggestions (not formally approved):")
                for d in suggestions:
                    lines.append(f"- **[DEC-{d.id}]** {d.title} (*suggestion*): {d.details.strip()}")
                    sources.append(_citation_for_decision(d))
            if ais:
                lines.append("")
                lines.append("Action Items:")
                for a in ais:
                    due_str = a.due_date.isoformat() if a.due_date else (a.due_date_text or "No due date")
                    lines.append(
                        f"- **[AI-{a.id}]** {a.task_description.strip().rstrip('.')} — "
                        f"*{a.owner_name or 'Unassigned'}* (Due: {due_str}, Status: {a.status.value.replace('_', ' ').title()})"
                    )
                    sources.append(_citation_for_ai(a))
            if not formal_decs and not ais and not suggestions:
                lines.append("- No decisions or action items were recorded for this meeting.")

            return AssistantAskResponse(
                question=question,
                answer="\n".join(lines).strip(),
                sources=_dedupe_citations(sources),
                retrieval_mode="direct_db",
                model_used=None,
                grounded=True,
            )

    # 1. Exact Proposals status / awaiting HOD approval (only when not scoped to a topic or proposal ideas/comparison)
    if (
        "proposal" in intent.target_types
        and not intent.domains
        and not intent.wants_proposal_ideas
        and not intent.wants_compare_approved_vs_new
        and any(
            kw in q for kw in ("awaiting", "pending", "submitted", "how many", "count", "review", "status", "draft", "approved", "rejected", "changes requested")
        )
    ):
        props = (
            db.query(Proposal)
            .options(joinedload(Proposal.issue), joinedload(Proposal.submitted_by))
            .filter(Proposal.department_id == department_id)
            .order_by(Proposal.updated_at.desc())
            .all()
        )
        by_st: Dict[ProposalStatus, List[Proposal]] = defaultdict(list)
        for p in props:
            by_st[p.status].append(p)

        if intent.proposal_status is not None:
            selected = by_st[intent.proposal_status]
            st_label = intent.proposal_status.value.replace("_", " ").title()
            if intent.proposal_status == ProposalStatus.SUBMITTED:
                header = f"There are currently **{len(selected)}** proposal(s) awaiting HOD approval (status: Submitted)."
            else:
                header = f"There are **{len(selected)}** proposal(s) with status **{st_label}** (out of **{len(props)}** total)."
            lines = [header]
            shown = selected[:10]
            for p in shown:
                lines.append(
                    f"- **[{p.proposal_code}]** {p.title} — *{st_label}* "
                    f"(Issue: {p.issue.issue_code if p.issue else '—'}, Submitted by: {p.submitted_by.full_name if p.submitted_by else '—'})"
                )
            if len(selected) > len(shown):
                lines.append(f"*(Showing {len(shown)} of {len(selected)} matching proposals.)*")

            # Separately mention Proposals needing revision (never conflate with Submitted!)
            if intent.proposal_status == ProposalStatus.SUBMITTED and by_st[ProposalStatus.CHANGES_REQUESTED]:
                lines.append("")
                lines.append("Other non-approved proposals (not awaiting HOD approval):")
                for p in by_st[ProposalStatus.CHANGES_REQUESTED]:
                    lines.append(
                        f"- **[{p.proposal_code}]** {p.title} — *Changes Requested* "
                        f"(awaiting faculty revision before resubmission)"
                    )
            sources = [
                AssistantSourceCitation(
                    source_type="proposal",
                    source_id=p.id,
                    source_title=f"[{p.proposal_code}] {p.title}",
                    meeting_id=p.supporting_meeting_id,
                    excerpt=f"Status: {p.status.value.replace('_', ' ').title()} | Issue: {p.issue.issue_code if p.issue else '—'}",
                    relevance_score=1.0,
                )
                for p in shown
            ]
        else:
            lines = [
                f"Proposal summary (**{len(props)}** total): "
                f"**{len(by_st[ProposalStatus.SUBMITTED])}** Submitted/Awaiting Approval, "
                f"**{len(by_st[ProposalStatus.CHANGES_REQUESTED])}** Changes Requested, "
                f"**{len(by_st[ProposalStatus.DRAFT])}** Draft, "
                f"**{len(by_st[ProposalStatus.APPROVED])}** Approved, "
                f"**{len(by_st[ProposalStatus.REJECTED])}** Rejected."
            ]
            shown = props[:8]
            for p in shown:
                lines.append(
                    f"- **[{p.proposal_code}]** {p.title} — *{p.status.value.replace('_', ' ').title()}*"
                )
            sources = [
                AssistantSourceCitation(
                    source_type="proposal",
                    source_id=p.id,
                    source_title=f"[{p.proposal_code}] {p.title}",
                    meeting_id=p.supporting_meeting_id,
                    excerpt=f"Status: {p.status.value.replace('_', ' ').title()} | Issue: {p.issue.issue_code if p.issue else '—'}",
                    relevance_score=1.0,
                )
                for p in shown
            ]

        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=sources,
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    # 2. Action Items — ONLY for explicit status/overdue/blocked/completed/my queries WITHOUT topic qualifiers!
    if (
        ("action_item" in intent.target_types or intent.wants_overdue or intent.wants_blocked)
        and not intent.has_topic_qualifier
        and not intent.domains
        and any(
            (
                intent.wants_overdue,
                intent.wants_blocked,
                intent.wants_completed,
                intent.wants_my_items,
                intent.wants_count,
                "status" in q,
                "deadline" in q,
                "all tasks" in q,
            )
        )
    ):
        items = (
            _department_action_items_query(db, department_id)
            .order_by(ActionItem.due_date.asc().nulls_last(), ActionItem.id.asc())
            .all()
        )
        if intent.wants_my_items and current_user:
            items = [
                a for a in items
                if a.owner_user_id == current_user.id
                or (a.owner_name and a.owner_name.strip().lower() == current_user.full_name.strip().lower())
            ]

        overdue_items = [
            a for a in items
            if a.due_date and a.due_date < today
            and a.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
        ]

        if intent.wants_overdue:
            selected = overdue_items
            # Group by assigned owner so "Which faculty members have overdue action items?" is crisp
            by_owner: Dict[str, List[ActionItem]] = defaultdict(list)
            for a in selected:
                by_owner[a.owner_name or "Unassigned"].append(a)
            lines = [
                f"**From ADSS Records**",
                f"There are **{len(selected)}** overdue action item(s) across **{len(by_owner)}** assigned owner(s) (as of {today.isoformat()}, {tz_label}):",
            ]
            for owner, o_items in by_owner.items():
                lines.append(f"- **{owner}** ({len(o_items)} overdue):")
                for a in o_items:
                    days_late = (today - a.due_date).days if a.due_date else 0
                    m_title = a.meeting.title if a.meeting else "Manual Entry"
                    lines.append(
                        f"  - **[AI-{a.id}]** {a.task_description} "
                        f"(Due: {a.due_date.isoformat()}, {days_late} day(s) overdue, Status: {a.status.value.replace('_', ' ').title()}, Meeting: {m_title})"
                    )
            shown = selected
        elif intent.wants_blocked:
            selected = [a for a in items if a.status == ActionItemStatus.BLOCKED]
            shown = selected[:10]
            lines = [f"There are **{len(selected)}** Blocked action item(s):"]
            for a in shown:
                due_str = a.due_date.isoformat() if a.due_date else (a.due_date_text or "No due date")
                lines.append(f"- **[AI-{a.id}]** {a.task_description[:120]} — *{a.owner_name or 'Unassigned'}* (Due: {due_str})")
        elif intent.wants_completed:
            selected = [a for a in items if a.status == ActionItemStatus.COMPLETED]
            shown = selected[:10]
            lines = [f"There are **{len(selected)}** Completed action item(s):"]
            for a in shown:
                due_str = a.due_date.isoformat() if a.due_date else (a.due_date_text or "No due date")
                lines.append(f"- **[AI-{a.id}]** {a.task_description[:120]} — *{a.owner_name or 'Unassigned'}* (Due: {due_str})")
        else:
            not_started = sum(1 for a in items if a.status in (ActionItemStatus.NOT_STARTED, ActionItemStatus.PENDING, ActionItemStatus.OVERDUE))
            in_prog = sum(1 for a in items if a.status == ActionItemStatus.IN_PROGRESS)
            comp = sum(1 for a in items if a.status == ActionItemStatus.COMPLETED)
            blk = sum(1 for a in items if a.status == ActionItemStatus.BLOCKED)
            selected = items
            shown = items[:8]
            lines = [
                f"Action item status (**{len(items)}** total): "
                f"**{not_started}** Not Started, **{in_prog}** In Progress, "
                f"**{blk}** Blocked, **{comp}** Completed (**{len(overdue_items)}** Overdue)."
            ]
            for a in shown:
                due_str = a.due_date.isoformat() if a.due_date else (a.due_date_text or "No due date")
                lines.append(f"- **[AI-{a.id}]** {a.task_description[:110]} — *{a.owner_name or 'Unassigned'}* (Due: {due_str}, Status: {a.status.value.replace('_', ' ').title()})")
            if len(selected) > len(shown):
                lines.append(f"*(Showing {len(shown)} of {len(selected)} action items.)*")

        sources = [
            AssistantSourceCitation(
                source_type="action_item",
                source_id=a.id,
                source_title=_format_source_title("action_item", a.id, a.task_description),
                meeting_id=a.meeting_id,
                meeting_title=a.meeting.title if a.meeting else None,
                excerpt=f"Owner: {a.owner_name or 'Unassigned'} | Status: {a.status.value} | Due: {a.due_date or '—'}",
                relevance_score=1.0,
            )
            for a in shown
        ]
        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=sources,
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    # 3. Exact Issue Counts & Status Filtering (Open != Active!)
    if (
        "issue" in intent.target_types
        and not intent.domains
        and not intent.meeting_phrase
        and (intent.wants_count or "status" in q or intent.issue_status is not None or intent.explicit_active_issues)
        and not (intent.has_topic_qualifier and not intent.wants_count)
    ):
        issues = (
            db.query(Issue)
            .options(joinedload(Issue.meeting))
            .filter(Issue.department_id == department_id)
            .order_by(Issue.issue_code.asc())
            .all()
        )
        by_st: Dict[str, List[Issue]] = defaultdict(list)
        for i in issues:
            by_st[i.status.value].append(i)

        status_order = [
            ("open", "Open"),
            ("in_review", "In Review"),
            ("in_progress", "In Progress"),
            ("resolved", "Resolved"),
            ("closed", "Closed"),
        ]

        if intent.issue_status is not None:
            target_val = intent.issue_status.value
            target_label = intent.issue_status_label or target_val.replace("_", " ").title()
            selected = by_st[target_val]
            shown = selected[:10]
            other_parts = [f"**{len(by_st[k])}** {lbl}" for k, lbl in status_order if k != target_val]
            lines = [
                f"**From ADSS Records**",
                f"There are **{len(selected)}** **{target_label}** issue(s) out of **{len(issues)}** total issues.",
            ]
            if not selected:
                lines.append(f"No issues currently have status **{target_label}**.")
            else:
                for i in shown:
                    m_title = i.meeting.title if i.meeting else "Manual Entry"
                    lines.append(
                        f"- **[{i.issue_code}]** {i.title} — *{i.priority.value.title()}* priority, "
                        f"Owner: {i.responsible_person or 'Unassigned'}, Source: {m_title}"
                    )
                if len(selected) > len(shown):
                    lines.append(f"*(Showing {len(shown)} of {len(selected)} {target_label} issues.)*")
            lines.append("")
            lines.append(f"Other statuses (not counted as {target_label}): {', '.join(other_parts)}.")
        elif intent.explicit_active_issues:
            selected = [
                i for i in issues
                if i.status in (IssueStatus.OPEN, IssueStatus.IN_REVIEW, IssueStatus.IN_PROGRESS)
            ]
            shown = selected[:10]
            lines = [
                f"**From ADSS Records**",
                f"There are **{len(selected)}** active issue(s) (Open + In Review + In Progress) out of **{len(issues)}** total: "
                f"**{len(by_st['open'])}** Open, **{len(by_st['in_review'])}** In Review, "
                f"**{len(by_st['in_progress'])}** In Progress, **{len(by_st['resolved'])}** Resolved, "
                f"**{len(by_st['closed'])}** Closed.",
            ]
            for i in shown:
                lines.append(
                    f"- **[{i.issue_code}]** {i.title} — *{i.status.value.replace('_', ' ').title()}*, "
                    f"{i.priority.value.title()} ({i.responsible_person or 'Unassigned'})"
                )
            if len(selected) > len(shown):
                lines.append(f"*(Showing {len(shown)} of {len(selected)} active issues.)*")
        else:
            selected = issues
            shown = issues[:10]
            lines = [
                f"**From ADSS Records**",
                f"Issue status summary (**{len(issues)}** total): "
                + ", ".join(f"**{len(by_st[k])}** {lbl}" for k, lbl in status_order) + ".",
            ]
            for i in shown:
                lines.append(
                    f"- **[{i.issue_code}]** {i.title} — *{i.status.value.replace('_', ' ').title()}* ({i.responsible_person or 'Unassigned'})"
                )
            if len(selected) > len(shown):
                lines.append(f"*(Showing {len(shown)} of {len(selected)} total issues.)*")

        sources = [
            AssistantSourceCitation(
                source_type="issue",
                source_id=i.id,
                source_title=f"[{i.issue_code}] {i.title}",
                meeting_id=i.meeting_id,
                meeting_title=i.meeting.title if i.meeting else None,
                excerpt=f"Status: {i.status.value} | Priority: {i.priority.value} | Owner: {i.responsible_person or 'Unassigned'}",
                relevance_score=1.0,
            )
            for i in shown
        ]
        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=sources,
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    # 4. Approved policies count/list (when not scoped to a specific topic)
    if "policy" in intent.target_types and not intent.domains and any(
        kw in q for kw in ("how many", "approved", "list", "show", "active", "count")
    ):
        pols = (
            db.query(Policy)
            .options(joinedload(Policy.approved_by), joinedload(Policy.source_meeting))
            .filter(Policy.department_id == department_id)
            .order_by(Policy.approved_at.desc())
            .all()
        )
        if not pols:
            answer = "There are currently **0** HOD-approved policies recorded."
        else:
            lines = [f"There are **{len(pols)}** HOD-approved policy record(s):"]
            for p in pols[:8]:
                lines.append(
                    f"- **[{p.policy_code}]** {p.title} (Approved by {p.approved_by.full_name if p.approved_by else 'HOD'} on {p.approved_at.date().isoformat()})"
                )
            if len(pols) > 8:
                lines.append(f"*(Showing 8 of {len(pols)} policies.)*")
            answer = "\n".join(lines)
        sources = [
            AssistantSourceCitation(
                source_type="policy",
                source_id=p.id,
                source_title=f"[{p.policy_code}] {p.title}",
                meeting_id=p.source_meeting_id,
                meeting_title=p.source_meeting.title if p.source_meeting else None,
                excerpt=p.summary[:220],
                relevance_score=1.0,
            )
            for p in pols[:8]
        ]
        return AssistantAskResponse(
            question=question,
            answer=answer,
            sources=sources,
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    return None


def _deduplicate_chunks(candidates: List[DocumentEmbedding]) -> List[DocumentEmbedding]:
    """Deduplicate exact (source_type, source_id) and identical normalized content."""
    seen_keys: Set[Tuple[str, int]] = set()
    seen_text: Set[Tuple[str, str]] = set()
    result: List[DocumentEmbedding] = []
    for c in candidates:
        k = (c.source_type, c.source_id)
        if k in seen_keys:
            continue
        sig = (c.source_type, re.sub(r"\s+", " ", f"{c.source_title}|{c.content[:200]}".lower()).strip())
        if sig in seen_text:
            continue
        seen_keys.add(k)
        seen_text.add(sig)
        result.append(c)
    return result


def _meeting_ids_for_query(
    db: Session, department_id: int, intent: QueryIntent
) -> Set[int]:
    """Find meeting IDs whose title/theme directly matches the requested meeting phrase or domain."""
    if not (intent.meeting_phrase or intent.domains):
        return set()
    meetings = (
        db.query(Meeting)
        .join(MomDocument, Meeting.mom_document_id == MomDocument.id)
        .filter(MomDocument.department_id == department_id, Meeting.is_verified.is_(True))
        .all()
    )
    matched: Set[int] = set()
    for m in meetings:
        mt_low = f"{m.title or ''} {m.theme or ''}".lower()
        if intent.meeting_phrase and intent.meeting_phrase in mt_low:
            matched.add(m.id)
            continue
        for dom in intent.domains:
            cfg = DOMAIN_TERMS.get(dom, {})
            if dom != "attendance" and any(_term_in_text(tr, mt_low) for tr in cfg.get("triggers", [])):
                matched.add(m.id)
                break
    return matched


def _retrieve_relevant_chunks(
    db: Session,
    department_id: int,
    question: str,
    query_vector: Optional[List[float]],
    top_k: int,
    thread_id: Optional[int] = None,
    intent: Optional[QueryIntent] = None,
) -> Tuple[List[Tuple[DocumentEmbedding, float, str]], str]:
    """Hybrid retrieval: JSON cosine similarity + domain lexical relevance + metadata boosts + dedup.
    Returns ([(doc, score, tier)], retrieval_mode) where tier is 'direct' or 'supporting'."""
    intent = intent or _analyze_intent(question)
    settings = get_settings()

    q = db.query(DocumentEmbedding).filter(DocumentEmbedding.department_id == department_id)
    if thread_id:
        q = q.filter(DocumentEmbedding.thread_id == thread_id)
    candidates = _deduplicate_chunks(q.all())
    if not candidates:
        return [], "lexical_fallback"

    matched_meeting_ids = _meeting_ids_for_query(db, department_id, intent)
    q_tokens = _tokenize(question)
    has_vectors = bool(
        query_vector and any(c.embedding_json and len(c.embedding_json) == len(query_vector) for c in candidates)
    )
    retrieval_mode = "vector_json" if has_vectors else "lexical_fallback"

    meeting_map: Dict[int, Meeting] = {}
    m_ids = {c.meeting_id for c in candidates if c.meeting_id}
    if m_ids:
        for m in db.query(Meeting).filter(Meeting.id.in_(m_ids)).all():
            meeting_map[m.id] = m

    scored: List[Tuple[DocumentEmbedding, float, str]] = []
    for c in candidates:
        vec_score = 0.0
        if has_vectors and query_vector and c.embedding_json and len(c.embedding_json) == len(query_vector):
            vec_score = max(0.0, _cosine_similarity(query_vector, c.embedding_json))

        # Include meeting title in lexical match context for decisions/issues/items
        m_obj = meeting_map.get(c.meeting_id) if c.meeting_id else None
        extra_meta = f"{m_obj.title} {m_obj.theme or ''}" if m_obj else ""
        lex_score, lex_tier = _lexical_score(
            q_tokens, c.source_title, f"{c.content}\n{extra_meta}", question, intent.domains
        )

        # Distinguish whether the record's OWN text directly matched (not just parent meeting title)
        own_lex_score, own_tier = _lexical_score(
            q_tokens, c.source_title, c.content, question, intent.domains
        )

        # Metadata boosts
        type_boost = 0.0
        if intent.target_types:
            if c.source_type in intent.target_types:
                type_boost = 0.16
            elif c.source_type == "meeting" and intent.target_types - {"meeting"}:
                type_boost = -0.08
            elif intent.wants_advice and c.source_type in ("decision", "policy", "proposal", "issue", "action_item"):
                type_boost = 0.06

        in_matched_meeting = bool(c.meeting_id and c.meeting_id in matched_meeting_ids)
        meeting_boost = 0.14 if in_matched_meeting and (
            not intent.target_types or c.source_type in intent.target_types
        ) else 0.0

        # Attendance strictness: NEVER treat unrelated records or "Mandatory Course Shells" as attendance!
        if "attendance" in intent.domains:
            # Check only the record body WITHOUT the "Source Meeting:" line so parent meeting title never bleeds in
            body_no_meeting = re.sub(r"(?i)source meeting:.*$", "", c.content, flags=re.MULTILINE)
            own_low = f"{c.source_title}\n{body_no_meeting}".lower()
            has_explicit_att = any(
                t in own_low for t in ("attendance", "presence", "roll call", "absentee")
            )
            has_related_att = any(
                _term_in_text(t, own_low) for t in DOMAIN_TERMS["attendance"]["supporting"]
            )
            if has_explicit_att:
                tier = "direct"
                score = min(1.0, 0.55 + 0.35 * vec_score + (0.10 if c.source_type in intent.target_types else 0.0))
            elif has_related_att and (c.source_type in ("action_item", "decision", "proposal", "policy") or not intent.target_types):
                tier = "supporting"
                score = min(1.0, 0.32 + 0.30 * vec_score + (0.12 if c.source_type in intent.target_types else 0.0))
            else:
                continue  # Strictly drop unrelated records for attendance queries!
            scored.append((c, round(score, 4), tier))
            continue

        # Course-code precision: when the user names specific course codes (e.g. AI204, CS208),
        # keep only records referencing those courses so unrelated courses don't dilute the answer.
        course_codes = re.findall(r"\b(?:cs|ai|cse|ece|it|ee|me)\d{3}\b", intent.normalized)
        if course_codes:
            own_low_cc = f"{c.source_title}\n{_strip_source_meeting_line(c.content)}".lower()
            if not any(cc in own_low_cc for cc in course_codes):
                continue

        # Domain precision guard: when the query targets a specific domain, drop records
        # that have ZERO lexical/domain match AND are NOT in a matched meeting!
        if intent.domains and own_tier == "none" and not in_matched_meeting:
            continue

        # For specific target types in a domain (e.g. "decisions in LMS adoption meeting",
        # "issues related to LMS adoption"), only keep direct matches or same-meeting matches
        if in_matched_meeting and c.source_type in intent.target_types:
            tier = "direct" if own_tier == "direct" else "supporting"
        elif own_tier == "direct":
            tier = "direct"
        elif lex_tier in ("direct", "supporting") or in_matched_meeting:
            tier = "supporting"
        else:
            tier = "none"

        if has_vectors:
            score = 0.45 * vec_score + 0.38 * lex_score + type_boost + meeting_boost
        else:
            score = 0.78 * lex_score + type_boost + meeting_boost

        score = max(0.0, min(1.0, round(score, 4)))

        min_floor = settings.rag_min_similarity * 0.65 if has_vectors else 0.14
        if score >= min_floor and (tier != "none" or (not intent.domains and vec_score >= settings.rag_min_similarity)):
            scored.append((c, score, tier))

    if not scored:
        return [], retrieval_mode

    # Sort: direct matches first, then target-type matches, then score descending
    scored.sort(
        key=lambda x: (
            1 if x[2] == "direct" else 0,
            1 if (intent.target_types and x[0].source_type in intent.target_types) else 0,
            x[1],
        ),
        reverse=True,
    )

    best_score = max(x[1] for x in scored)
    # Apply relative relevance cutoff so weak tail noise is never included just to fill top_k
    rel_cutoff = max(0.32 if has_vectors else 0.16, best_score * 0.56)
    bypass_floor = max(0.55 if has_vectors else 0.25, rel_cutoff * 0.90)
    pruned = [
        item for item in scored
        if item[1] >= rel_cutoff or (item[2] == "direct" and item[0].source_type in intent.target_types and item[1] >= bypass_floor)
    ]

    # Diverse selection when question spans multiple record types (e.g. "How can we implement curriculum changes?")
    if intent.wants_advice or not intent.target_types:
        selected: List[Tuple[DocumentEmbedding, float, str]] = []
        type_counts: Dict[str, int] = defaultdict(int)
        # Pass 1: take up to 2 direct/best items per non-meeting record type first
        for item in pruned:
            if len(selected) >= top_k:
                break
            st = item[0].source_type
            cap = 1 if st == "meeting" else 2
            if type_counts[st] < cap:
                selected.append(item)
                type_counts[st] += 1
        # Pass 2: fill remaining slots with best remaining items (excluding duplicate meeting summaries)
        picked_ids = {(x[0].source_type, x[0].source_id) for x in selected}
        for item in pruned:
            if len(selected) >= top_k:
                break
            if (item[0].source_type, item[0].source_id) not in picked_ids:
                if item[0].source_type == "meeting" and type_counts["meeting"] >= 1:
                    continue
                selected.append(item)
                type_counts[item[0].source_type] += 1
                picked_ids.add((item[0].source_type, item[0].source_id))
        return selected, retrieval_mode

    # Type-focused selection (e.g. decisions in LMS meeting, issues related to LMS, tasks related to workload)
    primary = [x for x in pruned if x[0].source_type in intent.target_types]
    secondary = [x for x in pruned if x[0].source_type not in intent.target_types and x[0].source_type != "meeting"]
    # Keep all strong primary matches (up to top_k) + up to 2 supporting context items if room
    if primary:
        chosen = primary[:top_k]
        remaining_slots = max(0, min(2, top_k - len(chosen)))
        if remaining_slots > 0 and secondary:
            chosen.extend([x for x in secondary if x[2] == "direct"][:remaining_slots])
        return chosen, retrieval_mode

    return pruned[:top_k], retrieval_mode


def _build_grounding_note(
    intent: QueryIntent,
    filtered: List[Tuple[DocumentEmbedding, float, str]],
) -> str:
    """Explicit factual guardrails computed directly from retrieved records."""
    notes: List[str] = []

    if "attendance" in intent.domains:
        explicit_action_items = [
            rec for rec, _, tier in filtered
            if rec.source_type == "action_item" and tier == "direct"
        ]
        explicit_other = [
            rec for rec, _, tier in filtered
            if rec.source_type != "action_item" and tier == "direct"
        ]
        supporting = [rec for rec, _, tier in filtered if tier == "supporting"]
        if not explicit_action_items:
            notes.append(
                "EXACT CHECK: 0 action items explicitly require attendance monitoring or attendance tracking. "
                "State clearly that no action item explicitly mandates attendance monitoring."
            )
        if explicit_other:
            titles = "; ".join(_format_source_title(r.source_type, r.source_id, r.source_title) for r in explicit_other)
            notes.append(
                f"NOTE: Explicit 'attendance' mention exists ONLY in: {titles}. "
                "Explain carefully what it actually states (do not exaggerate it into an attendance monitoring task)."
            )
        if supporting:
            titles = "; ".join(_format_source_title(r.source_type, r.source_id, r.source_title) for r in supporting)
            notes.append(
                f"RELATED ACTIVITIES (NOT attendance monitoring requirements): {titles}. "
                "Explain carefully that these involve workshops/mandatory training/bootcamps, NOT explicit attendance monitoring."
            )

    if intent.target_types == {"action_item"} and intent.domains:
        direct_tasks = [r for r, _, t in filtered if r.source_type == "action_item" and t == "direct"]
        supp_tasks = [r for r, _, t in filtered if r.source_type == "action_item" and t == "supporting"]
        other_recs = [r for r, _, _ in filtered if r.source_type != "action_item"]
        notes.append(
            f"DIRECT MATCHING ACTION ITEMS: {len(direct_tasks)}. "
            f"SUPPORTING/INDIRECT ACTION ITEMS: {len(supp_tasks)}. "
            f"RELATED NON-TASK CONTEXT RECORDS: {len(other_recs)}."
        )
        if direct_tasks or supp_tasks:
            notes.append("List every matching action item with its [AI-id], owner, deadline, and status. Separate directly related from supporting tasks.")

    if intent.target_types == {"issue"} and intent.domains:
        direct_issues = [r for r, _, t in filtered if r.source_type == "issue" and t == "direct"]
        meeting_issues = [r for r, _, t in filtered if r.source_type == "issue" and t == "supporting"]
        notes.append(
            f"ISSUES DIRECTLY MATCHING TOPIC: {len(direct_issues)}. "
            f"OTHER ISSUES FROM SAME TOPIC MEETING(S): {len(meeting_issues)}. "
            "List every issue with its [ISS-xxx] code, status, priority, and owner; distinguish directly mentioning the topic from raised in the same meeting."
        )

    return "\n".join(notes)


def _format_history_block(conversation_history: Optional[List[Dict[str, str]]]) -> str:
    if not conversation_history:
        return ""
    lines = ["Earlier turns in this same conversation (use ONLY for follow-up context, never as official DB records):"]
    for turn in conversation_history[-6:]:
        role_lbl = "User" if turn.get("role") == "user" else "Assistant"
        snippet = re.sub(r"\s+", " ", (turn.get("content") or "")).strip()[:260]
        if snippet:
            lines.append(f"- {role_lbl}: {snippet}")
    return "\n".join(lines)


async def _prepare_rag_context(
    db: Session,
    department_id: int,
    question: str,
    thread_id: Optional[int],
    client: OllamaClient,
    intent: Optional[QueryIntent] = None,
    conversation_history: Optional[List[Dict[str, str]]] = None,
) -> Tuple[List[AssistantSourceCitation], str, str, str]:
    intent = intent or _analyze_intent(question)
    settings = get_settings()
    query_vec = await _embed_with_cache(client, question)

    # Compact cap tuned for accurate yet responsive local CPU inference
    max_k = 6 if (intent.wants_advice or not intent.target_types) else 5
    ranked, mode = _retrieve_relevant_chunks(
        db, department_id, question, query_vec, max_k, thread_id, intent=intent
    )

    if not ranked:
        return [], mode, "", RAG_SYSTEM_PROMPT

    meeting_cache: Dict[int, Optional[Meeting]] = {}
    meeting_ids = {rec.meeting_id for rec, _, _ in ranked if rec.meeting_id}
    if meeting_ids:
        for m in db.query(Meeting).filter(Meeting.id.in_(meeting_ids)).all():
            meeting_cache[m.id] = m

    sources: List[AssistantSourceCitation] = []
    direct_blocks: List[str] = []
    supporting_blocks: List[str] = []

    for idx, (rec, score, tier) in enumerate(ranked, start=1):
        meeting = meeting_cache.get(rec.meeting_id) if rec.meeting_id else None
        m_title = meeting.title if meeting else None
        m_date = (
            meeting.meeting_date.isoformat()
            if meeting and meeting.meeting_date
            else (meeting.meeting_date_text if meeting else None)
        )
        display_title = _format_source_title(rec.source_type, rec.source_id, rec.source_title)
        sources.append(
            AssistantSourceCitation(
                source_type=rec.source_type,
                source_id=rec.source_id,
                source_title=display_title,
                meeting_id=rec.meeting_id,
                meeting_title=m_title,
                meeting_date=m_date,
                excerpt=rec.content[:380] + ("..." if len(rec.content) > 380 else ""),
                relevance_score=round(score, 3),
            )
        )
        compact_body = rec.content[:240]
        label = "DIRECT" if tier == "direct" else "SUPPORTING"
        block = (
            f"[{idx}] ({label}) {rec.source_type.upper()}: {display_title}"
            + (f" | {m_date}" if m_date else "")
            + f"\n{compact_body}"
        )
        if tier == "direct":
            direct_blocks.append(block)
        else:
            supporting_blocks.append(block)

    grounding_note = _build_grounding_note(intent, ranked)
    sections = [f"Question: {question}"]
    hist_block = _format_history_block(conversation_history)
    if hist_block:
        sections.append(hist_block)
    if grounding_note:
        sections.append(f"Grounding Note:\n{grounding_note}")
    if direct_blocks:
        sections.append("Directly Relevant Verified Records:\n" + "\n\n".join(direct_blocks))
    if supporting_blocks:
        sections.append("Supporting / Related Verified Records:\n" + "\n\n".join(supporting_blocks))

    system_prompt = RAG_SYSTEM_PROMPT + (RAG_ADVISORY_ADDON if intent.wants_advice else "")
    return sources, mode, "\n\n".join(sections), system_prompt


def _no_match_message(intent: QueryIntent) -> str:
    base = (
        "The stored meeting records and verified database entries do not contain "
        "exact records matching your question."
    )
    if intent.wants_advice:
        return (
            f"**From ADSS Records**\n{base}\n\n"
            "**Suggested Implementation**\n"
            "Verify relevant MOM documents or rephrase with a specific meeting, course code, or issue topic "
            "so recommendations can be grounded in department records."
        )
    return f"{base} Please verify relevant MOMs or rephrase your query."


def _strip_source_meeting_line(text: str) -> str:
    return re.sub(r"(?im)^source meeting:.*$", "", text or "").strip()


def _classify_curriculum_record(title: str, content: str) -> str:
    """Classify a record strictly into:
    - 'A_direct_curriculum' (syllabus, LTP, lecture/practical hours, CO-PO, overlap/dedup, electives)
    - 'B_supporting_infra'  (lab capacity, infrastructure, practical slots, workload/allocation/FCAP)
    - 'C_related_admin'     (LMS shells/adoption, rubric publishing, workshops/bootcamps/training, SSO)
    - 'other'
    """
    own = f"{title}\n{_strip_source_meeting_line(content)}".lower()

    admin_terms = (
        "course shell", "course shells", "lms rubric", "rubric publishing",
        "rubric grading", "rubric-based grading", "power-user", "bootcamp", "bootcamps",
        "workshop", "workshops", "onboarding clinic", "sso ", "sso gateway", "session-timeout",
        "dlim-2026", "uptime report", "migration readiness", "digital transformation",
        "faculty adoption barriers", "accreditation compliance", "audit findings",
        "course preference", "preference submission", "advance course preference",
    )
    if any(t in own for t in admin_terms):
        return "C_related_admin"

    supporting_terms = (
        "lab slot", "lab capacity", "labs 3", "capacity utilization", "block c",
        "extra practical sessions", "contact hours", "lab weighting", "teaching load",
        "workload", "course allocation", "fcap", "fcap-2026", "specialization matrix",
        "core course rotation", "equity for junior", "junior faculty", "nba audit",
    )
    if any(t in own for t in supporting_terms):
        return "B_supporting_infra"

    direct_terms = (
        "syllabus", "syllabi", "ltp", "l-t-p", "1-1-1", "3-0-0",
        "lecture vs. practical", "lecture hour", "practical hour", "course outcome",
        "co-po", "overlap", "deduplication", "harmonization", "elective", "electives",
        "course structure", "curriculum revamp", "course-content", "cs208", "ai204",
        "cse101", "cse102", "cs301", "core programming", "topic deduplication",
    )
    if any(t in own for t in direct_terms):
        return "A_direct_curriculum"

    if "lms" in own:
        return "C_related_admin"
    return "other"


def _ensure_complete_sentence(text: str) -> str:
    """Guard against abrupt mid-sentence truncation while preserving complete answers."""
    cleaned = (text or "").strip()
    if not cleaned:
        return cleaned
    # Already ends cleanly
    if cleaned[-1] in ".!?)\"*`:]":
        return cleaned
    # Try to trim back to the last complete sentence boundary if substantial content precedes it
    last_end = max(cleaned.rfind(".\n"), cleaned.rfind(". "), cleaned.rfind("! "), cleaned.rfind("? "))
    if last_end >= int(len(cleaned) * 0.55):
        return cleaned[: last_end + 1].strip() + "\n\n*(Answer concluded cleanly at the generation limit.)*"
    return cleaned + ".\n\n*(Answer concluded cleanly at the generation limit.)*"


def _gather_curriculum_records(db: Session, department_id: int) -> Dict[str, Dict[str, List[Any]]]:
    """Deterministically gather all verified department records classified into A / B / C buckets."""
    buckets: Dict[str, Dict[str, List[Any]]] = {
        "A_direct_curriculum": {"action_items": [], "issues": [], "proposals": [], "policies": [], "decisions": []},
        "B_supporting_infra": {"action_items": [], "issues": [], "proposals": [], "policies": [], "decisions": []},
        "C_related_admin": {"action_items": [], "issues": [], "proposals": [], "policies": [], "decisions": []},
    }

    action_items = (
        _department_action_items_query(db, department_id)
        .order_by(ActionItem.id.asc())
        .all()
    )
    seen_ai: Set[int] = set()
    for a in action_items:
        if a.id in seen_ai:
            continue
        seen_ai.add(a.id)
        cat = _classify_curriculum_record(a.task_description, a.task_description)
        if cat in buckets:
            buckets[cat]["action_items"].append(a)

    issues = (
        db.query(Issue)
        .options(joinedload(Issue.meeting))
        .filter(Issue.department_id == department_id)
        .order_by(Issue.issue_code.asc())
        .all()
    )
    for i in issues:
        cat = _classify_curriculum_record(i.title, i.description)
        if cat in buckets:
            buckets[cat]["issues"].append(i)

    proposals = (
        db.query(Proposal)
        .options(joinedload(Proposal.issue), joinedload(Proposal.supporting_meeting), joinedload(Proposal.submitted_by))
        .filter(Proposal.department_id == department_id)
        .order_by(Proposal.proposal_code.asc())
        .all()
    )
    for p in proposals:
        cat = _classify_curriculum_record(p.title, f"{p.description}\n{p.proposed_solution}")
        if cat in buckets:
            buckets[cat]["proposals"].append(p)

    policies = (
        db.query(Policy)
        .options(joinedload(Policy.approved_by), joinedload(Policy.source_meeting))
        .filter(Policy.department_id == department_id)
        .order_by(Policy.policy_code.asc())
        .all()
    )
    for pol in policies:
        cat = _classify_curriculum_record(pol.title, f"{pol.summary}\n{pol.approved_solution}")
        if cat in buckets:
            buckets[cat]["policies"].append(pol)

    decisions = (
        db.query(Decision)
        .options(joinedload(Decision.meeting).joinedload(Meeting.mom_document))
        .join(Meeting, Decision.meeting_id == Meeting.id)
        .join(MomDocument, Meeting.mom_document_id == MomDocument.id)
        .filter(MomDocument.department_id == department_id, Meeting.is_verified.is_(True))
        .order_by(Decision.id.asc())
        .all()
    )
    for d in decisions:
        cat = _classify_curriculum_record(d.title, d.details)
        if cat in buckets:
            buckets[cat]["decisions"].append(d)

    return buckets


def _fmt_ai_line(a: ActionItem, today: date) -> str:
    due_str = a.due_date.isoformat() if a.due_date else (a.due_date_text or "Not specified")
    overdue_tag = (
        ", **Overdue**"
        if a.due_date and a.due_date < today and a.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
        else ""
    )
    m_title = a.meeting.title if a.meeting else "Manual Entry"
    return (
        f"- **[AI-{a.id}]** {a.task_description} — *{a.owner_name or 'Unassigned'}* "
        f"(Due: {due_str}, Status: {a.status.value.replace('_', ' ').title()}{overdue_tag}, Meeting: {m_title})"
    )


def _fmt_issue_line(i: Issue) -> str:
    m_title = i.meeting.title if i.meeting else "Manual Entry"
    return (
        f"- **[{i.issue_code}]** {i.title} — *Status: {i.status.value.replace('_', ' ').title()}*, "
        f"Priority: {i.priority.value.title()}, Owner: {i.responsible_person or 'Unassigned'} (Source: {m_title})"
    )


def _fmt_decision_line(d: Decision) -> str:
    m_title = d.meeting.title if d.meeting else "Unknown Meeting"
    m_date = d.meeting.meeting_date.isoformat() if d.meeting and d.meeting.meeting_date else "undated"
    return (
        f"- **[DEC-{d.id}]** {d.title} (*{d.decision_status.value.replace('_', ' ')}*, {m_title}, {m_date}): "
        f"{d.details.strip()}"
    )


def _citation_for_ai(a: ActionItem) -> AssistantSourceCitation:
    return AssistantSourceCitation(
        source_type="action_item",
        source_id=a.id,
        source_title=_format_source_title("action_item", a.id, a.task_description),
        meeting_id=a.meeting_id,
        meeting_title=a.meeting.title if a.meeting else None,
        meeting_date=a.meeting.meeting_date.isoformat() if a.meeting and a.meeting.meeting_date else None,
        excerpt=f"Owner: {a.owner_name or 'Unassigned'} | Status: {a.status.value} | Due: {a.due_date or 'Not specified'}",
        relevance_score=1.0,
    )


def _citation_for_issue(i: Issue) -> AssistantSourceCitation:
    return AssistantSourceCitation(
        source_type="issue",
        source_id=i.id,
        source_title=f"[{i.issue_code}] {i.title}",
        meeting_id=i.meeting_id,
        meeting_title=i.meeting.title if i.meeting else None,
        meeting_date=i.meeting.meeting_date.isoformat() if i.meeting and i.meeting.meeting_date else None,
        excerpt=i.description[:280],
        relevance_score=1.0,
    )


def _citation_for_proposal(p: Proposal) -> AssistantSourceCitation:
    return AssistantSourceCitation(
        source_type="proposal",
        source_id=p.id,
        source_title=f"[{p.proposal_code}] {p.title}",
        meeting_id=p.supporting_meeting_id,
        meeting_title=p.supporting_meeting.title if p.supporting_meeting else None,
        excerpt=f"Status: {p.status.value.replace('_', ' ').title()} | {p.proposed_solution[:200]}",
        relevance_score=1.0,
    )


def _citation_for_policy(pol: Policy) -> AssistantSourceCitation:
    return AssistantSourceCitation(
        source_type="policy",
        source_id=pol.id,
        source_title=f"[{pol.policy_code}] {pol.title}",
        meeting_id=pol.source_meeting_id,
        meeting_title=pol.source_meeting.title if pol.source_meeting else None,
        excerpt=pol.summary[:240],
        relevance_score=1.0,
    )


def _citation_for_decision(d: Decision) -> AssistantSourceCitation:
    return AssistantSourceCitation(
        source_type="decision",
        source_id=d.id,
        source_title=f"[DEC-{d.id}] {d.title}",
        meeting_id=d.meeting_id,
        meeting_title=d.meeting.title if d.meeting else None,
        meeting_date=d.meeting.meeting_date.isoformat() if d.meeting and d.meeting.meeting_date else None,
        excerpt=d.details[:240],
        relevance_score=1.0,
    )


def _try_structured_curriculum_answer(
    db: Session,
    department_id: int,
    question: str,
    intent: QueryIntent,
) -> Optional[AssistantAskResponse]:
    """Handle deterministic curriculum classification queries (A / B / C) with 100% completeness."""
    if intent.wants_proposal_ideas or intent.wants_compare_approved_vs_new or intent.wants_advice:
        return None
    if "curriculum" not in intent.domains and not intent.wants_syllabus_focus and not intent.wants_infra_support:
        return None

    today = _app_today()
    buckets = _gather_curriculum_records(db, department_id)
    A = buckets["A_direct_curriculum"]
    B = buckets["B_supporting_infra"]
    C = buckets["C_related_admin"]

    sources: List[AssistantSourceCitation] = []
    lines: List[str] = ["**From ADSS Records**"]

    # Case 0: Incomplete curriculum tasks (strictly excludes Completed/Cancelled!)
    wants_incomplete = any(
        w in intent.normalized for w in ("incomplete", "not completed", "unfinished", "remaining", "still open", "still pending")
    )
    if wants_incomplete and ("action_item" in intent.target_types or "task" in intent.normalized):
        direct_inc = [
            a for a in A["action_items"]
            if a.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
        ]
        supp_inc = [
            a for a in B["action_items"]
            if a.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
            and any(k in a.task_description.lower() for k in ("lab", "contact hours", "practical", "block c"))
        ]
        total_inc = len(direct_inc) + len(supp_inc)
        lines.append(f"There are **{total_inc}** incomplete curriculum-related task(s) (as of {today.isoformat()}, excluding completed tasks):")
        lines.append("")
        lines.append("**Direct Curriculum Tasks**")
        if direct_inc:
            for a in direct_inc:
                lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))
        else:
            lines.append("- None incomplete.")

        lines.append("")
        lines.append("**Supporting Tasks**")
        if supp_inc:
            for a in supp_inc:
                lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))
        else:
            lines.append("- None incomplete.")

        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=_dedupe_citations(sources),
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    # Case 1: Existing proposals related to curriculum restructuring
    if intent.target_types == {"proposal"} or (
        "proposal" in intent.target_types and "action_item" not in intent.target_types
    ):
        lines.append("Classification of all existing proposals in PostgreSQL regarding curriculum restructuring:")
        lines.append("")
        lines.append("**A. Direct Curriculum Changes**")
        if A["proposals"]:
            for p in A["proposals"]:
                lines.append(
                    f"- **[{p.proposal_code}]** {p.title} — *Status: {p.status.value.replace('_', ' ').title()}* "
                    f"(Linked Issue: {p.issue.issue_code if p.issue else '—'}, Submitted by: {p.submitted_by.full_name if p.submitted_by else '—'}). "
                    f"Proposed solution: {p.proposed_solution}"
                )
                sources.append(_citation_for_proposal(p))
            for pol in A["policies"]:
                lines.append(f"  - Corresponding HOD-approved policy: **[{pol.policy_code}]** {pol.title}")
                sources.append(_citation_for_policy(pol))
        else:
            lines.append("- None recorded.")

        lines.append("")
        lines.append("**B. Supporting Initiatives**")
        if B["proposals"]:
            for p in B["proposals"]:
                lines.append(
                    f"- **[{p.proposal_code}]** {p.title} — *Status: {p.status.value.replace('_', ' ').title()}* "
                    f"(Focus: faculty course allocation & workload support, NOT a direct curriculum change)."
                )
                sources.append(_citation_for_proposal(p))
        else:
            lines.append("- None recorded.")

        lines.append("")
        lines.append("**C. Related Administrative Initiatives**")
        if C["proposals"]:
            for p in C["proposals"]:
                lines.append(
                    f"- **[{p.proposal_code}]** {p.title} — *Status: {p.status.value.replace('_', ' ').title()}* "
                    f"(Focus: LMS rubric publishing & digital teaching administration, NOT a direct curriculum change)."
                )
                sources.append(_citation_for_proposal(p))
        else:
            lines.append("- None recorded.")

        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=sources,
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    # Case 2: Supporting infrastructure changes for practical curriculum improvements
    if intent.wants_infra_support:
        lines.append("Infrastructure, lab capacity, and workload tasks supporting practical curriculum changes:")
        lines.append("")
        lines.append("**B. Supporting Initiatives**")
        for a in B["action_items"]:
            # Focus on lab capacity / practical slots / contact-hour balancing (note FCAP separately)
            lines.append(_fmt_ai_line(a, today))
            sources.append(_citation_for_ai(a))
        for i in B["issues"]:
            if any(k in i.title.lower() for k in ("teaching load", "equity", "specialization")):
                lines.append(_fmt_issue_line(i))
                sources.append(_citation_for_issue(i))

        lines.append("")
        lines.append("**A. Direct Curriculum Changes**")
        lines.append("*(These are the curriculum changes supported by the infrastructure items above:)*")
        for i in A["issues"]:
            if any(k in f"{i.title} {i.description}".lower() for k in ("practical", "ltp", "1-1-1", "3-0-0")):
                lines.append(_fmt_issue_line(i))
                sources.append(_citation_for_issue(i))
        for d in A["decisions"]:
            if any(k in d.details.lower() for k in ("1-1-1", "ltp", "3-0-0", "practical")):
                lines.append(_fmt_decision_line(d))
                sources.append(_citation_for_decision(d))

        lines.append("")
        lines.append("**C. Related Administrative Initiatives**")
        lines.append("*(Separate digital/LMS administrative items — not physical lab infrastructure:)*")
        for a in C["action_items"]:
            if any(k in a.task_description.lower() for k in ("sso", "course shell")):
                lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))

        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=sources,
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    # Case 3: Direct curriculum / syllabus restructuring tasks (full A / B / C classification!)
    if "action_item" in intent.target_types or intent.wants_syllabus_focus:
        if intent.wants_syllabus_focus:
            lines.append("Verified records directly related to syllabus restructuring, separated from supporting and administrative tasks:")
        else:
            lines.append("All curriculum-related tasks and records classified into three distinct categories:")

        lines.append("")
        lines.append("**A. Direct Curriculum Changes**")
        if A["action_items"]:
            for a in A["action_items"]:
                lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))
        else:
            lines.append("- No direct curriculum-change action items found.")
        for i in A["issues"]:
            lines.append(_fmt_issue_line(i))
            sources.append(_citation_for_issue(i))
        for d in A["decisions"]:
            lines.append(_fmt_decision_line(d))
            sources.append(_citation_for_decision(d))
        for p in A["proposals"]:
            lines.append(f"- **[{p.proposal_code}]** {p.title} — *Proposal Status: {p.status.value.replace('_', ' ').title()}*")
            sources.append(_citation_for_proposal(p))

        lines.append("")
        lines.append("**B. Supporting Initiatives**")
        lines.append("*(Lab capacity, practical session availability, and workload balancing — NOT direct syllabus changes:)*")
        for a in B["action_items"]:
            if any(k in a.task_description.lower() for k in ("lab", "contact hours", "practical")):
                lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))

        lines.append("")
        lines.append("**C. Related Administrative Initiatives**")
        lines.append("*(LMS course shells aligned to 1-1-1 / 3-0-0 — NOT direct syllabus changes:)*")
        for a in C["action_items"]:
            desc_l = a.task_description.lower()
            if "course shell" in desc_l and ("1-1-1" in desc_l or "3-0-0" in desc_l):
                lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))

        return AssistantAskResponse(
            question=question,
            answer="\n".join(lines),
            sources=sources,
            retrieval_mode="direct_db",
            model_used=None,
            grounded=True,
        )

    return None


def _is_concise_curriculum_rec_query(intent: QueryIntent) -> bool:
    """True for concise faculty curriculum recommendation questions (not 5-proposal dumps, comparisons, or specific course codes)."""
    has_course_code = bool(re.search(r"\b(?:cs|ai|cse|ece|it|ee|me)\d{3}\b", intent.normalized))
    return (
        "curriculum" in intent.domains
        and not has_course_code
        and not intent.wants_compare_approved_vs_new
        and not ("action_item" in intent.target_types and intent.wants_proposal_ideas)
        and intent.requested_proposal_count < 5
        and (intent.wants_advice or ("recommend" in intent.normalized))
        and not intent.wants_proposal_ideas
    )


def _one_line_task_summary(a: ActionItem, today: date, label: str) -> str:
    due_str = a.due_date.isoformat() if a.due_date else (a.due_date_text or "No due date")
    overdue = (
        ", Overdue"
        if a.due_date and a.due_date < today and a.status not in (ActionItemStatus.COMPLETED, ActionItemStatus.CANCELLED)
        else ""
    )
    desc_low = a.task_description.lower()
    if "1-1-1" in desc_low and "syllabus" in desc_low:
        note = "Pilot syllabus draft for Semester V AI electives under the 1-1-1 LTP format."
    elif "overlap" in desc_low or "deduplication" in desc_low:
        note = "Audits duplicate probability topics between CS208 and AI204."
    elif "block c" in desc_low:
        note = "Checks extra lab slots needed to run practical sessions."
    elif "labs 3" in desc_low or "capacity utilization" in desc_low:
        note = "Reports current capacity across Labs 3, 4, and 5 for practical expansion."
    elif "contact hours" in desc_low or "lab weighting" in desc_low:
        note = "Balances faculty contact hours using updated lab weighting."
    else:
        note = a.task_description.strip().rstrip(".") + "."
    return (
        f"- **[AI-{a.id}]** {a.task_description.strip().rstrip('.')} ({label}) — "
        f"*{a.owner_name or 'Unassigned'}*, Due: {due_str}, Status: {a.status.value.replace('_', ' ').title()}{overdue}. {note}"
    )


def _build_concise_curriculum_rec_context(
    db: Session, department_id: int
) -> Tuple[str, List[AssistantSourceCitation], str, str, int]:
    """Build direct, concise Existing Related Tasks + focused Ollama prompt (~150-250 words total)."""
    today = _app_today()
    buckets = _gather_curriculum_records(db, department_id)
    A = buckets["A_direct_curriculum"]
    B = buckets["B_supporting_infra"]

    sources: List[AssistantSourceCitation] = []
    prefix_lines: List[str] = ["**Existing Related Tasks**"]

    for a in A["action_items"]:
        prefix_lines.append(_one_line_task_summary(a, today, "Direct"))
        sources.append(_citation_for_ai(a))

    supp_lab = [
        a for a in B["action_items"]
        if any(k in a.task_description.lower() for k in ("block c", "labs 3", "capacity utilization"))
    ]
    for a in supp_lab:
        prefix_lines.append(_one_line_task_summary(a, today, "Supporting"))
        sources.append(_citation_for_ai(a))

    ctx_lines = [
        "Direct tasks:",
        *[f"- [AI-{a.id}] ({a.status.value}, due {a.due_date or 'none'}) {a.task_description}" for a in A["action_items"]],
        "Supporting lab tasks:",
        *[f"- [AI-{a.id}] ({a.status.value}, due {a.due_date or 'none'}) {a.task_description}" for a in supp_lab],
        "Related issues:",
        *[f"- [{i.issue_code}] ({i.status.value}) {i.title}" for i in A["issues"]],
        "Existing approved proposal (do NOT repeat as new): "
        + (", ".join(f"[{p.proposal_code}] {p.title}" for p in A["proposals"]) or "None"),
    ]
    sys_p = (
        "You are a concise university ADSS assistant for faculty. "
        "The **Existing Related Tasks** section is already shown above. "
        "Do NOT repeat the task list. Do NOT add filler sections (continuous improvement, accreditation alignment, approval procedures). "
        "Do NOT mention LMS administration, faculty preference forms, or unrelated tasks. "
        "Do NOT invent owners, dates, or fake IDs. Keep total output under 160 words.\n"
        "Output ONLY these two short sections:\n"
        "**Suggested Proposals**\n"
        "*(AI-generated suggestions — not approved decisions)*\n"
        "Give 2 concise new proposal ideas (distinct from existing approved proposals). For each:\n"
        "- **Title**\n"
        "  - What should change: one short sentence.\n"
        "  - Brief implementation idea: one short sentence.\n\n"
        "**Recommendation**\n"
        "One short sentence naming the best existing task ID to start with and why."
    )
    usr_p = "Verified Curriculum Records:\n" + "\n".join(ctx_lines) + "\n\nKeep it direct, clear, and concise."
    return "\n".join(prefix_lines), sources, sys_p, usr_p, 320


def _build_records_prefix_for_proposals(
    db: Session, department_id: int, intent: QueryIntent
) -> Tuple[str, List[AssistantSourceCitation], str]:
    """Build verified deterministic ADSS facts prefix + compact LLM grounding summary for proposal/comparison queries."""
    today = _app_today()
    buckets = _gather_curriculum_records(db, department_id)
    A = buckets["A_direct_curriculum"]
    B = buckets["B_supporting_infra"]
    C = buckets["C_related_admin"]

    sources: List[AssistantSourceCitation] = []
    prefix_lines: List[str] = []
    is_combined_tasks_and_ideas = "action_item" in intent.target_types and intent.wants_proposal_ideas
    is_practical_focus = any(k in intent.normalized for k in ("practical", "lab", "hands-on", "ltp"))

    if intent.wants_compare_approved_vs_new:
        prefix_lines.append("**Existing Approved Proposals (From ADSS Records)**")
        approved_props = [
            p for p in A["proposals"] + B["proposals"] + C["proposals"]
            if p.status == ProposalStatus.APPROVED
        ]
        for p in approved_props:
            cat_lbl = "Direct Curriculum Change" if p in A["proposals"] else ("Supporting Initiative / Workload" if p in B["proposals"] else "Related Administrative")
            prefix_lines.append(
                f"- **[{p.proposal_code}]** {p.title} (*Approved*, Category: {cat_lbl}, "
                f"Issue: {p.issue.issue_code if p.issue else '—'}). Proposed solution: {p.proposed_solution}"
            )
            sources.append(_citation_for_proposal(p))
        for pol in A["policies"] + B["policies"]:
            prefix_lines.append(
                f"  - Enacted Policy: **[{pol.policy_code}]** {pol.title} "
                f"(Approved by {pol.approved_by.full_name if pol.approved_by else 'HOD'} on {pol.approved_at.date().isoformat()})"
            )
            sources.append(_citation_for_policy(pol))
        other_props = [p for p in C["proposals"] if p.status != ProposalStatus.APPROVED]
        if other_props:
            prefix_lines.append("")
            prefix_lines.append("*(Non-approved existing proposal for context — NOT approved:)*")
            for p in other_props:
                prefix_lines.append(f"- **[{p.proposal_code}]** {p.title} — *{p.status.value.replace('_', ' ').title()}*")
                sources.append(_citation_for_proposal(p))
    elif is_combined_tasks_and_ideas:
        prefix_lines.append("**1. Existing Curriculum-Related Tasks**")
        prefix_lines.append("**A. Direct Curriculum Changes**")
        for a in A["action_items"]:
            prefix_lines.append(_fmt_ai_line(a, today))
            sources.append(_citation_for_ai(a))
        for i in A["issues"]:
            prefix_lines.append(_fmt_issue_line(i))
            sources.append(_citation_for_issue(i))

        prefix_lines.append("")
        prefix_lines.append("**2. Supporting Initiatives**")
        prefix_lines.append("**B. Supporting Initiatives**")
        for a in B["action_items"]:
            if any(k in a.task_description.lower() for k in ("lab", "contact hours", "practical")):
                prefix_lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))
        prefix_lines.append("**C. Related Administrative Initiatives**")
        for a in C["action_items"]:
            if any(k in a.task_description.lower() for k in ("1-1-1", "3-0-0", "course shell", "rubric", "bootcamp")):
                prefix_lines.append(_fmt_ai_line(a, today))
                sources.append(_citation_for_ai(a))

        prefix_lines.append("")
        prefix_lines.append("**3. Existing Proposals and Decisions**")
        for p in A["proposals"]:
            prefix_lines.append(f"- **[{p.proposal_code}]** {p.title} — *Proposal Status: {p.status.value.replace('_', ' ').title()}* (Direct Curriculum Change)")
            sources.append(_citation_for_proposal(p))
        for pol in A["policies"]:
            prefix_lines.append(f"  - Enacted Policy: **[{pol.policy_code}]** {pol.title}")
            sources.append(_citation_for_policy(pol))
        for p in C["proposals"]:
            prefix_lines.append(f"- **[{p.proposal_code}]** {p.title} — *Proposal Status: {p.status.value.replace('_', ' ').title()}* (Related Administrative, NOT direct curriculum)")
            sources.append(_citation_for_proposal(p))
        for d in A["decisions"]:
            prefix_lines.append(_fmt_decision_line(d))
            sources.append(_citation_for_decision(d))
    else:
        # Keep ONLY the most relevant existing records (avoid dumping every related DB row!)
        prefix_lines.append("**From ADSS Records**")
        prefix_lines.append("Most relevant verified records supporting these suggestions:")
        if is_practical_focus:
            rel_issues = [i for i in A["issues"] if any(k in f"{i.title} {i.description}".lower() for k in ("practical", "ltp", "1-1-1", "lecture"))][:3]
            rel_decs = [d for d in A["decisions"] if any(k in d.details.lower() for k in ("1-1-1", "ltp", "practical"))][:2]
            rel_ais = [
                a for a in A["action_items"] + B["action_items"]
                if any(k in a.task_description.lower() for k in ("1-1-1", "ltp", "block c", "labs 3", "capacity utilization"))
            ][:3]
        else:
            rel_issues = A["issues"][:3]
            rel_decs = A["decisions"][:2]
            rel_ais = (A["action_items"] + B["action_items"])[:3]

        for i in rel_issues:
            prefix_lines.append(_fmt_issue_line(i))
            sources.append(_citation_for_issue(i))
        for a in rel_ais:
            prefix_lines.append(_fmt_ai_line(a, today))
            sources.append(_citation_for_ai(a))
        for d in rel_decs:
            prefix_lines.append(_fmt_decision_line(d))
            sources.append(_citation_for_decision(d))

    # Build concise LLM context containing exact record IDs & acronym meanings so generated proposals stay accurate
    ctx_lines = [
        "Terminology (do NOT redefine): FCAP-2026 = Faculty Course Allocation Protocol (workload/allocation); DLIM-2026 = Mandatory LMS Policy; LTP = Lecture-Tutorial-Practical; CO-PO = Course Outcomes-Program Outcomes.",
        "Direct Curriculum Records:",
        *[f"- [AI-{a.id}] ({a.status.value}) {a.task_description}" for a in A["action_items"]],
        *[f"- [{i.issue_code}] ({i.status.value}) {i.title}: {i.description[:120]}" for i in A["issues"]],
        *[f"- [DEC-{d.id}] ({d.decision_status.value}) {d.title}: {d.details[:160]}" for d in A["decisions"]],
        *[f"- [{p.proposal_code}] ({p.status.value}) {p.title}" for p in A["proposals"]],
        "Supporting Infrastructure/Workload Records:",
        *[f"- [AI-{a.id}] ({a.status.value}) {a.task_description}" for a in B["action_items"][:4]],
        *[f"- [{p.proposal_code}] ({p.status.value}) {p.title}" for p in B["proposals"]],
        "Related Administrative/LMS Records (do NOT confuse with credit/syllabus policy):",
        *[f"- [{p.proposal_code}] ({p.status.value}) {p.title}" for p in C["proposals"]],
        *[f"- [{i.issue_code}] ({i.status.value}) {i.title}" for i in C["issues"][:3]],
    ]
    return "\n".join(prefix_lines), sources, "\n".join(ctx_lines)


def _proposal_generation_prompts(
    question: str,
    intent: QueryIntent,
    compact_ctx: str,
    conversation_history: Optional[List[Dict[str, str]]] = None,
) -> Tuple[str, str, int]:
    """Return (system_prompt, user_prompt, num_predict) for proposal ideas & approved-vs-new comparisons."""
    hist_block = _format_history_block(conversation_history)
    hist_suffix = f"\n\n{hist_block}" if hist_block else ""
    if intent.wants_compare_approved_vs_new:
        sys_p = (
            "You are the university ADSS assistant. Compare existing HOD-approved proposals against AI-generated new proposal ideas.\n"
            "Rules: Never invent official approvals, owners, deadlines, or fake IDs (do NOT write codes like [AI-003]). "
            "Course preference forms are submitted by FACULTY (not students). Never claim AI suggestions are stored in PostgreSQL or approved.\n"
            "Output concise, complete sentences under:\n"
            "**Key Differences**\n"
            "Cover: (1) Official Status & Authority, (2) Database Storage & Audit Trail, (3) Scope & Grounding, (4) Owners/Deadlines, (5) Decision Bindingness.\n"
            "**AI-Generated Proposal Ideas (Not Approved Proposals)**\n"
            "Briefly give 2 concrete example new curriculum proposal concepts citing ONLY existing [ISS-xxx]/[DEC-x]/[AI-x] IDs."
        )
        usr_p = f"Question: {question}{hist_suffix}\n\nVerified Records:\n{compact_ctx}\n\nFinish all sections cleanly."
        return sys_p, usr_p, 800

    n = intent.requested_proposal_count
    is_combined = "action_item" in intent.target_types
    heading = "**4. New Suggested Proposal Ideas**" if is_combined else "**AI-Generated Proposal Ideas (Not Approved Proposals)**"
    extra = (
        "\nThen add **5. Practical Implementation Recommendations** with 3 concise, complete bullet points (explicitly AI-generated)."
        if is_combined else ""
    )
    sys_p = (
        f"You are the concise university ADSS assistant. Write EXACTLY {n} distinct, complete NEW curriculum proposal ideas.\n"
        "Rules:\n"
        "- Clearly label them as AI-generated and NOT yet approved.\n"
        "- Do NOT repeat existing approved proposals ([PROP-001], [PROP-002]) or [PROP-003].\n"
        "- Cite ONLY real IDs from below (never invent IDs like [AI-003]).\n"
        "- Keep each proposal short (2-4 concise sentences total) so ALL "
        f"{n} proposals FINISH completely before stopping.\n"
        f"Start with:\n{heading}\n*(AI-generated — not yet approved)*\n"
        f"Number them 1 through {n}. For EVERY proposal include all four lines:\n"
        "- **Title:** ...\n"
        "- **Problem:** ...\n"
        "- **Proposed Change:** ...\n"
        "- **Implementation Idea:** ..."
        + extra
    )
    usr_p = f"Question: {question}{hist_suffix}\n\nVerified Records:\n{compact_ctx}\n\nWrite all {n} complete proposals cleanly."
    num_pred = min(1650, max(950, 320 * n + 150))
    return sys_p, usr_p, num_pred


async def answer_question(
    db: Session,
    department_id: int,
    question: str,
    thread_id: Optional[int] = None,
    current_user: Optional[User] = None,
    conversation_history: Optional[List[Dict[str, str]]] = None,
) -> AssistantAskResponse:
    t0 = time.monotonic()

    # 1. Direct DB fast-path for exact factual counts & non-topic status lists
    direct = _try_direct_db_answer(db, department_id, question, thread_id, current_user)
    if direct is not None:
        direct.elapsed_ms = int((time.monotonic() - t0) * 1000)
        return direct

    intent = _analyze_intent(question)

    # 1b. Deterministic three-tier curriculum classification (zero omissions, exact A/B/C buckets)
    if not thread_id:
        structured = _try_structured_curriculum_answer(db, department_id, question, intent)
        if structured is not None:
            structured.elapsed_ms = int((time.monotonic() - t0) * 1000)
            return structured

    # 2. Check response cache ONLY when starting a fresh context (no follow-up history)
    use_cache = not conversation_history
    ck = _cache_key(department_id, question, thread_id, current_user.id if current_user else None)
    if use_cache:
        cached = _get_cached_response(ck)
        if cached is not None:
            return cached

    client = OllamaClient()

    # 2a. Concise faculty-friendly curriculum recommendations (Existing Related Tasks -> Suggested Proposals -> Recommendation)
    if not thread_id and _is_concise_curriculum_rec_query(intent):
        prefix, sources, sys_p, usr_p, num_pred = _build_concise_curriculum_rec_context(db, department_id)
        try:
            gen_text = _ensure_complete_sentence(
                await client.chat_text(sys_p, usr_p, num_predict=num_pred, num_ctx=2560)
            )
            resp = AssistantAskResponse(
                question=question,
                answer=f"{prefix}\n\n{gen_text}",
                sources=sources,
                retrieval_mode="vector_json",
                model_used=client.model,
                grounded=True,
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )
            if use_cache:
                _set_cached_response(ck, resp)
            return resp
        except (OllamaUnavailableError, OllamaModelMissingError, OllamaTimeoutError, OllamaError) as exc:
            return AssistantAskResponse(
                question=question,
                answer=f"{prefix}\n\n*(AI suggestions unavailable: {exc}.)*",
                sources=sources,
                retrieval_mode="direct_db",
                model_used=None,
                grounded=True,
                warning=str(exc),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

    # 2b. Proposal generation & approved-vs-new comparison (hybrid verified prefix + Ollama generation; NO DB writes!)
    if not thread_id and (intent.wants_proposal_ideas or intent.wants_compare_approved_vs_new):
        prefix, sources, compact_ctx = _build_records_prefix_for_proposals(db, department_id, intent)
        sys_p, usr_p, num_pred = _proposal_generation_prompts(
            question, intent, compact_ctx, conversation_history=conversation_history
        )
        try:
            gen_text = await client.chat_text(sys_p, usr_p, num_predict=num_pred, num_ctx=3584)
            gen_text = _ensure_complete_sentence(gen_text)
            full_answer = f"{prefix}\n\n{gen_text}"
            resp = AssistantAskResponse(
                question=question,
                answer=full_answer,
                sources=sources,
                retrieval_mode="vector_json",
                model_used=client.model,
                grounded=True,
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )
            if use_cache:
                _set_cached_response(ck, resp)
            return resp
        except (OllamaUnavailableError, OllamaModelMissingError, OllamaTimeoutError, OllamaError) as exc:
            return AssistantAskResponse(
                question=question,
                answer=f"{prefix}\n\n*(AI proposal generation could not complete: {exc}. Verified records are shown above.)*",
                sources=sources,
                retrieval_mode="direct_db",
                model_used=None,
                grounded=True,
                warning=str(exc),
                elapsed_ms=int((time.monotonic() - t0) * 1000),
            )

    # 3. Hybrid RAG retrieval + Ollama generation
    sources, mode, user_prompt, system_prompt = await _prepare_rag_context(
        db, department_id, question, thread_id, client, intent=intent, conversation_history=conversation_history
    )
    if not sources:
        return AssistantAskResponse(
            question=question,
            answer=_no_match_message(intent),
            sources=[],
            retrieval_mode=mode,
            model_used=None,
            grounded=True,
            elapsed_ms=int((time.monotonic() - t0) * 1000),
        )

    try:
        answer = _strip_false_negatives(
            _ensure_complete_sentence(await client.chat_text(system_prompt, user_prompt)),
            has_sources=bool(sources),
        )
        resp = AssistantAskResponse(
            question=question,
            answer=answer,
            sources=sources,
            retrieval_mode=mode,
            model_used=client.model,
            grounded=True,
            elapsed_ms=int((time.monotonic() - t0) * 1000),
        )
        if use_cache:
            _set_cached_response(ck, resp)
        return resp
    except (OllamaUnavailableError, OllamaModelMissingError, OllamaTimeoutError, OllamaError) as exc:
        summary_lines = [
            f"Ollama could not generate a response ({exc}). "
            "Below are the exact verified records matching your question:"
        ]
        for s in sources[:6]:
            header = f"- **{s.source_title}**"
            if s.meeting_title:
                header += f" (Source: {s.meeting_title}" + (f", {s.meeting_date}" if s.meeting_date else "") + ")"
            first_line = s.excerpt.replace("\n", " ")[:220]
            summary_lines.append(f"{header}: {first_line}")
        return AssistantAskResponse(
            question=question,
            answer="\n".join(summary_lines),
            sources=sources,
            retrieval_mode=mode,
            model_used=None,
            grounded=True,
            warning=str(exc),
            elapsed_ms=int((time.monotonic() - t0) * 1000),
        )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def stream_answer_question(
    db: Session,
    department_id: int,
    question: str,
    thread_id: Optional[int] = None,
    current_user: Optional[User] = None,
    conversation_history: Optional[List[Dict[str, str]]] = None,
) -> AsyncGenerator[str, None]:
    """SSE stream: instant DB fast-path, cache hit, or progressive Ollama RAG tokens."""
    t0 = time.monotonic()

    # 1. Direct DB fast-path
    direct = _try_direct_db_answer(db, department_id, question, thread_id, current_user)
    if direct is not None:
        direct.elapsed_ms = int((time.monotonic() - t0) * 1000)
        yield _sse("meta", {
            "question": question,
            "sources": [s.model_dump() for s in direct.sources],
            "retrieval_mode": "direct_db",
            "model_used": None,
            "cached": False,
        })
        yield _sse("token", {"text": direct.answer})
        yield _sse("done", {"elapsed_ms": direct.elapsed_ms})
        return

    intent = _analyze_intent(question)

    # 1b. Deterministic three-tier curriculum classification
    if not thread_id:
        structured = _try_structured_curriculum_answer(db, department_id, question, intent)
        if structured is not None:
            structured.elapsed_ms = int((time.monotonic() - t0) * 1000)
            yield _sse("meta", {
                "question": question,
                "sources": [s.model_dump() for s in structured.sources],
                "retrieval_mode": "direct_db",
                "model_used": None,
                "cached": False,
            })
            yield _sse("token", {"text": structured.answer})
            yield _sse("done", {"elapsed_ms": structured.elapsed_ms})
            return

    # 2. Cache hit (only when starting fresh with no follow-up history)
    use_cache = not conversation_history
    ck = _cache_key(department_id, question, thread_id, current_user.id if current_user else None)
    if use_cache:
        cached = _get_cached_response(ck)
        if cached is not None:
            yield _sse("meta", {
                "question": question,
                "sources": [s.model_dump() for s in cached.sources],
                "retrieval_mode": cached.retrieval_mode,
                "model_used": cached.model_used,
                "cached": True,
            })
            yield _sse("token", {"text": cached.answer})
            yield _sse("done", {"elapsed_ms": 1, "cached": True})
            return

    client = OllamaClient()

    # 2a. Streaming concise faculty-friendly curriculum recommendations
    if not thread_id and _is_concise_curriculum_rec_query(intent):
        prefix, sources, sys_p, usr_p, num_pred = _build_concise_curriculum_rec_context(db, department_id)
        yield _sse("meta", {
            "question": question,
            "sources": [s.model_dump() for s in sources],
            "retrieval_mode": "vector_json",
            "model_used": client.model,
            "cached": False,
        })
        yield _sse("token", {"text": prefix + "\n\n"})
        collected_rec: List[str] = []
        try:
            async for chunk in client.chat_text_stream(sys_p, usr_p, num_predict=num_pred, num_ctx=2560):
                collected_rec.append(chunk)
                yield _sse("token", {"text": chunk})
            gen_full = _ensure_complete_sentence("".join(collected_rec))
            elapsed = int((time.monotonic() - t0) * 1000)
            if gen_full and use_cache:
                _set_cached_response(
                    ck,
                    AssistantAskResponse(
                        question=question,
                        answer=f"{prefix}\n\n{gen_full}",
                        sources=sources,
                        retrieval_mode="vector_json",
                        model_used=client.model,
                        grounded=True,
                        elapsed_ms=elapsed,
                    ),
                )
            yield _sse("done", {"elapsed_ms": elapsed})
        except (OllamaUnavailableError, OllamaModelMissingError, OllamaTimeoutError, OllamaError) as exc:
            yield _sse("token", {"text": f"\n\n*(AI suggestions stopped: {exc}.)*"})
            yield _sse("error", {"warning": str(exc), "elapsed_ms": int((time.monotonic() - t0) * 1000)})
        return

    # 2b. Streaming proposal generation & approved-vs-new comparison (hybrid verified prefix + Ollama stream)
    if not thread_id and (intent.wants_proposal_ideas or intent.wants_compare_approved_vs_new):
        prefix, sources, compact_ctx = _build_records_prefix_for_proposals(db, department_id, intent)
        sys_p, usr_p, num_pred = _proposal_generation_prompts(
            question, intent, compact_ctx, conversation_history=conversation_history
        )
        yield _sse("meta", {
            "question": question,
            "sources": [s.model_dump() for s in sources],
            "retrieval_mode": "vector_json",
            "model_used": client.model,
            "cached": False,
        })
        yield _sse("token", {"text": prefix + "\n\n"})
        collected: List[str] = []
        try:
            async for chunk in client.chat_text_stream(sys_p, usr_p, num_predict=num_pred, num_ctx=3584):
                collected.append(chunk)
                yield _sse("token", {"text": chunk})
            gen_full = _ensure_complete_sentence("".join(collected))
            elapsed = int((time.monotonic() - t0) * 1000)
            if gen_full and use_cache:
                _set_cached_response(
                    ck,
                    AssistantAskResponse(
                        question=question,
                        answer=f"{prefix}\n\n{gen_full}",
                        sources=sources,
                        retrieval_mode="vector_json",
                        model_used=client.model,
                        grounded=True,
                        elapsed_ms=elapsed,
                    ),
                )
            yield _sse("done", {"elapsed_ms": elapsed})
        except (OllamaUnavailableError, OllamaModelMissingError, OllamaTimeoutError, OllamaError) as exc:
            yield _sse("token", {"text": f"\n\n*(AI proposal generation stopped: {exc}. Verified records are shown above.)*"})
            yield _sse("error", {"warning": str(exc), "elapsed_ms": int((time.monotonic() - t0) * 1000)})
        return

    # 3. Hybrid RAG retrieval + streaming Ollama
    sources, mode, user_prompt, system_prompt = await _prepare_rag_context(
        db, department_id, question, thread_id, client, intent=intent, conversation_history=conversation_history
    )
    if not sources:
        msg = _no_match_message(intent)
        yield _sse("meta", {"question": question, "sources": [], "retrieval_mode": mode, "model_used": None, "cached": False})
        yield _sse("token", {"text": msg})
        yield _sse("done", {"elapsed_ms": int((time.monotonic() - t0) * 1000)})
        return

    yield _sse("meta", {
        "question": question,
        "sources": [s.model_dump() for s in sources],
        "retrieval_mode": mode,
        "model_used": client.model,
        "cached": False,
    })

    collected: List[str] = []
    try:
        async for chunk in client.chat_text_stream(system_prompt, user_prompt):
            collected.append(chunk)
            yield _sse("token", {"text": chunk})
        full_answer = "".join(collected).strip()
        elapsed = int((time.monotonic() - t0) * 1000)
        if full_answer:
            _set_cached_response(
                ck,
                AssistantAskResponse(
                    question=question,
                    answer=full_answer,
                    sources=sources,
                    retrieval_mode=mode,
                    model_used=client.model,
                    grounded=True,
                    elapsed_ms=elapsed,
                ),
            )
        yield _sse("done", {"elapsed_ms": elapsed})
    except (OllamaUnavailableError, OllamaModelMissingError, OllamaTimeoutError, OllamaError) as exc:
        fallback_lines = [
            f"\n\n*(Ollama generation stopped: {exc}. Showing exact verified record excerpts:)*"
        ]
        for s in sources[:4]:
            fallback_lines.append(f"- **{s.source_title}**: {s.excerpt.replace(chr(10), ' ')[:220]}")
        yield _sse("token", {"text": "\n".join(fallback_lines)})
        yield _sse("error", {"warning": str(exc), "elapsed_ms": int((time.monotonic() - t0) * 1000)})

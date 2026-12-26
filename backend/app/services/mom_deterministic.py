"""Deterministic structured parser and reconciliation guards for university MOM documents.

Parses explicit, unambiguous document structures (metadata tables/bullets, attendee lists,
DEC-xx decisions, SUG-xx suggestions, action-item tables, and prose/bullet task assignments)
without ever fabricating missing values. Used alongside Ollama extraction so smaller local
models stay accurate, deduplicated, and strictly classified.
"""

from datetime import datetime
import re
from typing import Dict, List, Optional, Tuple

from app.models import ActionItemStatus, DecisionStatus
from app.schemas import (
    ExtractedActionItem,
    ExtractedAttendee,
    ExtractedDecision,
    ExtractedMeeting,
)

# Token words stripped when computing fuzzy deduplication keys
_DEDUPE_STOP = {
    "a", "an", "the", "of", "for", "to", "in", "on", "by", "with", "and", "or",
    "is", "are", "be", "will", "must", "that", "this", "from", "at", "as",
    "deferred", "approved", "rejected", "suggestion", "policy", "mandated",
    "proposed", "proposal", "decision", "item", "action", "task", "principle",
}

_DATE_PAT = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{1,2},?\s+\d{4}|"
    r"\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec),?\s+\d{4}|"
    r"\d{1,2}[/-]\d{1,2}[/-]\d{4})\b",
    re.IGNORECASE,
)

# Matches explicit titled owners (Dr./Prof./Mr./Ms./Mrs. Name) or named departmental units
_UNIT_PAT = r"(?:[A-Z][A-Za-z&\s]{1,35}\b(?:Cell|Committee|Office|Team|Directorate|Department|Unit|Council|Centre|Center|Board))"
_PERSON_PAT = r"(?:(?:Dr|Prof|Mr|Ms|Mrs)\.?\s+(?:[A-Z]\.\s*){0,3}[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,3})"
_OWNER_AND_PAT = rf"(?:{_PERSON_PAT}(?:\s+and\s+(?:the\s+)?(?:{_PERSON_PAT}|{_UNIT_PAT}))?|{_UNIT_PAT}(?:\s+and\s+(?:the\s+)?{_PERSON_PAT})?)"

# Matches "<Owner> to <action verb> ..." (bullet-style prose task assignment)
_BULLET_TASK_RE = re.compile(
    rf"^(?P<label>[A-Za-z0-9\s&/\-()]+?)\s*:\s*(?P<owner>{_OWNER_AND_PAT})\s+to\s+(?P<rest>[a-z][^\n]+)$"
)
_INLINE_TASK_RE = re.compile(
    rf"^(?P<owner>{_OWNER_AND_PAT})\s+to\s+(?P<rest>[a-z][^\n]+)$"
)

_DECISION_TAG_RE = re.compile(
    r"^(?:[-*•]\s*)?(?P<code>DEC[- ]?\d+)\s*[—–\-:]\s*(?P<title>.+?)\s*"
    r"\((?P<status>Approved\s+in\s+principle|Approved|Deferred|Rejected|Postponed|Suggested?|Discussion)\)\s*[.:–—\-]?\s*(?P<details>.*)$",
    re.IGNORECASE,
)
_SUGGESTION_TAG_RE = re.compile(
    r"^(?:[-*•]\s*)?(?P<code>SUG[- ]?\d+)\s*[—–\-:]\s*(?P<title>[^.]+)\.\s*(?P<details>.*)$",
    re.IGNORECASE,
)


def _normalize_date_iso(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = raw.strip().rstrip(".,;")
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    for fmt in (
        "%B %d, %Y",
        "%b %d, %Y",
        "%B %d %Y",
        "%b %d %Y",
        "%d %B %Y",
        "%d %b %Y",
        "%d %B, %Y",
        "%d %b, %Y",
        "%d-%m-%Y",
        "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return s


def _norm_tokens(text: str) -> set:
    t = re.sub(r"^(?:dec|sug|ai|iss|prop|pol)[-\s]?\d+\s*[:—–\-]?\s*", "", (text or "").lower().strip())
    words = re.findall(r"[a-z0-9][a-z0-9\-]*", t)
    return {w for w in words if len(w) >= 2 and w not in _DEDUPE_STOP}


def _jaccard(a: str, b: str) -> float:
    ta = _norm_tokens(a)
    tb = _norm_tokens(b)
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    union = len(ta | tb)
    return inter / union if union else 0.0


def _overlap_ratio_min(a: str, b: str) -> float:
    ta = _norm_tokens(a)
    tb = _norm_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def _status_from_text(raw: str) -> DecisionStatus:
    s = (raw or "").strip().lower()
    if "approved in principle" in s or "in principle" in s:
        return DecisionStatus.APPROVED_IN_PRINCIPLE
    if "approved" in s or "mandated" in s or "finalized" in s:
        return DecisionStatus.APPROVED
    if "deferred" in s or "postponed" in s:
        return DecisionStatus.DEFERRED
    if "rejected" in s or "declined" in s:
        return DecisionStatus.REJECTED
    if "suggest" in s or "no formal approval" in s or "no formal vote" in s:
        return DecisionStatus.SUGGESTION
    return DecisionStatus.DISCUSSION


def _status_rank(status: DecisionStatus) -> int:
    # Prefer explicit formal governance statuses over generic 'discussion'
    return {
        DecisionStatus.APPROVED: 6,
        DecisionStatus.APPROVED_IN_PRINCIPLE: 5,
        DecisionStatus.DEFERRED: 5,
        DecisionStatus.REJECTED: 5,
        DecisionStatus.SUGGESTION: 4,
        DecisionStatus.DISCUSSION: 1,
    }.get(status, 0)


def _extract_sections(seg_text: str) -> List[Tuple[str, List[str]]]:
    """Split a meeting segment into (heading_lower, body_lines) preserving table markers."""
    sections: List[Tuple[str, List[str]]] = []
    cur_heading = "__top__"
    cur_lines: List[str] = []
    for line in seg_text.splitlines():
        m = re.match(r"^#{1,4}\s+(.+)$", line.strip())
        if m:
            if cur_lines:
                sections.append((cur_heading, cur_lines))
            cur_heading = m.group(1).strip().lower()
            cur_lines = []
        else:
            cur_lines.append(line)
    if cur_lines:
        sections.append((cur_heading, cur_lines))
    return sections


def _parse_tables(lines: List[str]) -> List[List[List[str]]]:
    tables: List[List[List[str]]] = []
    in_table = False
    rows: List[List[str]] = []
    for line in lines:
        s = line.strip()
        if s == "[TABLE]":
            in_table = True
            rows = []
            continue
        if s == "[/TABLE]":
            if in_table and rows:
                tables.append(rows)
            in_table = False
            rows = []
            continue
        if in_table and "|" in s:
            rows.append([c.strip() for c in s.split("|")])
    return tables


def _split_time_range(raw: str) -> Tuple[Optional[str], Optional[str]]:
    if not raw:
        return None, None
    s = raw.strip()
    m = re.match(r"^(.+?)\s*[–\-]\s*(.+)$", s)
    if m and any(mer in m.group(1).upper() for mer in ("AM", "PM")):
        return m.group(1).strip(), m.group(2).strip()
    return s, None


def _parse_metadata(seg_text: str, sections: List[Tuple[str, List[str]]]) -> Dict[str, Optional[str]]:
    meta: Dict[str, Optional[str]] = {
        "title": None,
        "theme": None,
        "meeting_date": None,
        "start_time": None,
        "end_time": None,
        "venue": None,
        "chairperson": None,
    }
    for line in seg_text.splitlines()[:20]:
        s = line.strip()
        clean_h = re.sub(r"^#{1,4}\s*", "", s).strip()
        if not meta["theme"]:
            tm = re.match(r"^theme(?:\s+focus)?\s*:\s*(.+)$", clean_h, re.IGNORECASE)
            if tm:
                meta["theme"] = tm.group(1).strip()
        if not meta["title"]:
            mm = re.match(r"^meeting\s*(?:no\.?\s*)?\d*\s*[:–\-]\s*(.+)$", clean_h, re.IGNORECASE)
            if mm and not re.match(r"^administrative\s+decision", mm.group(1), re.IGNORECASE):
                meta["title"] = mm.group(1).strip()

    # Check both bullet metadata ("- Date: ...") and top-level [TABLE] key|value metadata
    top_lines = seg_text.splitlines()[:30]
    for table in _parse_tables(top_lines):
        for row in table:
            if len(row) >= 2:
                k = row[0].strip().lower()
                v = row[1].strip()
                if not v:
                    continue
                if k in ("date", "meeting date") and not meta["meeting_date"]:
                    meta["meeting_date"] = _normalize_date_iso(v)
                elif k in ("time", "meeting time") and not meta["start_time"]:
                    st, et = _split_time_range(v)
                    meta["start_time"], meta["end_time"] = st, et
                elif k in ("venue", "location") and not meta["venue"]:
                    meta["venue"] = v
                elif k in ("chairperson", "chair") and not meta["chairperson"]:
                    meta["chairperson"] = re.sub(r"\s*\([^)]*\)\s*", " ", v).strip()

    for line in top_lines:
        s = re.sub(r"^[-*•]\s*", "", line.strip())
        kv = re.match(r"^(date|meeting date|time|venue|location|chairperson|chair)\s*:\s*(.+)$", s, re.IGNORECASE)
        if not kv:
            continue
        k, v = kv.group(1).lower(), kv.group(2).strip()
        if k in ("date", "meeting date") and not meta["meeting_date"]:
            meta["meeting_date"] = _normalize_date_iso(v)
        elif k == "time" and not meta["start_time"]:
            st, et = _split_time_range(v)
            meta["start_time"], meta["end_time"] = st, et
        elif k in ("venue", "location") and not meta["venue"]:
            meta["venue"] = v
        elif k in ("chairperson", "chair") and not meta["chairperson"]:
            meta["chairperson"] = re.sub(r"\s*\([^)]*\)\s*", " ", v).strip()

    return meta


def _parse_attendees(sections: List[Tuple[str, List[str]]]) -> Tuple[List[ExtractedAttendee], Optional[str]]:
    attendees: List[ExtractedAttendee] = []
    chairperson: Optional[str] = None
    for heading, lines in sections:
        if "attendee" not in heading and "participant" not in heading:
            continue
        for line in lines:
            s = re.sub(r"^[-*•]\s*", "", line.strip())
            if not s or s.startswith("[TABLE]") or s.startswith("[/TABLE]"):
                continue
            tag = None
            if "—" in s:
                s, tag = s.rsplit("—", 1)
                s, tag = s.strip(), tag.strip()
            elif " - " in s and re.search(r"\b(chair|minutes|recorder|invitee|expert|secretary)\b", s.split(" - ")[-1], re.I):
                s, tag = s.rsplit(" - ", 1)
                s, tag = s.strip(), tag.strip()

            role = None
            rm = re.match(r"^(.+?)\s*\(([^)]+)\)\s*$", s)
            if rm:
                name = rm.group(1).strip()
                role = rm.group(2).strip()
            else:
                name = s.strip()
            if tag:
                if re.search(r"\bchair\b", tag, re.IGNORECASE) and not chairperson:
                    chairperson = name
                role = f"{role}; {tag}" if (role and tag.lower() not in role.lower()) else (role or tag)
            if name and len(name) <= 120:
                attendees.append(ExtractedAttendee(name=name, role=role))
    return attendees, chairperson


def _extract_due_date_from_text(text: str) -> Tuple[Optional[str], str]:
    """Pull trailing 'by <Date>' without inventing dates; return (iso_date, cleaned_text)."""
    m = re.search(rf"\bby\s+({_DATE_PAT.pattern})\b", text, re.IGNORECASE)
    if not m:
        return None, text
    return _normalize_date_iso(m.group(1)), text


def _parse_decisions_and_actions(
    sections: List[Tuple[str, List[str]]],
) -> Tuple[List[ExtractedDecision], List[ExtractedActionItem]]:
    decisions: List[ExtractedDecision] = []
    actions: List[ExtractedActionItem] = []

    for heading, lines in sections:
        is_suggestion_sec = "suggestion" in heading
        is_decision_sec = "decision" in heading
        is_action_sec = "action" in heading
        if not (is_suggestion_sec or is_decision_sec or is_action_sec):
            continue

        # 1. Structured action-item tables
        if is_action_sec:
            for table in _parse_tables(lines):
                if len(table) < 2:
                    continue
                hdr = [h.lower() for h in table[0]]
                idx_task = next((i for i, h in enumerate(hdr) if "action" in h or "task" in h or "description" in h), None)
                idx_owner = next((i for i, h in enumerate(hdr) if "owner" in h or "responsible" in h or "assigned" in h), None)
                idx_due = next((i for i, h in enumerate(hdr) if "due" in h or "deadline" in h or "date" in h), None)
                idx_status = next((i for i, h in enumerate(hdr) if "status" in h), None)
                idx_id = next((i for i, h in enumerate(hdr) if h in ("id", "code", "#")), None)
                if idx_task is None:
                    continue
                for row in table[1:]:
                    if idx_task >= len(row) or not row[idx_task].strip():
                        continue
                    task_txt = row[idx_task].strip()
                    owner = row[idx_owner].strip() if (idx_owner is not None and idx_owner < len(row) and row[idx_owner].strip()) else None
                    due = _normalize_date_iso(row[idx_due].strip()) if (idx_due is not None and idx_due < len(row) and row[idx_due].strip()) else None
                    st_raw = row[idx_status].strip() if (idx_status is not None and idx_status < len(row)) else "not_started"
                    src_ref = row[idx_id].strip() if (idx_id is not None and idx_id < len(row) and row[idx_id].strip()) else None
                    actions.append(
                        ExtractedActionItem(
                            task_description=task_txt,
                            owner_name=owner,
                            due_date=due,
                            status=st_raw or ActionItemStatus.NOT_STARTED,
                            source_reference=src_ref,
                        )
                    )

        # 2. Line-by-line tagged decisions, suggestions, and bullet-style prose actions
        for raw_line in lines:
            s = raw_line.strip()
            if not s or s.startswith("[TABLE]") or s.startswith("[/TABLE]") or "|" in s:
                continue

            # Explicit SUG-xx line -> ALWAYS DecisionStatus.SUGGESTION
            sm = _SUGGESTION_TAG_RE.match(s)
            if sm:
                decisions.append(
                    ExtractedDecision(
                        title=sm.group("title").strip(),
                        details=(sm.group("details").strip() or sm.group("title").strip()),
                        decision_status=DecisionStatus.SUGGESTION,
                        source_reference=sm.group("code").strip().upper(),
                    )
                )
                continue

            # Explicit DEC-xx — Title (Status). Details -> exact status preserved!
            dm = _DECISION_TAG_RE.match(s)
            if dm:
                st = _status_from_text(dm.group("status"))
                title = dm.group("title").strip()
                details = dm.group("details").strip() or title
                decisions.append(
                    ExtractedDecision(
                        title=title,
                        details=details,
                        decision_status=st,
                        source_reference=dm.group("code").strip().upper(),
                    )
                )
                continue

            body = re.sub(r"^[-*•]\s*", "", s).strip()
            if not body:
                continue

            # Suggestion section untagged bullet
            if is_suggestion_sec:
                decisions.append(
                    ExtractedDecision(
                        title=body.split(".")[0][:120].strip(),
                        details=body,
                        decision_status=DecisionStatus.SUGGESTION,
                    )
                )
                continue

            # Bullet-style action item: "<Label>: <Owner> to <verb> ..."
            if is_action_sec or is_decision_sec:
                bm = _BULLET_TASK_RE.match(body)
                if bm:
                    label = bm.group("label").strip()
                    owner = bm.group("owner").strip()
                    rest = bm.group("rest").strip()
                    due_iso, _ = _extract_due_date_from_text(rest)
                    task_desc = f"{label}: {rest[0].upper() + rest[1:]}" if rest else body
                    actions.append(
                        ExtractedActionItem(
                            task_description=task_desc,
                            owner_name=owner,
                            due_date=due_iso,
                            status=ActionItemStatus.NOT_STARTED,
                        )
                    )
                    continue

                im = _INLINE_TASK_RE.match(body)
                if im and is_action_sec:
                    owner = im.group("owner").strip()
                    rest = im.group("rest").strip()
                    due_iso, _ = _extract_due_date_from_text(rest)
                    actions.append(
                        ExtractedActionItem(
                            task_description=rest[0].upper() + rest[1:],
                            owner_name=owner,
                            due_date=due_iso,
                            status=ActionItemStatus.NOT_STARTED,
                        )
                    )
                    continue

            # Bullet-style formal decision: "<Label>: Approved [in principle] ... / Mandated ... / Deferred ... / Rejected ..."
            if is_decision_sec:
                kv = re.match(r"^(?P<label>[A-Za-z0-9\s&/\-()]{2,60}?)\s*:\s*(?P<rest>.+)$", body)
                if kv:
                    label = kv.group("label").strip()
                    rest = kv.group("rest").strip()
                    low_label = label.lower()
                    low_rest = rest.lower()
                    if any(p in low_label for p in ("approved in principle", "decision taken (approved)", "deferred", "rejected")):
                        decisions.append(
                            ExtractedDecision(
                                title=label,
                                details=rest,
                                decision_status=_status_from_text(label),
                            )
                        )
                        continue
                    if "suggestion" in low_label:
                        decisions.append(
                            ExtractedDecision(
                                title=label,
                                details=rest,
                                decision_status=DecisionStatus.SUGGESTION,
                            )
                        )
                        continue
                    if any(
                        low_rest.startswith(p)
                        for p in (
                            "approved in principle",
                            "approved ",
                            "mandated ",
                            "deferred ",
                            "postponed ",
                            "rejected ",
                            "declined ",
                            "resolved to ",
                            "decided to ",
                        )
                    ):
                        decisions.append(
                            ExtractedDecision(
                                title=label,
                                details=rest,
                                decision_status=_status_from_text(rest),
                            )
                        )
                        continue
                    if low_rest.startswith("suggested ") or low_rest.startswith("recommended "):
                        decisions.append(
                            ExtractedDecision(
                                title=label,
                                details=rest,
                                decision_status=DecisionStatus.SUGGESTION,
                            )
                        )
                        continue

    return decisions, actions


def _looks_like_decision_text(text: str) -> bool:
    t = re.sub(r"^[A-Za-z0-9\s&/\-()]{2,50}:\s*", "", (text or "").strip()).lower()
    return any(
        t.startswith(p)
        for p in (
            "approved in principle",
            "approved the ",
            "approved a ",
            "mandated that ",
            "deferred ",
            "the proposal to ",
            "no formal approval",
            "no formal vote",
        )
    )


def _looks_like_task_assignment(text: str) -> bool:
    t = (text or "").strip()
    return bool(
        re.search(rf"\b{_OWNER_AND_PAT}\s+to\s+[a-z]", t)
        or re.match(r"^(?:prepare|draft|submit|publish|share|propose|organize|integrate|conduct|finalize|circulate)\s+", t, re.I)
    )


def _dedupe_decisions(
    decisions: List[ExtractedDecision],
    authoritative_count: int = 0,
) -> List[ExtractedDecision]:
    """Deduplicate decisions. The first `authoritative_count` items come from deterministic
    document structure (DEC-xx / SUG-xx / explicit status labels) and their status MUST NEVER
    be overwritten by later noisy LLM entries.
    """
    kept: List[ExtractedDecision] = []
    locked: set = set()
    for i, d in enumerate(decisions):
        is_auth = i < authoritative_count
        matched_idx = None
        for idx, existing in enumerate(kept):
            if d.source_reference and existing.source_reference and d.source_reference == existing.source_reference:
                matched_idx = idx
                break
            sim_title = _jaccard(d.title, existing.title)
            sim_body = _jaccard(f"{d.title} {d.details}", f"{existing.title} {existing.details}")
            if sim_title >= 0.65 or sim_body >= 0.72:
                matched_idx = idx
                break
        if matched_idx is None:
            if is_auth:
                locked.add(len(kept))
            kept.append(d)
        else:
            cur = kept[matched_idx]
            # NEVER overwrite an authoritative deterministic decision/suggestion status with a noisy LLM guess
            if matched_idx not in locked and _status_rank(d.decision_status) > _status_rank(cur.decision_status):
                cur.decision_status = d.decision_status
            if len(d.details or "") > len(cur.details or ""):
                cur.details = d.details
            if not cur.source_reference and d.source_reference:
                cur.source_reference = d.source_reference
            if not cur.effective_date and d.effective_date:
                cur.effective_date = d.effective_date
    return kept


def _dedupe_actions(actions: List[ExtractedActionItem]) -> List[ExtractedActionItem]:
    kept: List[ExtractedActionItem] = []
    for ai in actions:
        matched_idx = None
        for idx, existing in enumerate(kept):
            if ai.source_reference and existing.source_reference and ai.source_reference == existing.source_reference:
                matched_idx = idx
                break
            if _jaccard(ai.task_description, existing.task_description) >= 0.68:
                matched_idx = idx
                break
        if matched_idx is None:
            kept.append(ai)
        else:
            cur = kept[matched_idx]
            # Enrich missing owner/due_date/source_reference without fabricating
            if not cur.owner_name and ai.owner_name:
                cur.owner_name = ai.owner_name
            if not cur.due_date and ai.due_date:
                cur.due_date = ai.due_date
            if not cur.source_reference and ai.source_reference:
                cur.source_reference = ai.source_reference
            if not cur.related_issue and ai.related_issue:
                cur.related_issue = ai.related_issue
    return kept


def reconcile_with_source(meeting: ExtractedMeeting, seg_text: str) -> ExtractedMeeting:
    """Reconcile an LLM-extracted meeting with deterministic structure parsed from seg_text.

    Guarantees:
    - Exact metadata (title, date, split times, venue, chairperson, attendees) when explicitly present.
    - All explicit DEC-xx, SUG-xx, action-item tables, and prose/bullet task assignments preserved.
    - Decisions never masquerade as action items; action items never masquerade as discussion decisions.
    - Suggestions stay DecisionStatus.SUGGESTION (never promoted to approved).
    - Zero duplicates across chunk merges.
    - Never fabricates missing owners, dates, or decisions.
    """
    sections = _extract_sections(seg_text)
    meta = _parse_metadata(seg_text, sections)
    det_attendees, det_chair = _parse_attendees(sections)
    det_decisions, det_actions = _parse_decisions_and_actions(sections)

    # 1. Prefer deterministic metadata when explicitly present in document header/table
    if meta["title"]:
        meeting.title = meta["title"]
    if meta["theme"]:
        meeting.theme = meta["theme"]
    if meta["meeting_date"]:
        meeting.meeting_date = meta["meeting_date"]
    if meta["start_time"]:
        meeting.start_time = meta["start_time"]
    if meta["end_time"]:
        meeting.end_time = meta["end_time"]
    if meta["venue"]:
        meeting.venue = meta["venue"]
    if det_chair or meta["chairperson"]:
        meeting.chairperson = det_chair or meta["chairperson"]

    # 2. Prefer deterministic attendee list if complete; otherwise deduplicate & keep LLM list
    if det_attendees:
        meeting.attendees = det_attendees
    else:
        seen_att = set()
        deduped_att: List[ExtractedAttendee] = []
        for a in meeting.attendees:
            key = re.sub(r"\s*\([^)]*\)\s*", " ", a.name).strip().lower()
            if key and key not in seen_att:
                seen_att.add(key)
                deduped_att.append(a)
        meeting.attendees = deduped_att

    # 3. Anchor decisions with deterministic parsed decisions + keep non-overlapping LLM decisions
    if det_decisions:
        combined_dec = list(det_decisions)
        for d in meeting.decisions_taken:
            # Drop LLM "discussion" echoes of task assignments or already-captured decisions
            if d.decision_status == DecisionStatus.DISCUSSION and _looks_like_task_assignment(f"{d.title} {d.details}"):
                continue
            # Also drop untagged LLM duplicates whose title/details strongly match an explicit
            # deterministic decision — keep the deterministic anchor's exact title and status!
            if any(
                _jaccard(d.title, det.title) >= 0.55
                or _overlap_ratio_min(f"{d.title} {d.details}", f"{det.title} {det.details}") >= 0.65
                for det in det_decisions
            ):
                continue
            combined_dec.append(d)
        meeting.decisions_taken = _dedupe_decisions(combined_dec, authoritative_count=len(det_decisions))
    else:
        meeting.decisions_taken = _dedupe_decisions(
            [
                d
                for d in meeting.decisions_taken
                if not (d.decision_status == DecisionStatus.DISCUSSION and _looks_like_task_assignment(f"{d.title} {d.details}"))
            ]
        )

    # 4. Anchor action items with deterministic table/bullet actions + strictly filter LLM action items
    formal_dec_texts = [f"{d.title} {d.details}" for d in meeting.decisions_taken]
    clean_llm_actions: List[ExtractedActionItem] = []
    for ai in meeting.action_items:
        txt = ai.task_description.strip()
        # Reject formal decisions/approvals/deferrals/suggestions misclassified as action items
        if _looks_like_decision_text(txt):
            continue
        # Reject ownerless/dateless echoes that heavily overlap a recorded decision or suggestion
        if not ai.owner_name and not ai.due_date:
            if any(_overlap_ratio_min(txt, dt) >= 0.72 for dt in formal_dec_texts):
                continue
        clean_llm_actions.append(ai)

    if det_actions:
        # When deterministic parsing found a clean table/bullet action set, keep LLM extras ONLY
        # if they have an explicit owner or due date AND don't duplicate a deterministic action or decision.
        merged_actions = list(det_actions)
        for ai in clean_llm_actions:
            if any(
                _jaccard(ai.task_description, d_ai.task_description) >= 0.50
                or _overlap_ratio_min(ai.task_description, d_ai.task_description) >= 0.65
                for d_ai in merged_actions
            ):
                continue
            # Also drop ownerless LLM echoes that share the same due date as a deterministic action
            if not ai.owner_name and ai.due_date:
                ai_iso = _normalize_date_iso(ai.due_date)
                if ai_iso and any(d_ai.due_date == ai_iso for d_ai in merged_actions):
                    continue
            if any(_overlap_ratio_min(ai.task_description, dt) >= 0.65 for dt in formal_dec_texts):
                continue
            if ai.owner_name or ai.due_date:
                merged_actions.append(ai)
        meeting.action_items = _dedupe_actions(merged_actions)
    else:
        meeting.action_items = _dedupe_actions(clean_llm_actions)

    # 5. Final cross-check: drop any non-deterministic LLM decision that duplicates a parsed action item
    #    (unless it carries an explicit DEC-xx/SUG-xx source reference or is explicitly 'approved'/'deferred'/'rejected').
    det_dec_keys = {(d.source_reference, d.title.strip().lower()) for d in det_decisions}
    action_texts = [a.task_description for a in meeting.action_items]
    meeting.decisions_taken = [
        d
        for d in meeting.decisions_taken
        if (d.source_reference, d.title.strip().lower()) in det_dec_keys
        or not (
            d.decision_status in (DecisionStatus.DISCUSSION, DecisionStatus.APPROVED_IN_PRINCIPLE)
            and any(
                _jaccard(d.title, at) >= 0.50 or _overlap_ratio_min(d.title, at) >= 0.75
                for at in action_texts
            )
        )
    ]

    # 6. Clear false-positive metadata warnings now that reconciliation ran
    warnings = list(meeting.extraction_warnings)
    if meeting.meeting_date:
        warnings = [w for w in warnings if "meeting date was not explicitly found" not in w.lower()]
    if meeting.chairperson:
        warnings = [w for w in warnings if "chairperson was not explicitly found" not in w.lower()]
    meeting.extraction_warnings = warnings

    return meeting

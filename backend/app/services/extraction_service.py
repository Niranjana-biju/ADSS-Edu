from datetime import date
import gc
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from app.config import get_settings
from app.schemas import (
    ExtractedActionItem,
    ExtractedAttendee,
    ExtractedDecision,
    ExtractedIssue,
    ExtractedMeeting,
    ExtractedReference,
)
from app.services.meeting_segmenter import chunk_text, segment_meetings
from app.services.mom_deterministic import reconcile_with_source
from app.services.ollama_client import (
    OllamaClient,
    OllamaError,
    OllamaInvalidJSONError,
    OllamaMemoryError,
    OllamaModelMissingError,
    OllamaTimeoutError,
    OllamaUnavailableError,
)

logger = logging.getLogger(__name__)

EXTRACTION_SYSTEM_PROMPT = """Extract factual Minutes of Meeting (MOM) JSON strictly from the text.
Rules:
1. Preserve exact names, dates, times, venue, course codes (e.g. CSE101, 1-1-1), policy codes (e.g. FCAP-2026, DLIM-2026).
2. Never invent missing fields; use null or [].
3. decision_status must be one of: suggestion, discussion, approved_in_principle, approved, deferred, rejected.
4. Return concise JSON only, no markdown."""

EXTRACTION_USER_TEMPLATE = """Extract this MOM ({chunk_note}) as compact JSON:
{{
  "title": "string|null",
  "theme": "string|null",
  "meeting_date": "YYYY-MM-DD|null",
  "start_time": "string|null",
  "end_time": "string|null",
  "venue": "string|null",
  "chairperson": "string|null",
  "attendees": [{{"name": "string", "role": "string|null", "attendance_status": "string|null"}}],
  "summary": "2-sentence factual summary|null",
  "issues_raised": [{{"title": "string", "description": "short string", "responsible_person": "string|null", "priority": "low|medium|high|critical"}}],
  "discussion_points": ["short string"],
  "concerns": ["short string"],
  "proposed_solutions": ["short string"],
  "decisions_taken": [{{"title": "string", "details": "short string", "decision_status": "suggestion|discussion|approved_in_principle|approved|deferred|rejected", "effective_date": "string|null"}}],
  "action_items": [{{"task_description": "string", "owner_name": "string|null", "due_date": "string|null", "related_issue": "string|null", "status": "pending|in_progress|completed"}}],
  "proposals_mentioned": [{{"title": "string", "status": "string|null"}}],
  "policies_mentioned": [{{"title": "string", "status": "string|null"}}],
  "suggested_thread_title": "short string|null"
}}

TEXT:
{text}"""


def _clean_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    if s.lower() in ("", "null", "none", "n/a", "not specified", "unknown", "tbd"):
        return None
    return s


def _dedupe_strings(items: List[str]) -> List[str]:
    seen = set()
    out = []
    for item in items:
        s = str(item).strip()
        if not s:
            continue
        key = re.sub(r"\s+", " ", s.lower())
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _merge_meeting_payloads(base: ExtractedMeeting, incoming: ExtractedMeeting) -> ExtractedMeeting:
    """Merge multi-chunk extractions for a single meeting without dropping information."""
    for field in (
        "title",
        "theme",
        "meeting_date",
        "start_time",
        "end_time",
        "venue",
        "chairperson",
        "summary",
        "suggested_thread_title",
    ):
        if not getattr(base, field) and getattr(incoming, field):
            setattr(base, field, getattr(incoming, field))
        elif field == "summary" and base.summary and incoming.summary and incoming.summary not in base.summary:
            base.summary = f"{base.summary} {incoming.summary}".strip()

    def _base_name(name: str) -> str:
        return re.sub(r"\s*\([^)]*\)\s*", " ", name).strip().lower()

    seen_att = {_base_name(a.name) for a in base.attendees if a.name}
    for a in incoming.attendees:
        if a.name and _base_name(a.name) not in seen_att:
            seen_att.add(_base_name(a.name))
            base.attendees.append(a)

    seen_issues = {i.title.strip().lower() for i in base.issues_raised if i.title}
    for issue in incoming.issues_raised:
        key = issue.title.strip().lower()
        if key and key not in seen_issues:
            seen_issues.add(key)
            base.issues_raised.append(issue)

    base.discussion_points = _dedupe_strings(base.discussion_points + incoming.discussion_points)
    base.concerns = _dedupe_strings(base.concerns + incoming.concerns)
    base.proposed_solutions = _dedupe_strings(base.proposed_solutions + incoming.proposed_solutions)

    seen_dec = {d.title.strip().lower() for d in base.decisions_taken if d.title}
    for d in incoming.decisions_taken:
        key = d.title.strip().lower()
        if key and key not in seen_dec:
            seen_dec.add(key)
            base.decisions_taken.append(d)

    seen_ai = {a.task_description.strip().lower() for a in base.action_items if a.task_description}
    for ai in incoming.action_items:
        key = ai.task_description.strip().lower()
        if key and key not in seen_ai:
            seen_ai.add(key)
            base.action_items.append(ai)

    seen_prop = {p.title.strip().lower() for p in base.proposals_mentioned if p.title}
    for p in incoming.proposals_mentioned:
        key = p.title.strip().lower()
        if key and key not in seen_prop:
            seen_prop.add(key)
            base.proposals_mentioned.append(p)

    seen_pol = {p.title.strip().lower() for p in base.policies_mentioned if p.title}
    for p in incoming.policies_mentioned:
        key = p.title.strip().lower()
        if key and key not in seen_pol:
            seen_pol.add(key)
            base.policies_mentioned.append(p)

    merged_warnings = _dedupe_strings(base.extraction_warnings + incoming.extraction_warnings)
    if base.meeting_date:
        merged_warnings = [w for w in merged_warnings if "meeting date was not explicitly found" not in w.lower()]
    if base.chairperson:
        merged_warnings = [w for w in merged_warnings if "chairperson was not explicitly found" not in w.lower()]
    base.extraction_warnings = merged_warnings
    return base


def _coerce_extracted_meeting(
    data: Dict[str, Any],
    seq_index: int,
    fallback_title: str,
    source_excerpt: str,
) -> ExtractedMeeting:
    warnings: List[str] = []

    invalid_att_statuses = {"not started", "not_started", "in progress", "in_progress", "completed", "pending", "blocked"}
    attendees: List[ExtractedAttendee] = []
    for raw in data.get("attendees") or []:
        if isinstance(raw, dict) and _clean_str(raw.get("name")):
            att_status = _clean_str(raw.get("attendance_status"))
            if att_status and att_status.lower() in invalid_att_statuses:
                att_status = None
            attendees.append(
                ExtractedAttendee(
                    name=_clean_str(raw.get("name")) or "",
                    role=_clean_str(raw.get("role")),
                    attendance_status=att_status,
                )
            )
        elif isinstance(raw, str) and raw.strip():
            attendees.append(ExtractedAttendee(name=raw.strip()))

    issues: List[ExtractedIssue] = []
    for raw in data.get("issues_raised") or []:
        if isinstance(raw, dict) and (_clean_str(raw.get("title")) or _clean_str(raw.get("description"))):
            title = _clean_str(raw.get("title")) or (_clean_str(raw.get("description")) or "")[:120]
            desc = _clean_str(raw.get("description")) or title
            try:
                issues.append(
                    ExtractedIssue(
                        title=title,
                        description=desc,
                        responsible_person=_clean_str(raw.get("responsible_person")),
                        priority=raw.get("priority") or "medium",
                        source_reference=_clean_str(raw.get("source_reference")),
                    )
                )
            except Exception as exc:
                warnings.append(f"Skipped malformed issue entry: {exc}")
        elif isinstance(raw, str) and raw.strip():
            issues.append(ExtractedIssue(title=raw.strip()[:120], description=raw.strip()))

    decisions: List[ExtractedDecision] = []
    for raw in data.get("decisions_taken") or []:
        if isinstance(raw, dict) and (_clean_str(raw.get("title")) or _clean_str(raw.get("details"))):
            title = _clean_str(raw.get("title")) or (_clean_str(raw.get("details")) or "")[:120]
            details = _clean_str(raw.get("details")) or title
            decisions.append(
                ExtractedDecision(
                    title=title,
                    details=details,
                    decision_status=raw.get("decision_status") or "discussion",
                    effective_date=_clean_str(raw.get("effective_date")),
                    source_reference=_clean_str(raw.get("source_reference")),
                )
            )
        elif isinstance(raw, str) and raw.strip():
            decisions.append(
                ExtractedDecision(title=raw.strip()[:120], details=raw.strip(), decision_status="discussion")
            )

    action_items: List[ExtractedActionItem] = []
    for raw in data.get("action_items") or []:
        if isinstance(raw, dict) and _clean_str(raw.get("task_description")):
            action_items.append(
                ExtractedActionItem(
                    task_description=_clean_str(raw.get("task_description")) or "",
                    owner_name=_clean_str(raw.get("owner_name")),
                    due_date=_clean_str(raw.get("due_date")),
                    related_issue=_clean_str(raw.get("related_issue")),
                    status=raw.get("status") or "pending",
                    source_reference=_clean_str(raw.get("source_reference")),
                )
            )
        elif isinstance(raw, str) and raw.strip():
            action_items.append(ExtractedActionItem(task_description=raw.strip()))

    def _parse_refs(key: str) -> List[ExtractedReference]:
        out: List[ExtractedReference] = []
        for raw in data.get(key) or []:
            if isinstance(raw, dict) and _clean_str(raw.get("title")):
                out.append(
                    ExtractedReference(
                        title=_clean_str(raw.get("title")) or "",
                        description=_clean_str(raw.get("description")),
                        status=_clean_str(raw.get("status")),
                        effective_date=_clean_str(raw.get("effective_date")),
                        source_reference=_clean_str(raw.get("source_reference")),
                    )
                )
            elif isinstance(raw, str) and raw.strip():
                out.append(ExtractedReference(title=raw.strip()))
        return out

    title = _clean_str(data.get("title")) or fallback_title
    if title and re.match(r"^administrative\s+decision[- ]support\s+tool\b", title, re.IGNORECASE):
        if fallback_title and not re.match(r"^administrative\s+decision[- ]support\s+tool\b", fallback_title, re.IGNORECASE):
            title = re.sub(r"^meeting\s*(?:no\.?\s*)?\d*\s*[:–\-]\s*", "", fallback_title, flags=re.IGNORECASE).strip() or fallback_title

    start_time = _clean_str(data.get("start_time"))
    end_time = _clean_str(data.get("end_time"))
    if start_time:
        tm = re.match(r"^(.+?)\s*[–\-]\s*(.+)$", start_time)
        if tm and any(mer in tm.group(1).upper() for mer in ("AM", "PM")):
            start_time = tm.group(1).strip()
            if not end_time:
                end_time = tm.group(2).strip()

    if not _clean_str(data.get("meeting_date")):
        warnings.append("Meeting date was not explicitly found in source text.")
    if not _clean_str(data.get("chairperson")):
        warnings.append("Chairperson was not explicitly found in source text.")

    return ExtractedMeeting(
        sequence_index=seq_index,
        title=title,
        theme=_clean_str(data.get("theme")),
        meeting_date=_clean_str(data.get("meeting_date")),
        start_time=start_time,
        end_time=end_time,
        venue=_clean_str(data.get("venue")),
        chairperson=_clean_str(data.get("chairperson")),
        attendees=attendees,
        summary=_clean_str(data.get("summary")),
        issues_raised=issues,
        discussion_points=_dedupe_strings([str(x) for x in (data.get("discussion_points") or []) if _clean_str(x)]),
        concerns=_dedupe_strings([str(x) for x in (data.get("concerns") or []) if _clean_str(x)]),
        proposed_solutions=_dedupe_strings([str(x) for x in (data.get("proposed_solutions") or []) if _clean_str(x)]),
        decisions_taken=decisions,
        action_items=action_items,
        proposals_mentioned=_parse_refs("proposals_mentioned"),
        policies_mentioned=_parse_refs("policies_mentioned"),
        source_excerpt=source_excerpt,
        suggested_thread_title=_clean_str(data.get("suggested_thread_title")) or _clean_str(data.get("theme")),
        extraction_warnings=warnings,
    )


def parse_flexible_date(date_str: Optional[str]) -> Optional[date]:
    """Best-effort ISO/common date parser; returns None without inventing dates."""
    if not date_str:
        return None
    s = date_str.strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    from datetime import datetime as dt

    for fmt in (
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%d %B %Y",
        "%d %b %Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%d %B, %Y",
        "%d %b, %Y",
    ):
        try:
            return dt.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


async def extract_meetings_from_text(
    raw_text: str,
    ollama_client: Optional[OllamaClient] = None,
    on_progress=None,
) -> Tuple[List[ExtractedMeeting], str, Optional[str]]:
    """Segment raw MOM text into individual meetings and extract each via Ollama.

    Optional `on_progress(current_idx, total, label, partial_meetings)` callback persists
    incremental background job status after each meeting without running parallel CPU jobs.
    """
    settings = get_settings()
    client = ollama_client or OllamaClient()
    segments = segment_meetings(raw_text)
    if not segments:
        raise OllamaError("Document text is empty after parsing.")

    extracted: List[ExtractedMeeting] = []
    warnings: List[str] = []
    primary_model = client.model
    fallback_model = (client.fallback_model or "").strip()
    active_model = primary_model
    tried_fallback = False

    # Free any conflicting model (e.g. nomic-embed-text or leftover 3B/7B) before starting extraction
    await client.release_unused_models(keep_model=active_model)

    for idx, (label, seg_text) in enumerate(segments, start=1):
        if on_progress:
            on_progress(idx, len(segments), label, list(extracted))

        chunks = chunk_text(seg_text, max_chars=settings.ollama_max_chunk_chars)
        merged: Optional[ExtractedMeeting] = None

        for c_idx, chunk in enumerate(chunks, start=1):
            note = f"meeting {idx} of {len(segments)}"
            if len(chunks) > 1:
                note += f", section {c_idx} of {len(chunks)}"
            prompt = EXTRACTION_USER_TEMPLATE.format(chunk_note=note, text=chunk)

            raw_json: Optional[Dict[str, Any]] = None
            last_err: Optional[Exception] = None
            # Try current model (at most 2 attempts for malformed JSON); on memory/missing error,
            # unload all models and switch ONCE to the configured smaller fallback model.
            while raw_json is None:
                model_failed_resource = False
                for attempt in range(2):
                    try:
                        raw_json = await client.chat_json(
                            EXTRACTION_SYSTEM_PROMPT,
                            prompt,
                            model_override=active_model,
                        )
                        break
                    except OllamaInvalidJSONError as exc:
                        last_err = exc
                        logger.warning(
                            "Malformed JSON from Ollama model '%s' (meeting %d chunk %d attempt %d): %s",
                            active_model, idx, c_idx, attempt + 1, exc,
                        )
                    except (OllamaMemoryError, OllamaModelMissingError) as exc:
                        last_err = exc
                        model_failed_resource = True
                        logger.warning(
                            "Model '%s' failed due to memory/availability (meeting %d chunk %d): %s",
                            active_model, idx, c_idx, exc,
                        )
                        break
                    except (OllamaUnavailableError, OllamaTimeoutError):
                        raise

                if raw_json is not None:
                    break

                if model_failed_resource:
                    await client.release_unused_models(keep_model="")
                    gc.collect()
                    if not tried_fallback and fallback_model and fallback_model != active_model:
                        tried_fallback = True
                        prev_model = active_model
                        active_model = fallback_model
                        note_msg = (
                            f"Primary model '{prev_model}' could not run due to limited memory or availability; "
                            f"extraction switched to fallback model '{active_model}'. Please review extracted fields."
                        )
                        warnings.append(note_msg)
                        logger.info("Switching MOM extraction from '%s' to fallback '%s'.", prev_model, active_model)
                        continue
                    # No fallback left or fallback also failed
                    if last_err:
                        raise last_err
                    raise OllamaError("Extraction model could not be loaded.")

                raise OllamaInvalidJSONError(
                    f"AI returned invalid JSON for '{label}' (section {c_idx}) using '{active_model}': {last_err}"
                )

            item = _coerce_extracted_meeting(raw_json, idx, label, seg_text)
            if merged is None:
                merged = item
            else:
                merged = _merge_meeting_payloads(merged, item)

        if merged:
            # Reconcile LLM extraction with deterministic document structure (metadata, attendees,
            # tagged decisions/suggestions, tables, bullet owners) and deduplicate across chunks.
            merged = reconcile_with_source(merged, seg_text)
            # Ensure source_excerpt always holds the full meeting section text for split-screen verification
            merged.source_excerpt = seg_text
            extracted.append(merged)
            if on_progress:
                on_progress(idx, len(segments), label, list(extracted))
        gc.collect()

    if not extracted:
        raise OllamaError("No meetings could be extracted from the uploaded document.")

    warning = " ".join(_dedupe_strings(warnings)) if warnings else None
    return extracted, active_model, warning


def build_manual_skeletons(raw_text: str) -> List[ExtractedMeeting]:
    """Create blank, editable meeting skeletons segmented from raw text when Ollama is unavailable.
    Never fabricates fields — only passes detected meeting label and raw source text for manual review.
    """
    segments = segment_meetings(raw_text)
    if not segments:
        return [
            ExtractedMeeting(
                sequence_index=1,
                title="Meeting 1 (Manual Entry)",
                source_excerpt=raw_text,
                extraction_warnings=["Ollama was unavailable. Please enter meeting details manually."],
            )
        ]
    return [
        ExtractedMeeting(
            sequence_index=idx,
            title=label,
            source_excerpt=seg_text,
            extraction_warnings=["Ollama was unavailable. Source text preserved for manual verification and entry."],
        )
        for idx, (label, seg_text) in enumerate(segments, start=1)
    ]

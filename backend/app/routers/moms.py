import asyncio
from datetime import datetime, timezone
import gc
import logging
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database import SessionLocal, get_db
from app.models import (
    ActionItem,
    Attendee,
    Decision,
    DecisionHistory,
    ExtractionStatus,
    Issue,
    IssueStatus,
    Meeting,
    MomDocument,
    Thread,
    User,
)
from app.schemas import (
    ExtractedMeeting,
    MomDocumentDetail,
    MomDocumentListItem,
    MomJobStatusResponse,
    VerifyMomRequest,
)
from app.security import require_faculty, require_faculty_or_hod
from app.services.code_gen import next_issue_code
from app.services.document_parser import DocumentParseError, parse_document
from app.services.extraction_service import (
    build_manual_skeletons,
    extract_meetings_from_text,
    parse_flexible_date,
)
from app.services.meeting_segmenter import segment_meetings
from app.services.ollama_client import (
    FRIENDLY_MEMORY_ERROR,
    OllamaError,
    OllamaInvalidJSONError,
    OllamaMemoryError,
    OllamaModelMissingError,
    OllamaTimeoutError,
    OllamaUnavailableError,
)
from app.services.rag_service import index_verified_meeting, invalidate_query_cache
from app.services.storage_service import validate_and_store_upload

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/moms", tags=["MOM Documents"])

# Single serial lock prevents running multiple CPU-heavy Ollama extraction jobs simultaneously
_EXTRACTION_LOCK = asyncio.Lock()
_ACTIVE_TASKS: set[asyncio.Task] = set()


def get_extraction_queue_state() -> dict:
    return {
        "active_jobs": len(_ACTIVE_TASKS),
        "queue_locked": _EXTRACTION_LOCK.locked(),
    }


def _doc_to_list_item(doc: MomDocument) -> MomDocumentListItem:
    titles: List[str] = []
    dates: List[Optional[str]] = []
    if doc.meetings:
        for m in sorted(doc.meetings, key=lambda x: x.sequence_index):
            titles.append(m.title)
            dates.append(m.meeting_date.isoformat() if m.meeting_date else m.meeting_date_text)
    elif doc.raw_extracted_payload and isinstance(doc.raw_extracted_payload, dict):
        for m in doc.raw_extracted_payload.get("meetings", []):
            if isinstance(m, dict):
                titles.append(m.get("title") or "Untitled Meeting")
                dates.append(m.get("meeting_date"))

    return MomDocumentListItem(
        id=doc.id,
        original_filename=doc.original_filename,
        file_ext=doc.file_ext,
        file_size_bytes=doc.file_size_bytes,
        title_hint=doc.title_hint,
        extraction_status=doc.extraction_status,
        extraction_error=doc.extraction_error,
        extraction_model=doc.extraction_model,
        meeting_count=doc.meeting_count,
        is_verified=doc.is_verified,
        uploaded_by_name=doc.uploaded_by.full_name if doc.uploaded_by else None,
        verified_by_name=doc.verified_by.full_name if doc.verified_by else None,
        meeting_titles=titles,
        meeting_dates=dates,
        job_status=doc.job_status or "uploaded",
        job_current_meeting=doc.job_current_meeting or 0,
        job_total_meetings=doc.job_total_meetings or doc.meeting_count or 0,
        job_current_label=doc.job_current_label,
        job_progress_message=doc.job_progress_message,
        job_started_at=doc.job_started_at,
        job_completed_at=doc.job_completed_at,
        created_at=doc.created_at,
        verified_at=doc.verified_at,
    )


def _meeting_to_extracted(m: Meeting) -> ExtractedMeeting:
    return ExtractedMeeting(
        sequence_index=m.sequence_index,
        title=m.title,
        theme=m.theme,
        meeting_date=m.meeting_date.isoformat() if m.meeting_date else m.meeting_date_text,
        start_time=m.start_time,
        end_time=m.end_time,
        venue=m.venue,
        chairperson=m.chairperson,
        attendees=[
            {"name": a.name, "role": a.role, "attendance_status": a.attendance_status}
            for a in m.attendees
        ],
        summary=m.summary,
        issues_raised=[
            {
                "title": i.title,
                "description": i.description,
                "responsible_person": i.responsible_person,
                "priority": i.priority,
                "source_reference": i.source_reference,
            }
            for i in m.issues
        ],
        discussion_points=m.discussion_points or [],
        concerns=m.concerns or [],
        proposed_solutions=m.proposed_solutions or [],
        decisions_taken=[
            {
                "title": d.title,
                "details": d.details,
                "decision_status": d.decision_status,
                "effective_date": d.effective_date.isoformat() if d.effective_date else d.effective_date_text,
                "source_reference": d.source_reference,
            }
            for d in m.decisions
        ],
        action_items=[
            {
                "task_description": a.task_description,
                "owner_name": a.owner_name,
                "due_date": a.due_date.isoformat() if a.due_date else a.due_date_text,
                "status": a.status,
                "source_reference": a.source_reference,
            }
            for a in m.action_items
        ],
        proposals_mentioned=m.proposals_mentioned or [],
        policies_mentioned=m.policies_mentioned or [],
        source_excerpt=m.source_excerpt,
        thread_id=m.thread_id,
    )


async def _run_extraction_for_document(doc: MomDocument, db: Session) -> None:
    """Run Ollama extraction safely with persistent job status & per-meeting progress updates."""
    now = datetime.now(timezone.utc)
    doc.extraction_status = ExtractionStatus.PROCESSING
    doc.extraction_error = None
    doc.job_status = "extracting"
    doc.job_started_at = now
    doc.job_completed_at = None
    doc.job_progress_message = "Parsing document and detecting meeting boundaries..."
    db.commit()

    if not doc.raw_text:
        try:
            raw_text, page_count = parse_document(doc.file_path, doc.file_ext)
            doc.raw_text = raw_text
            doc.page_count = page_count
            db.commit()
        except DocumentParseError as exc:
            doc.extraction_status = ExtractionStatus.FAILED
            doc.extraction_error = str(exc)
            doc.job_status = "failed"
            doc.job_progress_message = str(exc)[:450]
            doc.job_completed_at = datetime.now(timezone.utc)
            db.commit()
            return

    segments = segment_meetings(doc.raw_text)
    doc.job_total_meetings = len(segments)
    doc.meeting_count = len(segments)
    db.commit()

    def _on_progress(current_idx: int, total: int, label: str, partial: List[ExtractedMeeting]) -> None:
        doc.job_status = "extracting"
        doc.job_current_meeting = current_idx
        doc.job_total_meetings = total
        doc.job_current_label = (label or f"Meeting {current_idx}")[:240]
        doc.job_progress_message = f"Extracting meeting {current_idx} of {total}: {label[:160]}"
        if partial:
            doc.raw_extracted_payload = {
                "meetings": [m.model_dump(mode="json") for m in partial],
                "partial": len(partial) < total,
            }
        db.commit()

    try:
        meetings, model_used, warning = await extract_meetings_from_text(
            doc.raw_text, on_progress=_on_progress
        )
        doc.extraction_model = model_used
        doc.meeting_count = len(meetings)
        doc.raw_extracted_payload = {
            "meetings": [m.model_dump(mode="json") for m in meetings],
            "warning": warning,
        }
        doc.extraction_status = ExtractionStatus.AWAITING_VERIFICATION
        doc.extraction_error = warning
        doc.job_status = "review_required"
        doc.job_current_meeting = len(meetings)
        doc.job_total_meetings = len(meetings)
        doc.job_current_label = None
        doc.job_progress_message = f"Extracted {len(meetings)} meeting(s). Ready for faculty review."
        doc.job_completed_at = datetime.now(timezone.utc)
    except OllamaMemoryError as exc:
        logger.error("MOM doc %s failed due to insufficient system memory: %s", doc.id, exc)
        skeletons = build_manual_skeletons(doc.raw_text)
        doc.meeting_count = len(skeletons)
        doc.raw_extracted_payload = {
            "meetings": [m.model_dump(mode="json") for m in skeletons],
            "manual_fallback": True,
        }
        doc.extraction_status = ExtractionStatus.FAILED
        doc.extraction_error = FRIENDLY_MEMORY_ERROR
        doc.job_status = "failed"
        doc.job_current_label = None
        doc.job_progress_message = FRIENDLY_MEMORY_ERROR[:450]
        doc.job_completed_at = datetime.now(timezone.utc)
    except (OllamaUnavailableError, OllamaModelMissingError) as exc:
        skeletons = build_manual_skeletons(doc.raw_text)
        doc.meeting_count = len(skeletons)
        doc.raw_extracted_payload = {
            "meetings": [m.model_dump(mode="json") for m in skeletons],
            "manual_fallback": True,
        }
        doc.extraction_status = ExtractionStatus.MANUAL_ENTRY
        doc.extraction_error = (
            f"{exc} Your document has been safely saved. You can retry extraction once Ollama is running, "
            "or enter and verify the meeting details manually."
        )
        doc.job_status = "review_required"
        doc.job_current_label = None
        doc.job_progress_message = "Ollama unavailable — saved for manual review or retry."
        doc.job_completed_at = datetime.now(timezone.utc)
    except (OllamaTimeoutError, OllamaInvalidJSONError, OllamaError) as exc:
        skeletons = build_manual_skeletons(doc.raw_text)
        doc.meeting_count = len(skeletons)
        doc.raw_extracted_payload = {
            "meetings": [m.model_dump(mode="json") for m in skeletons],
            "manual_fallback": True,
        }
        doc.extraction_status = ExtractionStatus.FAILED
        doc.extraction_error = f"{exc} Document preserved; you may retry extraction or complete fields manually."
        doc.job_status = "failed"
        doc.job_current_label = None
        doc.job_progress_message = str(exc)[:450]
        doc.job_completed_at = datetime.now(timezone.utc)

    db.commit()


async def _background_extraction_worker(doc_id: int) -> None:
    """Runs queued extraction jobs one at a time so CPU-only Ollama never thrashing."""
    async with _EXTRACTION_LOCK:
        db = SessionLocal()
        try:
            doc = db.get(MomDocument, doc_id)
            if not doc or doc.is_verified:
                return
            await _run_extraction_for_document(doc, db)
        except Exception as exc:
            logger.exception("Background MOM extraction failed for doc %s: %s", doc_id, exc)
            try:
                doc = db.get(MomDocument, doc_id)
                if doc:
                    doc.extraction_status = ExtractionStatus.FAILED
                    doc.job_status = "failed"
                    doc.extraction_error = f"Background extraction error: {exc}"
                    doc.job_progress_message = str(exc)[:450]
                    doc.job_completed_at = datetime.now(timezone.utc)
                    db.commit()
            except Exception:
                pass
        finally:
            db.close()
            gc.collect()


def _schedule_extraction_job(doc_id: int) -> None:
    task = asyncio.create_task(_background_extraction_worker(doc_id))
    _ACTIVE_TASKS.add(task)
    task.add_done_callback(_ACTIVE_TASKS.discard)


@router.get("", response_model=List[MomDocumentListItem])
def list_moms(
    response: Response,
    search: Optional[str] = Query(default=None),
    status_filter: Optional[ExtractionStatus] = Query(default=None, alias="status"),
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    q = (
        db.query(MomDocument)
        .options(
            joinedload(MomDocument.uploaded_by),
            joinedload(MomDocument.verified_by),
            selectinload(MomDocument.meetings),
        )
        .filter(MomDocument.department_id == current_user.department_id)
    )
    if status_filter:
        q = q.filter(MomDocument.extraction_status == status_filter)
    docs = q.order_by(MomDocument.created_at.desc()).all()

    items = [_doc_to_list_item(d) for d in docs]
    if search:
        s = search.strip().lower()
        items = [
            it
            for it in items
            if s in it.original_filename.lower()
            or s in (it.title_hint or "").lower()
            or s in (it.uploaded_by_name or "").lower()
            or any(s in t.lower() for t in it.meeting_titles)
        ]
    response.headers["X-Total-Count"] = str(len(items))
    if limit is not None:
        items = items[offset : offset + limit]
    return items


@router.post("/upload", response_model=MomDocumentDetail, status_code=status.HTTP_201_CREATED)
async def upload_mom(
    file: UploadFile = File(...),
    title_hint: Optional[str] = Form(default=None),
    async_job: bool = Query(default=False),
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    """Faculty-only MOM upload.
    When `async_job=true`, persists file & detected meeting boundaries immediately and queues
    extraction in the background so users can navigate freely across the portal.
    """
    stored = await validate_and_store_upload(file, db)

    raw_text = None
    page_count = None
    parse_error = None
    try:
        raw_text, page_count = parse_document(stored["file_path"], stored["file_ext"])
    except DocumentParseError as exc:
        parse_error = str(exc)

    skeletons = build_manual_skeletons(raw_text) if raw_text else []
    doc = MomDocument(
        department_id=current_user.department_id,
        uploaded_by_id=current_user.id,
        title_hint=title_hint.strip() if title_hint else None,
        raw_text=raw_text,
        page_count=page_count,
        meeting_count=len(skeletons),
        raw_extracted_payload=(
            {"meetings": [m.model_dump(mode="json") for m in skeletons], "queued": True}
            if (async_job and skeletons)
            else None
        ),
        extraction_status=(
            ExtractionStatus.FAILED
            if parse_error
            else (ExtractionStatus.PROCESSING if async_job else ExtractionStatus.UPLOADED)
        ),
        extraction_error=parse_error,
        job_status="failed" if parse_error else ("queued" if async_job else "uploaded"),
        job_total_meetings=len(skeletons),
        job_current_meeting=0,
        job_progress_message=(
            parse_error[:450]
            if parse_error
            else (
                f"Queued for extraction ({len(skeletons)} meeting(s) detected)..."
                if async_job
                else None
            )
        ),
        **stored,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    if not parse_error:
        if async_job:
            _schedule_extraction_job(doc.id)
        else:
            await _run_extraction_for_document(doc, db)
            db.refresh(doc)

    return _build_detail(doc)


def _build_detail(doc: MomDocument) -> MomDocumentDetail:
    base = _doc_to_list_item(doc)
    extracted: List[ExtractedMeeting] = []

    if doc.is_verified and doc.meetings:
        extracted = [_meeting_to_extracted(m) for m in sorted(doc.meetings, key=lambda x: x.sequence_index)]
    elif doc.raw_extracted_payload and isinstance(doc.raw_extracted_payload, dict):
        for raw_m in doc.raw_extracted_payload.get("meetings", []):
            try:
                extracted.append(ExtractedMeeting.model_validate(raw_m))
            except Exception:
                continue

    return MomDocumentDetail(
        **base.model_dump(),
        raw_text=doc.raw_text,
        page_count=doc.page_count,
        file_hash=doc.file_hash,
        extracted_meetings=extracted,
        saved_meeting_ids=[m.id for m in sorted(doc.meetings, key=lambda x: x.sequence_index)],
    )


@router.get("/{mom_id}/job-status", response_model=MomJobStatusResponse)
def get_mom_job_status(
    mom_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    doc = db.query(MomDocument).filter(
        MomDocument.id == mom_id,
        MomDocument.department_id == current_user.department_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="MOM document not found.")
    return MomJobStatusResponse(
        id=doc.id,
        original_filename=doc.original_filename,
        extraction_status=doc.extraction_status,
        extraction_error=doc.extraction_error,
        is_verified=doc.is_verified,
        job_status=doc.job_status or "uploaded",
        job_current_meeting=doc.job_current_meeting or 0,
        job_total_meetings=doc.job_total_meetings or doc.meeting_count or 0,
        job_current_label=doc.job_current_label,
        job_progress_message=doc.job_progress_message,
        job_started_at=doc.job_started_at,
        job_completed_at=doc.job_completed_at,
    )


@router.get("/{mom_id}", response_model=MomDocumentDetail)
def get_mom_detail(
    mom_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    doc = db.query(MomDocument).filter(
        MomDocument.id == mom_id,
        MomDocument.department_id == current_user.department_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="MOM document not found.")
    return _build_detail(doc)


@router.get("/{mom_id}/download")
def download_mom_file(
    mom_id: int,
    current_user: User = Depends(require_faculty_or_hod),
    db: Session = Depends(get_db),
):
    doc = db.query(MomDocument).filter(
        MomDocument.id == mom_id,
        MomDocument.department_id == current_user.department_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="MOM document not found.")
    path = Path(doc.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Stored file not found on disk.")
    return FileResponse(path=str(path), filename=doc.original_filename, media_type=doc.mime_type)


@router.post("/{mom_id}/retry-extraction", response_model=MomDocumentDetail)
async def retry_extraction(
    mom_id: int,
    async_job: bool = Query(default=False),
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    doc = db.query(MomDocument).filter(
        MomDocument.id == mom_id,
        MomDocument.department_id == current_user.department_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="MOM document not found.")
    if doc.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This MOM has already been verified and saved. Re-extraction is disabled to preserve verified records.",
        )

    if async_job:
        doc.extraction_status = ExtractionStatus.PROCESSING
        doc.extraction_error = None
        doc.job_status = "queued"
        doc.job_current_meeting = 0
        doc.job_progress_message = "Queued for retry extraction..."
        db.commit()
        db.refresh(doc)
        _schedule_extraction_job(doc.id)
    else:
        await _run_extraction_for_document(doc, db)
        db.refresh(doc)

    return _build_detail(doc)


@router.post("/{mom_id}/verify", response_model=MomDocumentDetail)
async def verify_and_save_mom(
    mom_id: int,
    payload: VerifyMomRequest,
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    """Persist faculty-verified meeting data, issues, decisions, and action items.
    IMPORTANT: Never auto-creates approved Policy records from MOM text.
    """
    doc = db.query(MomDocument).filter(
        MomDocument.id == mom_id,
        MomDocument.department_id == current_user.department_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="MOM document not found.")

    if doc.is_verified:
        for existing_m in list(doc.meetings):
            has_linked_proposal = any(bool(i.proposals) for i in existing_m.issues)
            if has_linked_proposal:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot overwrite verified meetings that already have linked proposals. Edit individual issues or meetings instead.",
                )
        for existing_m in list(doc.meetings):
            for iss in list(existing_m.issues):
                db.delete(iss)
            for ai in list(existing_m.action_items):
                db.delete(ai)
            db.delete(existing_m)
        db.flush()

    created_meetings: List[Meeting] = []
    for idx, m_in in enumerate(payload.meetings, start=1):
        title = (m_in.title or "").strip()
        if not title:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Meeting #{idx} must have a title before verification.",
            )

        thread_id = m_in.thread_id
        if thread_id:
            th = db.query(Thread).filter(
                Thread.id == thread_id,
                Thread.department_id == current_user.department_id,
            ).first()
            if not th:
                thread_id = None

        parsed_date = parse_flexible_date(m_in.meeting_date)
        meeting = Meeting(
            mom_document_id=doc.id,
            thread_id=thread_id,
            sequence_index=idx,
            title=title,
            theme=m_in.theme,
            meeting_date=parsed_date,
            meeting_date_text=m_in.meeting_date,
            start_time=m_in.start_time,
            end_time=m_in.end_time,
            venue=m_in.venue,
            chairperson=m_in.chairperson,
            summary=m_in.summary,
            discussion_points=m_in.discussion_points,
            concerns=m_in.concerns,
            proposed_solutions=m_in.proposed_solutions,
            proposals_mentioned=[p.model_dump(mode="json") for p in m_in.proposals_mentioned],
            policies_mentioned=[p.model_dump(mode="json") for p in m_in.policies_mentioned],
            source_excerpt=m_in.source_excerpt,
            is_verified=True,
        )
        db.add(meeting)
        db.flush()

        for att in m_in.attendees:
            if att.name and att.name.strip():
                db.add(
                    Attendee(
                        meeting_id=meeting.id,
                        name=att.name.strip(),
                        role=att.role,
                        attendance_status=att.attendance_status,
                    )
                )

        issue_map = {}
        for iss in m_in.issues_raised:
            if not (iss.title or iss.description):
                continue
            code = next_issue_code(db)
            i_obj = Issue(
                issue_code=code,
                department_id=current_user.department_id,
                thread_id=thread_id,
                meeting_id=meeting.id,
                title=(iss.title or iss.description)[:300],
                description=iss.description or iss.title,
                responsible_person=iss.responsible_person,
                priority=iss.priority,
                status=IssueStatus.OPEN,
                source_reference=iss.source_reference or f"{title}",
                is_from_mom=True,
                created_by_id=current_user.id,
            )
            db.add(i_obj)
            db.flush()
            issue_map[i_obj.title.lower()] = i_obj

        for dec in m_in.decisions_taken:
            if not (dec.title or dec.details):
                continue
            db.add(
                Decision(
                    meeting_id=meeting.id,
                    thread_id=thread_id,
                    title=(dec.title or dec.details)[:300],
                    details=dec.details or dec.title,
                    decision_status=dec.decision_status,
                    effective_date=parse_flexible_date(dec.effective_date),
                    effective_date_text=dec.effective_date,
                    source_reference=dec.source_reference or f"{title}",
                )
            )

        for ai in m_in.action_items:
            if not ai.task_description or not ai.task_description.strip():
                continue
            linked_issue_id = None
            if ai.related_issue:
                rel_low = ai.related_issue.strip().lower()
                for k, v in issue_map.items():
                    if rel_low in k or k in rel_low:
                        linked_issue_id = v.id
                        break
            db.add(
                ActionItem(
                    meeting_id=meeting.id,
                    issue_id=linked_issue_id,
                    thread_id=thread_id,
                    task_description=ai.task_description.strip(),
                    owner_name=ai.owner_name,
                    created_by_id=current_user.id,
                    due_date=parse_flexible_date(ai.due_date),
                    due_date_text=ai.due_date,
                    status=ai.status,
                    source_reference=ai.source_reference or f"{title}",
                )
            )

        created_meetings.append(meeting)

    doc.is_verified = True
    doc.extraction_status = ExtractionStatus.VERIFIED
    doc.extraction_error = None
    doc.job_status = "completed"
    doc.job_current_meeting = len(created_meetings)
    doc.job_total_meetings = len(created_meetings)
    doc.job_current_label = None
    doc.job_progress_message = f"Verified and saved {len(created_meetings)} meeting(s)."
    doc.job_completed_at = datetime.now(timezone.utc)
    doc.meeting_count = len(created_meetings)
    doc.verified_by_id = current_user.id
    doc.verified_at = datetime.now(timezone.utc)
    doc.raw_extracted_payload = {
        "meetings": [m.model_dump(mode="json") for m in payload.meetings],
        "verified": True,
    }

    db.add(
        DecisionHistory(
            department_id=current_user.department_id,
            event_type="mom_verified",
            title=f"Verified {doc.original_filename} ({len(created_meetings)} meeting{'s' if len(created_meetings) != 1 else ''})",
            description=f"{current_user.full_name} verified extracted MOM records: "
            + ", ".join(m.title for m in created_meetings[:5]),
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            meeting_id=created_meetings[0].id if created_meetings else None,
            thread_id=created_meetings[0].thread_id if created_meetings else None,
        )
    )
    db.commit()

    for meeting in created_meetings:
        db.refresh(meeting)
        await index_verified_meeting(db, meeting, generate_vectors=True)
    invalidate_query_cache()

    db.refresh(doc)
    return _build_detail(doc)


@router.delete("/{mom_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mom(
    mom_id: int,
    current_user: User = Depends(require_faculty),
    db: Session = Depends(get_db),
):
    doc = db.query(MomDocument).filter(
        MomDocument.id == mom_id,
        MomDocument.department_id == current_user.department_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=404, detail="MOM document not found.")
    if doc.is_verified and any(bool(i.proposals) for m in doc.meetings for i in m.issues):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a MOM whose verified issues are linked to proposals.",
        )
    path = Path(doc.file_path)
    db.delete(doc)
    db.commit()
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass

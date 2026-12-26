import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.models import (
    ActionItemStatus,
    DecisionStatus,
    ExtractionStatus,
    MomDocument,
)
from app.routers import moms as moms_router
from app.schemas import (
    ExtractedActionItem,
    ExtractedDecision,
    ExtractedMeeting,
)
from app.services.extraction_service import extract_meetings_from_text
from app.services.mom_deterministic import reconcile_with_source
from app.services.ollama_client import (
    OllamaClient,
    OllamaMemoryError,
    OllamaModelMissingError,
)


def test_deterministic_reconciliation_separates_decisions_suggestions_and_actions():
    seg = """# Theme Focus: Student Internship Readiness
# Meeting: Structured Internship Readiness Initiative
[TABLE]
Date | January 14, 2027
Time | 02:00 PM – 04:15 PM
Venue | Block C Conference Room
[/TABLE]

## Attendees
- Dr. Meera Krishnan (Dean, School of CSE) — Chair
- Dr. Rahul Bhat (HoD, Training)

## 3. Decisions
DEC-01 — Semester readiness assessment (Approved). Conduct at start of each semester.
DEC-02 — Project-readiness review (Approved in principle). Rubric to be finalized.
DEC-03 — Centralized placement tracker (Deferred). Deferred pending privacy review.

## 4. Action Items
[TABLE]
ID | Action item | Owner | Due date | Initial status
AI-01 | Prepare assessment blueprint. | Dr. Rahul Bhat | January 22, 2027 | Not Started
AI-02 | Draft evaluation rubric. | | | Not Started
[/TABLE]

## 5. Suggestions (Not Formally Approved)
SUG-01 — Peer-led coding clinics. Recorded for consideration; no formal approval was granted.
"""
    # Simulate noisy 1.5B LLM output: wrong title, missed DEC-03, action echoed as discussion,
    # decision echoed as action, duplicate deferred decision, suggestion promoted to approved!
    noisy = ExtractedMeeting(
        sequence_index=1,
        title="Administrative Decision-Support Tool",
        meeting_date="2027-01-14",
        start_time="02:00 PM - 04:15 PM",
        end_time=None,
        chairperson="Dr. Meera Krishnan",
        decisions_taken=[
            ExtractedDecision(title="Semester readiness assessment", details="Conduct at start", decision_status="approved"),
            ExtractedDecision(title="Peer-led coding clinics", details="Approved", decision_status="approved"),
            ExtractedDecision(title="Prepare assessment blueprint", details="Dr. Rahul Bhat", decision_status="discussion"),
        ],
        action_items=[
            ExtractedActionItem(task_description="Approved the semester readiness assessment", owner_name=None, due_date=None),
            ExtractedActionItem(task_description="Deferred pending privacy review", owner_name=None, due_date=None),
            ExtractedActionItem(task_description="Prepare assessment blueprint.", owner_name="Dr. Rahul Bhat", due_date="2027-01-22"),
        ],
        extraction_warnings=["Chairperson was not explicitly found in source text."],
    )

    rec = reconcile_with_source(noisy, seg)

    assert rec.title == "Structured Internship Readiness Initiative"
    assert rec.start_time == "02:00 PM"
    assert rec.end_time == "04:15 PM"
    assert rec.venue == "Block C Conference Room"
    assert rec.chairperson == "Dr. Meera Krishnan"
    assert len(rec.attendees) == 2
    assert rec.extraction_warnings == []

    # Check exact decisions & suggestions: zero missed DEC-03, SUG-01 kept as suggestion, no task leaked
    by_ref = {d.source_reference: d for d in rec.decisions_taken}
    assert set(by_ref.keys()) == {"DEC-01", "DEC-02", "DEC-03", "SUG-01"}
    assert by_ref["DEC-01"].decision_status == DecisionStatus.APPROVED
    assert by_ref["DEC-02"].decision_status == DecisionStatus.APPROVED_IN_PRINCIPLE
    assert by_ref["DEC-03"].decision_status == DecisionStatus.DEFERRED
    assert by_ref["SUG-01"].decision_status == DecisionStatus.SUGGESTION
    assert len(rec.decisions_taken) == 4

    # Check exact action items: missing owner/date on AI-02 NOT fabricated, decisions NOT leaked
    assert len(rec.action_items) == 2
    ai_by_ref = {a.source_reference: a for a in rec.action_items}
    assert ai_by_ref["AI-01"].owner_name == "Dr. Rahul Bhat"
    assert ai_by_ref["AI-01"].due_date == "2027-01-22"
    assert ai_by_ref["AI-02"].owner_name is None
    assert ai_by_ref["AI-02"].due_date is None


def test_deterministic_prose_bullet_owner_extraction():
    seg = """## Meeting 1: Lab Planning & Policy
- Date: October 12, 2026
- Time: 10:00 AM – 11:30 AM
- Venue: Senate Room

### Attendees:
- Dr. Arvind Sharma (Dean) — Chair

### Decisions & Action Items
- Policy Approval: Approved in principle the transition of CSE101 from 3-0-0 to 1-1-1.
- Infrastructure Audit: Dr. Meenakshi Sundaram and the IT Services Directorate to submit a capacity report by October 25, 2026.
- Proposal Drafting: Curriculum Cell to draft the formal proposal for Academic Council review.
"""
    llm = ExtractedMeeting(
        sequence_index=1,
        title="Administrative Decision-Support Tool",
        decisions_taken=[
            ExtractedDecision(title="Policy Approval", details="Approved in principle CSE101", decision_status="approved_in_principle"),
        ],
        action_items=[
            ExtractedActionItem(task_description="Submit capacity report by October 25, 2026.", owner_name=None, due_date="2026-10-25"),
            ExtractedActionItem(task_description="Approved in principle the transition of CSE101 from 3-0-0 to 1-1-1.", owner_name=None),
        ],
    )
    rec = reconcile_with_source(llm, seg)
    assert rec.title == "Lab Planning & Policy"
    assert len(rec.decisions_taken) == 1
    assert rec.decisions_taken[0].decision_status == DecisionStatus.APPROVED_IN_PRINCIPLE
    assert len(rec.action_items) == 2
    assert rec.action_items[0].owner_name == "Dr. Meenakshi Sundaram and the IT Services Directorate"
    assert rec.action_items[0].due_date == "2026-10-25"
    assert rec.action_items[1].owner_name == "Curriculum Cell"
    assert rec.action_items[1].due_date is None


@pytest.mark.asyncio
async def test_fallback_triggers_when_primary_model_deliberately_missing():
    sample_text = """## Meeting 1: Quick Test
- Date: January 10, 2027
- Venue: Room 101
### Attendees:
- Dr. Test Chair (Dean) — Chair
### Decisions & Action Items
- Policy Approval: Approved the test guideline.
"""
    calls = []

    async def fake_chat_json(sys_p, usr_p, model_override=None, **kwargs):
        calls.append(model_override)
        if model_override == "missing-primary:99b":
            raise OllamaModelMissingError("Model 'missing-primary:99b' not found.")
        return {
            "title": "Quick Test",
            "meeting_date": "2027-01-10",
            "venue": "Room 101",
            "chairperson": "Dr. Test Chair",
            "decisions_taken": [{"title": "Policy Approval", "details": "Approved the test guideline.", "decision_status": "approved"}],
        }

    client = OllamaClient(model="missing-primary:99b", fallback_model="qwen2.5:0.5b")
    with patch.object(client, "release_unused_models", new=AsyncMock(return_value=[])), \
         patch.object(client, "chat_json", side_effect=fake_chat_json):
        meetings, model_used, warning = await extract_meetings_from_text(sample_text, ollama_client=client)

    assert calls == ["missing-primary:99b", "qwen2.5:0.5b"]
    assert model_used == "qwen2.5:0.5b"
    assert warning and "fallback model 'qwen2.5:0.5b'" in warning
    assert len(meetings) == 1
    assert meetings[0].title == "Quick Test"


@pytest.mark.asyncio
async def test_background_queue_failure_isolation():
    """A failure in queued Job 1 must NOT block or corrupt queued Job 2."""
    from tests.conftest import TestingSessionLocal
    from app.models import Department, User

    db = TestingSessionLocal()
    try:
        dept = db.query(Department).first()
        faculty = db.query(User).filter(User.email == "faculty@test.edu").first()

        doc1 = MomDocument(
            department_id=dept.id,
            uploaded_by_id=faculty.id,
            original_filename="fail_doc.docx",
            stored_filename="fail_doc_test.docx",
            file_path="/tmp/fail_doc_test.docx",
            file_ext="docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            file_size_bytes=123,
            file_hash="a" * 64,
            raw_text="## Meeting 1: Fail Meeting\n- Date: 2027-01-01\n",
            extraction_status=ExtractionStatus.PROCESSING,
            job_status="queued",
        )
        doc2 = MomDocument(
            department_id=dept.id,
            uploaded_by_id=faculty.id,
            original_filename="ok_doc.docx",
            stored_filename="ok_doc_test.docx",
            file_path="/tmp/ok_doc_test.docx",
            file_ext="docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            file_size_bytes=456,
            file_hash="b" * 64,
            raw_text="## Meeting 1: Good Meeting\n- Date: 2027-01-02\n### Attendees:\n- Dr. A (Dean) — Chair\n",
            extraction_status=ExtractionStatus.PROCESSING,
            job_status="queued",
        )
        db.add_all([doc1, doc2])
        db.commit()
        id1, id2 = doc1.id, doc2.id

        async def fake_extract(raw_text, on_progress=None):
            if "Fail Meeting" in raw_text:
                raise OllamaMemoryError("Simulated OOM failure")
            return (
                [ExtractedMeeting(sequence_index=1, title="Good Meeting", meeting_date="2027-01-02", chairperson="Dr. A")],
                "qwen2.5:1.5b",
                None,
            )

        with patch.object(moms_router, "SessionLocal", TestingSessionLocal), \
             patch.object(moms_router, "extract_meetings_from_text", side_effect=fake_extract):
            await asyncio.gather(
                moms_router._background_extraction_worker(id1),
                moms_router._background_extraction_worker(id2),
            )

        db.expire_all()
        d1 = db.get(MomDocument, id1)
        d2 = db.get(MomDocument, id2)
        assert d1.job_status == "failed"
        assert d1.extraction_status == ExtractionStatus.FAILED
        assert "insufficient" in (d1.extraction_error or "").lower()
        assert d2.job_status == "review_required"
        assert d2.extraction_status == ExtractionStatus.AWAITING_VERIFICATION
        assert d2.extraction_model == "qwen2.5:1.5b"
    finally:
        db.close()


@pytest.mark.asyncio
async def test_ensure_memory_room_coexistence_and_large_model_unload():
    client = OllamaClient(model="qwen2.5:1.5b", embed_model="nomic-embed-text")
    unloaded = []

    async def fake_unload(name):
        unloaded.append(name)

    with patch.object(client, "list_loaded_models", new=AsyncMock(return_value=["qwen2.5:3b-instruct", "nomic-embed-text:latest"])), \
         patch.object(client, "unload_model", side_effect=fake_unload), \
         patch("app.services.ollama_client.get_memory_info", return_value={"measurable": True, "free_gb": 0.9}):
        await client._ensure_memory_room("qwen2.5:1.5b", min_free_gb=0.55, allow_coexist_models=["nomic-embed-text"])

    # Large 3B model must always be unloaded, while tiny nomic-embed-text stays warm
    assert unloaded == ["qwen2.5:3b-instruct"]

    unloaded.clear()
    with patch.object(client, "list_loaded_models", new=AsyncMock(return_value=["nomic-embed-text:latest"])), \
         patch.object(client, "unload_model", side_effect=fake_unload), \
         patch("app.services.ollama_client.get_memory_info", return_value={"measurable": True, "free_gb": 0.4}):
        await client._ensure_memory_room("qwen2.5:1.5b", min_free_gb=0.55, allow_coexist_models=["nomic-embed-text"])

    # When RAM is tight (<0.55 GB), even coexist model is unloaded safely
    assert unloaded == ["nomic-embed-text:latest"]

from pathlib import Path
from unittest.mock import AsyncMock, patch
import pytest

from app.services.document_parser import parse_docx
from app.services.extraction_service import extract_meetings_from_text
from app.services.meeting_segmenter import chunk_text, segment_meetings
from app.services.ollama_client import (
    OllamaClient,
    OllamaInvalidJSONError,
    OllamaUnavailableError,
    extract_json_object,
)
from tests.conftest import auth_header


MOCK_EXTRACTION_PAYLOADS = [
    {
        "title": "Curriculum Design & Outcome-Based Restructuring",
        "theme": "Curriculum Design",
        "meeting_date": "2026-09-12",
        "start_time": "10:00 AM",
        "end_time": "11:45 AM",
        "venue": "CSE Seminar Hall B-204",
        "chairperson": "Dr. Rajesh Menon, Head of Department",
        "attendees": [
            {"name": "Dr. Rajesh Menon", "role": "Head of Department (Chair)", "attendance_status": "Present"},
            {"name": "Dr. Priya Nair", "role": "Associate Professor", "attendance_status": "Present"},
        ],
        "summary": "Reviewed AI204 and CS301 hours and proposed 1-1-1 LTP pilot.",
        "issues_raised": [
            {
                "title": "Imbalance between lecture and practical hours in AI204 and CS301",
                "description": "Students reported insufficient guided tutorial time prior to labs.",
                "responsible_person": "Dr. Priya Nair",
                "priority": "high",
                "source_reference": "Issues Raised #1",
            }
        ],
        "discussion_points": ["Moving CS301 to 3-0-2 while piloting 1-1-1 LTP."],
        "concerns": ["Lab slot saturation in Block C."],
        "proposed_solutions": ["Pilot 1-1-1 LTP for two Semester V AI electives."],
        "decisions_taken": [
            {
                "title": "Pilot 1-1-1 LTP structure for two AI electives",
                "details": "Endorsed in principle pending final syllabus submission.",
                "decision_status": "approved_in_principle",
                "effective_date": None,
                "source_reference": "Proposed Solutions & Decisions",
            },
            {
                "title": "Constitute CS208/AI204 harmonization panel",
                "details": "Dr. Priya Nair and Prof. Anita Rao constituted as harmonization panel.",
                "decision_status": "approved",
                "effective_date": None,
                "source_reference": "Proposed Solutions & Decisions",
            },
            {
                "title": "Industry advisory subcommittee for CO-PO review",
                "details": "Suggested by Prof. Anita Rao; no formal vote taken.",
                "decision_status": "suggestion",
                "effective_date": None,
                "source_reference": "Discussion Points",
            },
        ],
        "action_items": [
            {
                "task_description": "Prepare detailed 1-1-1 LTP pilot syllabus draft",
                "owner_name": "Dr. Priya Nair",
                "due_date": "2026-10-05",
                "related_issue": "AI204",
                "status": "pending",
            }
        ],
        "proposals_mentioned": [{"title": "1-1-1 LTP departmental-wide proposal", "status": "proposed"}],
        "policies_mentioned": [],
    },
    {
        "title": "Faculty Course Allocation and Workload Management",
        "theme": "Faculty Course Allocation and Workload Management",
        "meeting_date": "2026-09-24",
        "start_time": "02:30 PM",
        "end_time": None,  # Intentionally missing in source document
        "venue": "Department Conference Room A-102",
        "chairperson": "Dr. Rajesh Menon, Head of Department",
        "attendees": [{"name": "Dr. Meera Deshmukh", "role": "Timetable Coordinator"}],
        "summary": "Reviewed unequal lab supervision loads.",
        "issues_raised": [
            {
                "title": "Unequal teaching load for junior faculty",
                "description": "Assigned 18-20 weekly hours vs 14-16 norm.",
                "responsible_person": "Dr. Meera Deshmukh",
                "priority": "high",
            }
        ],
        "decisions_taken": [
            {
                "title": "Four-week advance course preference deadline",
                "details": "Submit forms 4 weeks prior to semester start.",
                "decision_status": "approved",
            }
        ],
        "action_items": [
            {
                "task_description": "Rebalance contact hours using updated lab weighting formula",
                "owner_name": "Dr. Meera Deshmukh",
                "due_date": "2026-10-08",
                "status": "pending",
            }
        ],
        "policies_mentioned": [{"title": "University Faculty Workload Norm", "status": "existing"}],
    },
    {
        "title": "LMS Adoption and Digital Transformation",
        "theme": "LMS Adoption and Digital Transformation",
        "meeting_date": "2026-10-03",
        "start_time": "11:00 AM",
        "end_time": "12:30 PM",
        "venue": "Digital Learning Studio C-301",
        "chairperson": "Dr. Rajesh Menon, Head of Department",
        "attendees": [{"name": "Prof. Anita Rao", "role": "LMS Rollout Lead"}],
        "summary": "Evaluated LMS adoption rates (42% core courses) and SSO failures.",
        "issues_raised": [
            {
                "title": "Low LMS adoption for rubric-based grading",
                "description": "Only 42% of core courses publish rubrics on LMS.",
                "responsible_person": "Prof. Anita Rao",
                "priority": "high",
            }
        ],
        "decisions_taken": [
            {
                "title": "Designate Prof. Anita Rao as LMS Rollout Lead",
                "details": "Coordinates workshops and weekly tracking.",
                "decision_status": "approved",
            }
        ],
        "action_items": [
            {
                "task_description": "Resolve SSO gateway session-timeout issue",
                "owner_name": "Mr. Arvind Patel",
                "due_date": "2026-10-12",
                "status": "in_progress",
            }
        ],
    },
]


def test_sample_docx_detects_all_three_meetings(sample_mom_path: Path):
    raw_text, pages = parse_docx(sample_mom_path)
    assert pages >= 3
    assert "1-1-1 LTP" in raw_text
    assert "AI204" in raw_text
    assert "LMS Adoption" in raw_text

    segments = segment_meetings(raw_text)
    assert len(segments) == 3, f"Expected 3 meetings, got {len(segments)}: {[s[0] for s in segments]}"
    titles = " | ".join(s[0].lower() for s in segments)
    assert "curriculum design" in titles
    assert "faculty course allocation" in titles or "workload" in titles
    assert "lms adoption" in titles


def test_long_document_chunking_preserves_content():
    long_text = "\n\n".join(f"Paragraph {i}: Discussion on course CS{100+i} and LTP guidelines." for i in range(400))
    chunks = chunk_text(long_text, max_chars=2000, overlap_chars=200)
    assert len(chunks) > 3
    assert "Paragraph 0:" in chunks[0]
    assert "Paragraph 399:" in chunks[-1]


def test_extract_json_object_handles_fences_and_rejects_bad_json():
    fenced = "```json\n{\"title\": \"Meeting 1\", \"venue\": null}\n```"
    assert extract_json_object(fenced)["title"] == "Meeting 1"
    with pytest.raises(OllamaInvalidJSONError):
        extract_json_object("Sorry, I could not parse this meeting.")


@pytest.mark.asyncio
async def test_extraction_preserves_facts_and_distinguishes_statuses(sample_mom_path: Path):
    raw_text, _ = parse_docx(sample_mom_path)
    fake_client = OllamaClient(model="mock-qwen")
    fake_client.chat_json = AsyncMock(side_effect=MOCK_EXTRACTION_PAYLOADS)

    meetings, model_used, _ = await extract_meetings_from_text(raw_text, ollama_client=fake_client)
    assert model_used == "mock-qwen"
    assert len(meetings) == 3

    # Verify decision status distinctions (deterministic parser preserves exact source labels & statuses)
    m1_decs = meetings[0].decisions_taken
    assert any(d.decision_status.value == "approved_in_principle" and "1-1-1" in d.details for d in m1_decs)
    assert any(d.decision_status.value == "approved" and "CS208" in d.details and "AI204" in d.details for d in m1_decs)
    assert any(d.decision_status.value == "suggestion" and "CO-PO" in f"{d.title} {d.details}" for d in m1_decs)

    # Missing end time must NOT be fabricated
    assert meetings[1].end_time is None
    assert meetings[2].action_items[0].owner_name == "Mr. Arvind Patel"


def test_invalid_file_and_duplicate_upload_rejected(client, sample_mom_path: Path):
    hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    # 1. Invalid extension
    r_bad = client.post(
        "/api/moms/upload",
        headers=hdr,
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert r_bad.status_code == 400

    # 2. Spoofed DOCX magic bytes
    r_spoof = client.post(
        "/api/moms/upload",
        headers=hdr,
        files={"file": ("fake.docx", b"not a zip archive", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert r_spoof.status_code == 400

    # 3. Valid upload when Ollama is unavailable -> document preserved in manual_entry mode
    with patch("app.services.ollama_client.OllamaClient.chat_json", new=AsyncMock(side_effect=OllamaUnavailableError("offline"))):
        with open(sample_mom_path, "rb") as f:
            r_ok = client.post(
                "/api/moms/upload",
                headers=hdr,
                files={"file": ("Sample-MoMs.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
    assert r_ok.status_code == 201, r_ok.text
    data = r_ok.json()
    assert data["extraction_status"] == "manual_entry"
    assert data["meeting_count"] == 3  # segmented even offline!
    assert len(data["extracted_meetings"]) == 3
    assert data["extracted_meetings"][0]["chairperson"] is None  # no fabricated metadata

    # 4. Duplicate upload rejected with 409
    with open(sample_mom_path, "rb") as f:
        r_dup = client.post(
            "/api/moms/upload",
            headers=hdr,
            files={"file": ("Sample-MoMs-copy.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert r_dup.status_code == 409


def test_malformed_ai_json_preserves_document(client, sample_mom_path: Path):
    hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    with patch("app.services.ollama_client.OllamaClient.chat_json", new=AsyncMock(side_effect=OllamaInvalidJSONError("bad json"))):
        with open(sample_mom_path, "rb") as f:
            r = client.post(
                "/api/moms/upload",
                headers=hdr,
                files={"file": ("Sample-MoMs.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
    assert r.status_code == 201
    assert r.json()["extraction_status"] == "failed"
    assert "Document preserved" in (r.json()["extraction_error"] or "")
    # Download endpoint still returns original file
    dl = client.get(f"/api/moms/{r.json()['id']}/download", headers=hdr)
    assert dl.status_code == 200

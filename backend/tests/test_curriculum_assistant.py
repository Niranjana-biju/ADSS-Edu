from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

from tests.conftest import TestingSessionLocal, auth_header
from app.models import (
    ActionItem,
    ActionItemStatus,
    Decision,
    DecisionStatus,
    Department,
    ExtractionStatus,
    Issue,
    IssuePriority,
    IssueStatus,
    Meeting,
    MomDocument,
    Policy,
    Proposal,
    ProposalStatus,
    User,
)
from app.services.rag_service import (
    _analyze_intent,
    _classify_curriculum_record,
    _ensure_complete_sentence,
)


def _seed_curriculum_fixture():
    db = TestingSessionLocal()
    try:
        dept = db.query(Department).first()
        fac = db.query(User).filter(User.email == "faculty@test.edu").first()
        hod = db.query(User).filter(User.email == "hod@test.edu").first()

        doc = MomDocument(
            department_id=dept.id, uploaded_by_id=fac.id, original_filename="curr.docx",
            stored_filename="curr.docx", file_path="/tmp/curr.docx", file_ext=".docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            file_size_bytes=120, file_hash="b" * 64, extraction_status=ExtractionStatus.VERIFIED,
        )
        db.add(doc)
        db.flush()
        m1 = Meeting(
            mom_document_id=doc.id, sequence_index=1, title="Curriculum Design",
            theme="Curriculum", is_verified=True, meeting_date=date(2026, 10, 12),
        )
        db.add(m1)
        db.flush()

        iss1 = Issue(
            issue_code="ISS-201", department_id=dept.id, meeting_id=m1.id,
            title="LTP Restructuring", description="Move CSE101 from 3-0-0 to 1-1-1.",
            priority=IssuePriority.HIGH, status=IssueStatus.OPEN, created_by_id=fac.id,
        )
        iss2 = Issue(
            issue_code="ISS-202", department_id=dept.id, meeting_id=m1.id,
            title="Syllabus overlap between CS208 and AI204", description="Deduplicate probability modules.",
            priority=IssuePriority.MEDIUM, status=IssueStatus.IN_PROGRESS, created_by_id=fac.id,
        )
        iss3 = Issue(
            issue_code="ISS-203", department_id=dept.id, meeting_id=m1.id,
            title="Low LMS adoption for rubric-based grading", description="Only 42% core courses use rubrics.",
            priority=IssuePriority.HIGH, status=IssueStatus.OPEN, created_by_id=fac.id,
        )
        db.add_all([iss1, iss2, iss3])
        db.flush()

        p1 = Proposal(
            proposal_code="PROP-201", department_id=dept.id, issue_id=iss1.id, submitted_by_id=fac.id,
            supporting_meeting_id=m1.id, title="Adopt 1-1-1 LTP Pilot Structure for AI Electives",
            description="Pilot 1-1-1 LTP.", proposed_solution="Launch 2 electives.", status=ProposalStatus.APPROVED,
        )
        p2 = Proposal(
            proposal_code="PROP-202", department_id=dept.id, issue_id=iss1.id, submitted_by_id=fac.id,
            supporting_meeting_id=m1.id, title="Standardize Four-Week Advance Course Preference Submission",
            description="Workload planning.", proposed_solution="Collect forms 4 weeks early.", status=ProposalStatus.APPROVED,
        )
        p3 = Proposal(
            proposal_code="PROP-203", department_id=dept.id, issue_id=iss3.id, submitted_by_id=fac.id,
            supporting_meeting_id=m1.id, title="Mandatory LMS Rubric Publishing for Core Courses",
            description="Publish rubrics.", proposed_solution="Run workshops.", status=ProposalStatus.CHANGES_REQUESTED,
        )
        db.add_all([p1, p2, p3])
        db.flush()

        pol1 = Policy(
            policy_code="POL-201", department_id=dept.id, proposal_id=p1.id, issue_id=iss1.id,
            source_meeting_id=m1.id, approved_by_id=hod.id,
            title="Adopt 1-1-1 LTP Pilot Structure for AI Electives",
            summary="Approved pilot.", approved_solution="Launch 2 electives.",
        )
        db.add(pol1)

        ai1 = ActionItem(
            meeting_id=m1.id, task_description="Prepare detailed 1-1-1 LTP pilot syllabus draft for Semester V AI electives",
            owner_name="Dr. Priya Nair", due_date=date.today() + timedelta(days=5),
            status=ActionItemStatus.COMPLETED, created_by_id=fac.id,
        )
        ai2 = ActionItem(
            meeting_id=m1.id, task_description="Audit CS208 and AI204 overlap and submit topic deduplication sheet",
            owner_name="Prof. Anita Rao", due_date=date.today() + timedelta(days=3),
            status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id,
        )
        ai3 = ActionItem(
            meeting_id=m1.id, task_description="Assess Block C lab slot capacity for extra practical sessions",
            owner_name="Dr. Vikram Kulkarni", due_date=date.today() - timedelta(days=2),
            status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
        )
        ai4 = ActionItem(
            meeting_id=m1.id, task_description="Publish standardized LMS course shells for all core 1-1-1 and 3-0-0 computing courses",
            owner_name="Dr. Smita Kulkarni", due_date=date.today() - timedelta(days=1),
            status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
        )
        db.add_all([ai1, ai2, ai3, ai4])
        db.add(Decision(
            meeting_id=m1.id, title="Transition CSE101/CSE102 to 1-1-1 LTP",
            details="Approved in principle for AY 2027-28.", decision_status=DecisionStatus.APPROVED_IN_PRINCIPLE,
        ))
        db.commit()
    finally:
        db.close()


def test_curriculum_record_classification():
    assert _classify_curriculum_record("Prepare 1-1-1 LTP pilot syllabus draft", "") == "A_direct_curriculum"
    assert _classify_curriculum_record("Audit CS208 and AI204 overlap", "") == "A_direct_curriculum"
    assert _classify_curriculum_record("Assess Block C lab slot capacity for extra practical sessions", "") == "B_supporting_infra"
    assert _classify_curriculum_record("Rebalance contact hours using updated lab weighting formula", "") == "B_supporting_infra"
    assert _classify_curriculum_record("Publish standardized LMS course shells for core 1-1-1 courses", "") == "C_related_admin"
    assert _classify_curriculum_record("Mandatory LMS Rubric Publishing for Core Courses", "") == "C_related_admin"


def test_curriculum_classification_queries_and_no_omissions(client):
    _seed_curriculum_fixture()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    # 1. Tasks involving curriculum changes — separates A / B / C cleanly
    r1 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which tasks involve curriculum changes?"})
    assert r1.status_code == 200
    a1 = r1.json()["answer"]
    assert "**A. Direct Curriculum Changes**" in a1
    assert "**B. Supporting Initiatives**" in a1
    assert "**C. Related Administrative Initiatives**" in a1
    assert a1.index("1-1-1 LTP pilot syllabus draft") < a1.index("**B. Supporting Initiatives**")
    assert a1.index("topic deduplication sheet") < a1.index("**B. Supporting Initiatives**")
    assert a1.index("Block C lab slot capacity") > a1.index("**B. Supporting Initiatives**")
    assert a1.index("standardized LMS course shells") > a1.index("**C. Related Administrative Initiatives**")

    # 2. Existing proposals related to curriculum restructuring
    r2 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which existing proposals are related to curriculum restructuring?"})
    assert r2.status_code == 200
    a2 = r2.json()["answer"]
    assert "PROP-201" in a2 and "POL-201" in a2
    assert a2.index("PROP-201") < a2.index("**B. Supporting Initiatives**")
    assert a2.index("PROP-202") > a2.index("**B. Supporting Initiatives**")
    assert a2.index("PROP-203") > a2.index("**C. Related Administrative Initiatives**")


def test_proposal_generation_does_not_write_to_db_and_handles_truncation(client):
    _seed_curriculum_fixture()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    intent = _analyze_intent("Suggest five new curriculum improvement proposals based on our existing meeting records.")
    assert intent.wants_proposal_ideas is True
    assert intent.requested_proposal_count == 5

    fake_llm_out = (
        "**AI-Generated Proposal Ideas (Not Approved Proposals)**\n"
        "1. **Unified Probability Module Framework**\n"
        "- **Problem:** Duplicate topics between CS208 and AI204 [ISS-202].\n"
        "- **Proposed Changes:** Consolidate overlap.\n"
        "- **Implementation Steps:** Complete audit, update syllabus.\n"
        "- **Expected Outcome:** Zero redundant lectures.\n"
        "- **Relevant ADSS Records:** [ISS-202]."
    )
    with patch("app.services.ollama_client.OllamaClient.chat_text", new=AsyncMock(return_value=fake_llm_out)):
        r = client.post(
            "/api/assistant/ask",
            headers=fac_hdr,
            json={"question": "Suggest five new curriculum improvement proposals based on our existing meeting records."},
        )
    assert r.status_code == 200
    assert "AI-Generated Proposal Ideas" in r.json()["answer"]
    assert "Not Approved Proposals" in r.json()["answer"]

    # Confirm comparison query bypasses generic approved-proposal count fast-path
    cmp_intent = _analyze_intent("What are the differences between the existing approved proposals and newly suggested proposal ideas?")
    assert cmp_intent.wants_compare_approved_vs_new is True
    with patch("app.services.ollama_client.OllamaClient.chat_text", new=AsyncMock(return_value="**Key Differences**\nApproved proposals are stored in PostgreSQL.\n**AI-Generated Proposal Ideas (Not Approved Proposals)**\n1. Idea.")):
        rc = client.post(
            "/api/assistant/ask",
            headers=fac_hdr,
            json={"question": "What are the differences between the existing approved proposals and newly suggested proposal ideas?"},
        )
    assert rc.status_code == 200
    assert "Key Differences" in rc.json()["answer"]
    assert "PROP-201" in rc.json()["answer"]
    assert "PROP-202" in rc.json()["answer"]

    # Confirm ZERO new proposals were inserted into PostgreSQL/SQLite
    props = client.get("/api/proposals?limit=50", headers=fac_hdr).json()
    assert len(props) == 3

    # Truncation guard trims cleanly to last full sentence when tail is cut off
    sample = "First complete sentence about curriculum design. Second complete sentence about LTP labs. Tail cut off mid"
    cut = _ensure_complete_sentence(sample)
    assert cut.startswith("First complete sentence about curriculum design. Second complete sentence about LTP labs.")
    assert "Tail cut off" not in cut
    assert "concluded cleanly" in cut

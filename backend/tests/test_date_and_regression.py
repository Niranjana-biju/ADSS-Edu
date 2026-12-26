from datetime import date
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
    User,
)
from app.services.rag_service import (
    _parse_date_range,
    _strip_false_negatives,
)


def _seed_dec_2026_fixture():
    db = TestingSessionLocal()
    try:
        dept = db.query(Department).first()
        fac = db.query(User).filter(User.email == "faculty@test.edu").first()

        doc = MomDocument(
            department_id=dept.id, uploaded_by_id=fac.id, original_filename="reg.docx",
            stored_filename="reg.docx", file_path="/tmp/reg.docx", file_ext=".docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            file_size_bytes=80, file_hash="d" * 64, extraction_status=ExtractionStatus.VERIFIED,
        )
        db.add(doc)
        db.flush()

        m_curr = Meeting(
            mom_document_id=doc.id, sequence_index=1,
            title="Curriculum Design & LTP Restructuring",
            theme="Curriculum Design", is_verified=True, meeting_date=date(2026, 10, 12),
        )
        m_lms = Meeting(
            mom_document_id=doc.id, sequence_index=2,
            title="LMS Adoption and Digital Transformation",
            theme="LMS Adoption", is_verified=True, meeting_date=date(2026, 10, 3),
        )
        db.add_all([m_curr, m_lms])
        db.flush()

        db.add_all([
            Issue(
                issue_code="ISS-401", department_id=dept.id, meeting_id=m_curr.id,
                title="Lecture vs. practical hour imbalance", description="Need 1-1-1 LTP practical hours.",
                priority=IssuePriority.HIGH, status=IssueStatus.OPEN, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_curr.id, task_description="Overdue labs 3, 4, and 5 capacity utilization report",
                owner_name="Dr. Meenakshi Sundaram", due_date=date(2026, 10, 25),
                status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_curr.id, task_description="Overdue Block C lab slot assessment",
                owner_name="Dr. Vikram Kulkarni", due_date=date(2026, 12, 20),
                status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_curr.id, task_description="Audit CS208 and AI204 overlap and submit topic deduplication sheet",
                owner_name="Prof. Anita Rao", due_date=date(2026, 12, 27),
                status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_curr.id, task_description="Completed year-end syllabus check",
                owner_name="Dr. Priya Nair", due_date=date(2026, 12, 29),
                status=ActionItemStatus.COMPLETED, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_curr.id, task_description="Prepare detailed 1-1-1 LTP pilot syllabus draft",
                owner_name="Dr. Priya Nair", due_date=date(2027, 1, 1),
                status=ActionItemStatus.COMPLETED, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_lms.id, task_description="Conduct two 60-minute faculty LMS rubric grading workshops",
                owner_name="Prof. Anita Rao", due_date=date(2027, 1, 4),
                status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_curr.id, task_description="Rebalance contact hours using updated lab weighting formula",
                owner_name="Dr. Meera Deshmukh", due_date=date(2027, 1, 6),
                status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
            ),
            ActionItem(
                meeting_id=m_lms.id, task_description="Resolve SSO gateway session-timeout issue",
                owner_name="Mr. Arvind Patel", due_date=date(2026, 12, 18),
                status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id,
            ),
            Decision(
                meeting_id=m_lms.id, title="Designate Prof. Anita Rao as LMS Rollout Lead",
                details="Coordinates faculty onboarding clinics.", decision_status=DecisionStatus.APPROVED,
            ),
            Decision(
                meeting_id=m_lms.id, title="Consider optional peer mentoring for LMS quizzes",
                details="Informal suggestion only.", decision_status=DecisionStatus.SUGGESTION,
            ),
        ])
        db.commit()
    finally:
        db.close()


def test_parse_date_range_handles_month_and_year_transitions():
    dec24 = date(2026, 12, 24)
    s, e, lbl = _parse_date_range("which tasks are due in the next seven days?", dec24)
    assert (s, e) == (date(2026, 12, 25), date(2026, 12, 31))
    assert "2026-12-25" in lbl and "2026-12-31" in lbl

    # Year boundary: Dec 28 + 7 days -> Jan 4, 2027
    s2, e2, _ = _parse_date_range("due in the next 7 days", date(2026, 12, 28))
    assert (s2, e2) == (date(2026, 12, 29), date(2027, 1, 4))

    # Specific month & year
    s3, e3, _ = _parse_date_range("which tasks are due in january 2027?", dec24)
    assert (s3, e3) == (date(2027, 1, 1), date(2027, 1, 31))

    # Next month across year boundary
    s4, e4, _ = _parse_date_range("tasks due next month", dec24)
    assert (s4, e4) == (date(2027, 1, 1), date(2027, 1, 31))


def test_date_filtering_and_meeting_contradiction_fix_on_dec_24_2026(client):
    _seed_dec_2026_fixture()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    with patch("app.services.rag_service._app_today", return_value=date(2026, 12, 24)):
        # 1. Next 7 days: ONLY 2026-12-27 (excludes Oct/Dec 18/Dec 20 overdue, Completed 12-29, and Jan 2027!)
        r1 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which tasks are due in the next seven days?"})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["retrieval_mode"] == "direct_db"
        assert "2026-12-25 to 2026-12-31" in d1["answer"]
        assert "Asia/Kolkata" in d1["answer"]
        assert "CS208 and AI204" in d1["answer"]
        assert "2026-10-25" not in d1["answer"]
        assert "2026-12-18" not in d1["answer"]
        assert "2026-12-20" not in d1["answer"]
        assert "2026-12-29" not in d1["answer"]  # Completed excluded!
        assert "2027-01" not in d1["answer"]
        assert len(d1["sources"]) == 1

        # 2. Overdue as of Dec 24, 2026: exactly 3 overdue items (Oct 25, Dec 18, Dec 20)
        r2 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which tasks are overdue as of today?"})
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["retrieval_mode"] == "direct_db"
        assert "**3** overdue action item(s)" in d2["answer"]
        assert "2026-12-24" in d2["answer"]
        assert "Asia/Kolkata" in d2["answer"]
        assert len(d2["sources"]) == 3

        # 3. Due in January 2027 (excludes completed 2027-01-01!)
        r3 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which tasks are due in January 2027?"})
        assert r3.status_code == 200
        d3 = r3.json()
        assert d3["retrieval_mode"] == "direct_db"
        assert "2027-01-01 to 2027-01-31" in d3["answer"]
        assert "2027-01-04" in d3["answer"]
        assert "2027-01-06" in d3["answer"]
        assert "1-1-1 LTP pilot syllabus draft" not in d3["answer"]  # Completed excluded!
        assert len(d3["sources"]) == 2

        # 4. LMS Adoption meeting: zero contradiction, separates Decisions / Action Items / Suggestions
        r4 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "What actions were decided during the LMS Adoption meeting?"})
        assert r4.status_code == 200
        d4 = r4.json()
        assert d4["retrieval_mode"] == "direct_db"
        assert "Decisions:" in d4["answer"]
        assert "Action Items:" in d4["answer"]
        assert "Suggestions (not formally approved):" in d4["answer"]
        assert "no specific actions" not in d4["answer"].lower()
        assert "LMS Rollout Lead" in d4["answer"]
        assert "SSO gateway" in d4["answer"]

        # 5. Incomplete curriculum tasks: excludes completed 1-1-1 draft!
        r5 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which curriculum tasks are still incomplete?"})
        assert r5.status_code == 200
        d5 = r5.json()
        assert d5["retrieval_mode"] == "direct_db"
        assert "CS208 and AI204" in d5["answer"]
        assert "Block C lab slot" in d5["answer"]
        assert "labs 3, 4, and 5" in d5["answer"]
        assert "contact hours" in d5["answer"]
        assert "1-1-1 LTP pilot syllabus draft" not in d5["answer"]  # Completed excluded!

    # Empty-state check when zero tasks fall in next 7 days
    with patch("app.services.rag_service._app_today", return_value=date(2026, 11, 10)):
        r_empty = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which tasks are due in the next seven days?"})
        assert r_empty.status_code == 200
        assert "No incomplete action items are due" in r_empty.json()["answer"]
        assert r_empty.json()["sources"] == []

    # Strip false-negative boilerplate check
    cleaned = _strip_false_negatives(
        "Decisions were made to designate Prof. Anita Rao as lead.\nNo specific actions were decided.",
        has_sources=True,
    )
    assert "Prof. Anita Rao" in cleaned
    assert "no specific actions" not in cleaned.lower()


def test_practical_learning_three_proposals_focused_and_no_db_write(client):
    _seed_dec_2026_fixture()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    fake_three = (
        "**AI-Generated Proposal Ideas (Not Approved Proposals)**\n*(AI-generated — not yet approved)*\n"
        "1. - **Title:** Practical Lab Expansion\n   - **Problem:** Imbalance [ISS-401].\n   - **Proposed Change:** Add slots.\n   - **Implementation Idea:** Reallocate Block C.\n"
        "2. - **Title:** Unified Lab Rubrics\n   - **Problem:** Missing standard checks.\n   - **Proposed Change:** Standard rubrics.\n   - **Implementation Idea:** Pilot in one semester.\n"
        "3. - **Title:** Pre-Semester Lab Readiness Audit\n   - **Problem:** Late capacity checks.\n   - **Proposed Change:** T-30 day audit.\n   - **Implementation Idea:** Assign lab coordinator."
    )
    with patch("app.services.ollama_client.OllamaClient.chat_text", new=AsyncMock(return_value=fake_three)) as mocked:
        r = client.post(
            "/api/assistant/ask",
            headers=fac_hdr,
            json={"question": "Suggest three proposals to improve practical learning in the CSE curriculum."},
        )
    assert r.status_code == 200
    assert mocked.call_args.kwargs.get("num_predict", 0) >= 1100
    assert len(r.json()["sources"]) <= 8
    assert "AI-generated" in r.json()["answer"]
    assert client.get("/api/proposals?limit=50", headers=fac_hdr).json() == []


def test_meeting_specific_filtering_excludes_theme_only_matches_and_asks_on_ambiguity(client):
    db = TestingSessionLocal()
    try:
        dept = db.query(Department).first()
        fac = db.query(User).filter(User.email == "faculty@test.edu").first()
        doc = MomDocument(
            department_id=dept.id, uploaded_by_id=fac.id, original_filename="mtg_filter.docx",
            stored_filename="mtg_filter.docx", file_path="/tmp/mtg_filter.docx", file_ext=".docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            file_size_bytes=90, file_hash="e" * 64, extraction_status=ExtractionStatus.VERIFIED,
        )
        db.add(doc)
        db.flush()

        m1 = Meeting(
            mom_document_id=doc.id, sequence_index=1,
            title="Curriculum Design & Outcome-Based Restructuring",
            theme="Curriculum Design", is_verified=True, meeting_date=date(2026, 9, 12),
        )
        # Same theme="Curriculum Design" but DIFFERENT title!
        m2 = Meeting(
            mom_document_id=doc.id, sequence_index=2,
            title="B.Tech CSE Curriculum Revamp & LTP Restructuring",
            theme="Curriculum Design", is_verified=True, meeting_date=date(2026, 10, 12),
        )
        m3 = Meeting(
            mom_document_id=doc.id, sequence_index=3,
            title="LMS Adoption and Digital Transformation",
            theme="LMS", is_verified=True, meeting_date=date(2026, 10, 3),
        )
        m4 = Meeting(
            mom_document_id=doc.id, sequence_index=4,
            title="Enterprise LMS Adoption & Mandatory Course Shells",
            theme="LMS", is_verified=True, meeting_date=date(2026, 12, 2),
        )
        db.add_all([m1, m2, m3, m4])
        db.flush()

        d1 = Decision(meeting_id=m1.id, title="Pilot 1-1-1 LTP", details="Sem V AI electives.", decision_status=DecisionStatus.APPROVED_IN_PRINCIPLE)
        d2 = Decision(meeting_id=m1.id, title="Harmonization Panel", details="CS208/AI204 panel.", decision_status=DecisionStatus.APPROVED)
        d3 = Decision(meeting_id=m1.id, title="Industry Advisory", details="CO-PO suggestion.", decision_status=DecisionStatus.SUGGESTION)
        d7 = Decision(meeting_id=m2.id, title="Core Revamp Policy", details="CSE101/CSE102 3-0-0 to 1-1-1.", decision_status=DecisionStatus.APPROVED_IN_PRINCIPLE)
        db.add_all([d1, d2, d3, d7])
        a1 = ActionItem(meeting_id=m1.id, task_description="Prepare 1-1-1 draft", owner_name="Dr. Priya Nair", status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id)
        a2 = ActionItem(meeting_id=m1.id, task_description="Audit CS208 overlap", owner_name="Prof. Anita Rao", status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id)
        a3 = ActionItem(meeting_id=m1.id, task_description="Assess Block C labs", owner_name="Dr. Vikram Kulkarni", status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id)
        a8 = ActionItem(meeting_id=m2.id, task_description="Labs 3, 4, and 5 report", owner_name="Dr. Meenakshi", status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id)
        db.add_all([a1, a2, a3, a8])
        db.commit()
        ids = (d1.id, d2.id, d3.id, d7.id, a1.id, a2.id, a3.id, a8.id)
    finally:
        db.close()

    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    r = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "What decisions were taken during the Curriculum Design meeting?"})
    assert r.status_code == 200
    ans = r.json()["answer"]
    assert "Curriculum Design & Outcome-Based Restructuring" in ans
    assert "2026-09-12" in ans
    assert f"DEC-{ids[0]}" in ans and f"DEC-{ids[1]}" in ans
    assert f"DEC-{ids[2]}" in ans
    assert f"AI-{ids[4]}" in ans and f"AI-{ids[5]}" in ans and f"AI-{ids[6]}" in ans
    assert f"DEC-{ids[3]}" not in ans
    assert f"AI-{ids[7]}" not in ans
    assert "B.Tech CSE Curriculum Revamp" not in ans
    assert ans.index("Decisions:") < ans.index("Suggestions") < ans.index("Action Items:")

    # Ambiguous meeting title asks user which meeting they mean
    r_amb = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "What decisions were taken during the LMS Adoption meeting?"})
    assert r_amb.status_code == 200
    assert "Which meeting do you mean?" in r_amb.json()["answer"]
    assert "LMS Adoption and Digital Transformation" in r_amb.json()["answer"]
    assert "Enterprise LMS Adoption & Mandatory Course Shells" in r_amb.json()["answer"]


from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

from tests.conftest import TestingSessionLocal, auth_header
from app.models import (
    ActionItem,
    ActionItemStatus,
    Decision,
    DecisionStatus,
    Department,
    DocumentEmbedding,
    Issue,
    IssuePriority,
    IssueStatus,
    Meeting,
    MomDocument,
    ExtractionStatus,
    Proposal,
    ProposalStatus,
    User,
)
from app.services.rag_service import (
    _analyze_intent,
    _retrieve_relevant_chunks,
    _try_direct_db_answer,
)


def _seed_rich_records():
    db = TestingSessionLocal()
    try:
        return _seed_rich_records_inner(db)
    finally:
        db.close()


def _seed_rich_records_inner(db):
    dept = db.query(Department).first()
    fac = db.query(User).filter(User.email == "faculty@test.edu").first()

    # Issues across all statuses
    iss_open = Issue(
        issue_code="ISS-101", department_id=dept.id, title="Intermittent SSO login failures during morning LMS quizzes",
        description="Students dropped during LMS quiz logins.", responsible_person="Mr. Arvind Patel",
        priority=IssuePriority.CRITICAL, status=IssueStatus.OPEN, created_by_id=fac.id,
    )
    iss_rev = Issue(
        issue_code="ISS-102", department_id=dept.id, title="Unequal teaching load for junior faculty",
        description="Workload exceeds 14-16 hours.", responsible_person="Dr. Meera Deshmukh",
        priority=IssuePriority.HIGH, status=IssueStatus.IN_REVIEW, created_by_id=fac.id,
    )
    iss_prog1 = Issue(
        issue_code="ISS-103", department_id=dept.id, title="Syllabus overlap between CS208 and AI204",
        description="Duplicate probability modules.", responsible_person="Prof. Anita Rao",
        priority=IssuePriority.MEDIUM, status=IssueStatus.IN_PROGRESS, created_by_id=fac.id,
    )
    iss_prog2 = Issue(
        issue_code="ISS-104", department_id=dept.id, title="Low LMS adoption for rubric-based grading",
        description="Only 42% core courses use LMS rubrics.", responsible_person="Prof. Anita Rao",
        priority=IssuePriority.HIGH, status=IssueStatus.IN_PROGRESS, created_by_id=fac.id,
    )
    iss_res = Issue(
        issue_code="ISS-105", department_id=dept.id, title="Late course preference submission",
        description="Forms arrived late.", responsible_person="Dr. Meera Deshmukh",
        priority=IssuePriority.MEDIUM, status=IssueStatus.RESOLVED, created_by_id=fac.id,
    )
    db.add_all([iss_open, iss_rev, iss_prog1, iss_prog2, iss_res])
    db.flush()

    # Proposals: 0 submitted, 1 changes_requested
    prop = Proposal(
        proposal_code="PROP-101", department_id=dept.id, issue_id=iss_prog2.id, submitted_by_id=fac.id,
        title="Mandatory LMS Rubric Publishing", description="Publish rubrics on LMS.",
        proposed_solution="Run two workshops.", status=ProposalStatus.CHANGES_REQUESTED,
    )
    db.add(prop)

    # MOM + Meetings
    doc = MomDocument(
        department_id=dept.id, uploaded_by_id=fac.id, original_filename="test.docx",
        stored_filename="test.docx", file_path="/tmp/test.docx", file_ext=".docx",
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        file_size_bytes=100, file_hash="a" * 64, extraction_status=ExtractionStatus.VERIFIED,
    )
    db.add(doc)
    db.flush()
    m_lms = Meeting(
        mom_document_id=doc.id, sequence_index=1, title="LMS Adoption and Digital Transformation",
        theme="LMS Adoption", is_verified=True, meeting_date=date(2026, 10, 3),
    )
    db.add(m_lms)
    db.flush()

    # Action items: 2 overdue across 2 owners + curriculum + workload + workshop (NO attendance monitoring task!)
    ai_ov1 = ActionItem(
        meeting_id=m_lms.id, task_description="Resolve SSO timeout issue", owner_name="Mr. Arvind Patel",
        due_date=date.today() - timedelta(days=5), status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id,
    )
    ai_ov2 = ActionItem(
        meeting_id=m_lms.id, task_description="Integrate FCAP rules into administrative dashboard",
        owner_name="Mr. Raghavendra Rao", due_date=date.today() - timedelta(days=10),
        status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
    )
    ai_curr = ActionItem(
        meeting_id=m_lms.id, task_description="Prepare detailed 1-1-1 LTP pilot syllabus draft",
        owner_name="Dr. Priya Nair", due_date=date.today() + timedelta(days=5),
        status=ActionItemStatus.COMPLETED, created_by_id=fac.id,
    )
    ai_work = ActionItem(
        meeting_id=m_lms.id, task_description="Rebalance contact hours using updated lab weighting formula",
        owner_name="Dr. Meera Deshmukh", due_date=date.today() + timedelta(days=10),
        status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
    )
    ai_boot = ActionItem(
        meeting_id=m_lms.id, task_description="Organize mandatory hands-on LMS Power-User Bootcamps",
        owner_name="Mr. Alok Verma", status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
    )
    db.add_all([ai_ov1, ai_ov2, ai_curr, ai_work, ai_boot])
    db.flush()

    dec_att = Decision(
        meeting_id=m_lms.id, title="Phased migration of syllabi and rubrics to LMS",
        details="Approved in principle to migrate syllabi, attendance summaries, and rubrics to the LMS.",
        decision_status=DecisionStatus.APPROVED_IN_PRINCIPLE,
    )
    dec_tpl = Decision(
        meeting_id=m_lms.id, title="Master Templates Rollout",
        details="Publish standardized LMS course shells.", decision_status=DecisionStatus.APPROVED,
    )
    db.add_all([dec_att, dec_tpl])
    db.flush()

    # Lexical-mode embeddings (embedding_json=None)
    embs = [
        DocumentEmbedding(
            department_id=dept.id, source_type="action_item", source_id=ai_curr.id, meeting_id=m_lms.id,
            source_title="Action: Prepare detailed 1-1-1 LTP pilot syllabus draft",
            content="Action Item (completed): Prepare detailed 1-1-1 LTP pilot syllabus draft for Semester V AI electives",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="action_item", source_id=ai_work.id, meeting_id=m_lms.id,
            source_title="Action: Rebalance contact hours using updated lab weighting formula",
            content="Action Item (not_started): Rebalance contact hours using updated lab weighting formula",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="action_item", source_id=ai_ov2.id, meeting_id=m_lms.id,
            source_title="Action: Integrate FCAP rules into administrative dashboard",
            content="Action Item (not_started): Integrate the new FCAP rules into the administrative decision dashboard",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="action_item", source_id=ai_boot.id, meeting_id=m_lms.id,
            source_title="Action: Organize mandatory hands-on LMS Power-User Bootcamps",
            content="Action Item (not_started): Organize mandatory hands-on LMS Power-User Bootcamps for newly joined faculty",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="decision", source_id=dec_att.id, meeting_id=m_lms.id,
            source_title="Phased migration of syllabi and rubrics to LMS",
            content="Meeting Decision (approved in principle): Migrate Semester III-VII syllabi, attendance summaries, and assignment rubrics to the LMS.",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="decision", source_id=dec_tpl.id, meeting_id=m_lms.id,
            source_title="Master Templates Rollout",
            content="Meeting Decision (approved): Publish standardized LMS course shells.",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="issue", source_id=iss_open.id, meeting_id=m_lms.id,
            source_title="[ISS-101] Intermittent SSO login failures during morning LMS quizzes",
            content="Issue [ISS-101] (open, critical): Students dropped during LMS quiz logins.",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="issue", source_id=iss_prog2.id, meeting_id=m_lms.id,
            source_title="[ISS-104] Low LMS adoption for rubric-based grading",
            content="Issue [ISS-104] (in_progress, high): Only 42% core courses use LMS rubrics.",
        ),
        DocumentEmbedding(
            department_id=dept.id, source_type="proposal", source_id=prop.id, meeting_id=m_lms.id,
            source_title="[PROP-101] Mandatory LMS Rubric Publishing",
            content="Proposal [PROP-101] (changes_requested): Require LMS rubric publishing for core courses.",
        ),
        # Duplicate chunk to verify deduplication
        DocumentEmbedding(
            department_id=dept.id, source_type="issue", source_id=iss_prog2.id, meeting_id=m_lms.id,
            source_title="[ISS-104] Low LMS adoption for rubric-based grading",
            content="Issue [ISS-104] (in_progress, high): Only 42% core courses use LMS rubrics.",
        ),
    ]
    db.add_all(embs)
    db.commit()
    return dept.id


def test_exact_issue_status_counts_never_conflated(client):
    _seed_rich_records()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    # Open MUST be strictly 1 (ISS-101), NOT 4 (active)
    r_open = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "How many open issues are there?"})
    assert r_open.status_code == 200
    d_open = r_open.json()
    assert d_open["retrieval_mode"] == "direct_db"
    assert "**1** **Open** issue(s)" in d_open["answer"]
    assert "ISS-101" in d_open["answer"]
    assert "not counted as Open" in d_open["answer"]
    assert [s["source_title"] for s in d_open["sources"]] == ["[ISS-101] Intermittent SSO login failures during morning LMS quizzes"]

    # In Progress MUST be strictly 2 (ISS-103, ISS-104)
    r_prog = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "How many issues are in progress?"})
    assert r_prog.status_code == 200
    d_prog = r_prog.json()
    assert d_prog["retrieval_mode"] == "direct_db"
    assert "**2** **In Progress** issue(s)" in d_prog["answer"]
    assert "ISS-103" in d_prog["answer"]
    assert "ISS-104" in d_prog["answer"]
    assert "ISS-101" not in " ".join(s["source_title"] for s in d_prog["sources"])


def test_proposals_awaiting_and_overdue_grouped_by_owner(client):
    _seed_rich_records()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    r_prop = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which proposals are awaiting HOD approval?"})
    assert r_prop.status_code == 200
    d_prop = r_prop.json()
    assert d_prop["retrieval_mode"] == "direct_db"
    assert "**0** proposal(s) awaiting HOD approval" in d_prop["answer"]
    assert "PROP-101" in d_prop["answer"]
    assert "Changes Requested" in d_prop["answer"]
    assert d_prop["sources"] == []

    r_ov = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which faculty members have overdue action items?"})
    assert r_ov.status_code == 200
    d_ov = r_ov.json()
    assert d_ov["retrieval_mode"] == "direct_db"
    assert "**2** overdue action item(s) across **2** assigned owner(s)" in d_ov["answer"]
    assert "Mr. Arvind Patel" in d_ov["answer"]
    assert "Mr. Raghavendra Rao" in d_ov["answer"]


def test_topic_task_queries_bypass_generic_dump_and_retrieve_accurately(client):
    dept_id = _seed_rich_records()
    db = TestingSessionLocal()
    try:
        # Topic-qualified task queries MUST NOT fall into the generic all-tasks direct_db dump
        assert _try_direct_db_answer(db, dept_id, "Which tasks require attendance monitoring?") is None
        assert _try_direct_db_answer(db, dept_id, "Which tasks require curriculum changes?") is None
        assert _try_direct_db_answer(db, dept_id, "What are the tasks related to faculty workload?") is None
        assert _try_direct_db_answer(db, dept_id, "How can we implement the curriculum changes?") is None

        # Attendance strictness: decision with "attendance summaries" is direct, bootcamp is supporting, irrelevant items excluded
        att_hits, _ = _retrieve_relevant_chunks(db, dept_id, "Which tasks require attendance monitoring?", None, 8)
        att_types = {(r.source_type, tier) for r, _, tier in att_hits}
        assert ("decision", "direct") in att_types
        assert ("action_item", "supporting") in att_types
        assert all(r.source_type != "issue" for r, _, _ in att_hits)

        # Curriculum query must exclude unrelated LMS rubric proposal
        cur_hits, _ = _retrieve_relevant_chunks(db, dept_id, "How can we implement the curriculum changes?", None, 8)
        assert any(r.source_type == "action_item" and "1-1-1" in r.source_title for r, _, _ in cur_hits)
        assert not any("Mandatory LMS Rubric Publishing" in r.source_title for r, _, _ in cur_hits)

        # Workload tasks query must retrieve FCAP + contact hours action items
        wl_hits, _ = _retrieve_relevant_chunks(db, dept_id, "What are the tasks related to faculty workload?", None, 8)
        wl_titles = " ".join(r.source_title for r, _, _ in wl_hits)
        assert "contact hours" in wl_titles.lower()
        assert "fcap" in wl_titles.lower()

        # LMS issues query must deduplicate ISS-104 and include both ISS-101 and ISS-104
        lms_hits, _ = _retrieve_relevant_chunks(db, dept_id, "Which issues are related to LMS adoption?", None, 8)
        lms_issue_ids = [r.source_id for r, _, _ in lms_hits if r.source_type == "issue"]
        assert len(lms_issue_ids) == 2
        assert len(set(lms_issue_ids)) == 2

        # Intent check for multi-part implementation query
        intent = _analyze_intent("Which tasks need curriculum changes and how can I implement them?")
        assert intent.wants_advice is True
        assert "curriculum" in intent.domains
        assert "action_item" in intent.target_types
    finally:
        db.close()

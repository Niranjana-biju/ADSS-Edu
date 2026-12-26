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
    Proposal,
    ProposalStatus,
    User,
    UserRole,
)
from app.security import hash_password


def _add_peer_faculty():
    db = TestingSessionLocal()
    try:
        dept = db.query(Department).first()
        u = User(
            department_id=dept.id,
            full_name="Prof. Peer Faculty",
            email="peer_chat@test.edu",
            password_hash=hash_password("Faculty@123"),
            role=UserRole.FACULTY,
        )
        db.add(u)
        db.commit()
    finally:
        db.close()


def _seed_sample_data():
    db = TestingSessionLocal()
    try:
        dept = db.query(Department).first()
        fac = db.query(User).filter(User.email == "faculty@test.edu").first()
        doc = MomDocument(
            department_id=dept.id, uploaded_by_id=fac.id, original_filename="m.docx",
            stored_filename="m.docx", file_path="/tmp/m.docx", file_ext=".docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            file_size_bytes=50, file_hash="c" * 64, extraction_status=ExtractionStatus.VERIFIED,
        )
        db.add(doc)
        db.flush()
        mtg = Meeting(
            mom_document_id=doc.id, sequence_index=1, title="Curriculum Design Meeting",
            theme="Curriculum", is_verified=True,
        )
        db.add(mtg)
        db.flush()
        iss = Issue(
            issue_code="ISS-301", department_id=dept.id, meeting_id=mtg.id,
            title="LTP Restructuring", description="Move CSE101 to 1-1-1 LTP.",
            priority=IssuePriority.HIGH, status=IssueStatus.OPEN, created_by_id=fac.id,
        )
        db.add(iss)
        db.flush()
        prop = Proposal(
            proposal_code="PROP-301", department_id=dept.id, issue_id=iss.id, submitted_by_id=fac.id,
            supporting_meeting_id=mtg.id, title="Adopt 1-1-1 LTP Pilot Structure",
            description="Pilot.", proposed_solution="Two electives.", status=ProposalStatus.APPROVED,
        )
        db.add(prop)
        db.add(ActionItem(
            meeting_id=mtg.id, task_description="Audit CS208 and AI204 overlap and submit topic deduplication sheet",
            owner_name="Prof. Anita Rao", status=ActionItemStatus.IN_PROGRESS, created_by_id=fac.id,
        ))
        db.add(ActionItem(
            meeting_id=mtg.id, task_description="Assess Block C lab slot capacity for extra practical sessions",
            owner_name="Dr. Vikram Kulkarni", status=ActionItemStatus.NOT_STARTED, created_by_id=fac.id,
        ))
        db.add(Decision(
            meeting_id=mtg.id, title="Syllabus harmonization panel",
            details="Approved panel.", decision_status=DecisionStatus.APPROVED,
        ))
        db.commit()
    finally:
        db.close()


def test_chat_history_persistence_search_rename_delete_and_streaming(client):
    _seed_sample_data()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    # 1. Start a new chat via /ask (auto-creates conversation & title)
    r1 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "How many open issues are there?"})
    assert r1.status_code == 200
    d1 = r1.json()
    conv_id = d1["conversation_id"]
    assert conv_id is not None
    assert d1["conversation_title"] == "How many open issues are there?"
    assert d1["retrieval_mode"] == "direct_db"
    assert len(d1["sources"]) == 1

    # 2. Continue same conversation with streaming endpoint
    r2 = client.post(
        "/api/assistant/ask/stream",
        headers=fac_hdr,
        json={"question": "Which tasks involve curriculum changes?", "conversation_id": conv_id},
    )
    assert r2.status_code == 200
    assert "event: meta" in r2.text
    assert "event: token" in r2.text
    assert "event: done" in r2.text

    # 3. Reload conversation and verify all 4 messages + exact historical source references persisted
    detail = client.get(f"/api/assistant/conversations/{conv_id}", headers=fac_hdr)
    assert detail.status_code == 200
    dd = detail.json()
    assert dd["message_count"] == 4
    roles = [m["role"] for m in dd["messages"]]
    assert roles == ["user", "assistant", "user", "assistant"]
    assert dd["messages"][1]["retrieval_mode"] == "direct_db"
    assert dd["messages"][1]["source_references"][0]["source_title"] == "[ISS-301] LTP Restructuring"
    assert "A. Direct Curriculum Changes" in dd["messages"][3]["content"]

    # 4. Search by message content
    hits = client.get("/api/assistant/conversations?search=curriculum", headers=fac_hdr).json()
    assert len(hits) == 1 and hits[0]["id"] == conv_id
    assert client.get("/api/assistant/conversations?search=nonexistentxyz", headers=fac_hdr).json() == []

    # 5. Rename conversation
    ren = client.patch(f"/api/assistant/conversations/{conv_id}", headers=fac_hdr, json={"title": "Sprint Review Chat"})
    assert ren.status_code == 200
    assert ren.json()["title"] == "Sprint Review Chat"

    # 6. Delete conversation
    assert client.delete(f"/api/assistant/conversations/{conv_id}", headers=fac_hdr).status_code == 204
    assert client.get(f"/api/assistant/conversations/{conv_id}", headers=fac_hdr).status_code == 404


def test_chat_history_strict_privacy_between_faculty_and_hod(client):
    _add_peer_faculty()
    _seed_sample_data()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    peer_hdr = auth_header(client, "peer_chat@test.edu", "Faculty@123")
    hod_hdr = auth_header(client, "hod@test.edu", "Hod@12345")

    fac_conv = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "How many open issues are there?"}).json()
    cid = fac_conv["conversation_id"]

    # Peer faculty CANNOT list, read, rename, delete, ask, or stream into faculty's chat
    assert client.get("/api/assistant/conversations", headers=peer_hdr).json() == []
    assert client.get(f"/api/assistant/conversations/{cid}", headers=peer_hdr).status_code == 403
    assert client.patch(f"/api/assistant/conversations/{cid}", headers=peer_hdr, json={"title": "hijack"}).status_code == 403
    assert client.delete(f"/api/assistant/conversations/{cid}", headers=peer_hdr).status_code == 403
    assert client.post("/api/assistant/ask", headers=peer_hdr, json={"question": "Hello", "conversation_id": cid}).status_code == 403
    assert client.post("/api/assistant/ask/stream", headers=peer_hdr, json={"question": "Hello", "conversation_id": cid}).status_code == 403

    # HOD CANNOT list, read, rename, delete, ask, or stream into faculty's chat
    assert client.get("/api/assistant/conversations", headers=hod_hdr).json() == []
    assert client.get(f"/api/assistant/conversations/{cid}", headers=hod_hdr).status_code == 403
    assert client.patch(f"/api/assistant/conversations/{cid}", headers=hod_hdr, json={"title": "hijack"}).status_code == 403
    assert client.delete(f"/api/assistant/conversations/{cid}", headers=hod_hdr).status_code == 403
    assert client.post("/api/assistant/ask", headers=hod_hdr, json={"question": "Hello", "conversation_id": cid}).status_code == 403
    assert client.post("/api/assistant/ask/stream", headers=hod_hdr, json={"question": "Hello", "conversation_id": cid}).status_code == 403

    # HOD CAN maintain their own private chat history (invisible to faculty)
    hod_conv = client.post("/api/assistant/ask", headers=hod_hdr, json={"question": "Which proposals are awaiting HOD approval?"}).json()
    hid = hod_conv["conversation_id"]
    assert hid != cid
    assert [c["id"] for c in client.get("/api/assistant/conversations", headers=hod_hdr).json()] == [hid]
    assert [c["id"] for c in client.get("/api/assistant/conversations", headers=fac_hdr).json()] == [cid]
    assert client.get(f"/api/assistant/conversations/{hid}", headers=fac_hdr).status_code == 403


def test_combined_five_part_curriculum_and_proposals_query(client):
    _seed_sample_data()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    fake_gen = (
        "**4. New Suggested Proposal Ideas**\n"
        "- **Deduplicate CS208/AI204 Probability Module**\n"
        "- **Problem Statement:** Redundant probability coverage.\n"
        "- **Proposed Changes:** Consolidate into one shared unit.\n"
        "- **Implementation Steps:** Complete audit and update syllabus.\n"
        "- **Expected Outcome:** Freed lecture hours.\n"
        "- **Relevant ADSS Records:** [ISS-301].\n\n"
        "**5. Practical Implementation Recommendations**\n"
        "- Align lab scheduling before rolling out new units."
    )
    with patch("app.services.ollama_client.OllamaClient.chat_text", new=AsyncMock(return_value=fake_gen)):
        r = client.post(
            "/api/assistant/ask",
            headers=fac_hdr,
            json={"question": "Which tasks involve curriculum changes and give me some proposal ideas."},
        )
    assert r.status_code == 200
    ans = r.json()["answer"]
    assert "**1. Existing Curriculum-Related Tasks**" in ans
    assert "**2. Supporting Initiatives**" in ans
    assert "**3. Existing Proposals and Decisions**" in ans
    assert "**4. New Suggested Proposal Ideas**" in ans
    assert "**5. Practical Implementation Recommendations**" in ans
    assert "PROP-301" in ans
    assert "Syllabus harmonization panel" in ans

    # Confirm zero new proposals inserted into DB
    assert len(client.get("/api/proposals?limit=50", headers=fac_hdr).json()) == 1

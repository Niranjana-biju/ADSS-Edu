from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

from tests.conftest import TestingSessionLocal, auth_header
from app.models import Department, Issue, IssuePriority, IssueStatus, Proposal, ProposalStatus, User, UserRole
from app.security import hash_password


def _add_second_faculty():
    db = TestingSessionLocal()
    dept = db.query(Department).first()
    fac2 = User(
        department_id=dept.id,
        full_name="Prof. Anita Rao",
        email="faculty2@test.edu",
        password_hash=hash_password("Faculty@123"),
        role=UserRole.FACULTY,
        designation="Assistant Professor",
    )
    db.add(fac2)
    db.commit()
    db.refresh(fac2)
    uid = fac2.id
    db.close()
    return uid


def test_task_ownership_permissions_and_audit_history(client):
    fac2_id = _add_second_faculty()
    fac1_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    fac2_hdr = auth_header(client, "faculty2@test.edu", "Faculty@123")
    hod_hdr = auth_header(client, "hod@test.edu", "Hod@12345")

    # 1. Faculty cannot assign tasks to another faculty member
    r_forbid_create = client.post(
        "/api/action-items",
        headers=fac1_hdr,
        json={"task_description": "Unauthorized assignment", "owner_user_id": fac2_id},
    )
    assert r_forbid_create.status_code == 403

    # 2. HOD creates an overdue task assigned to faculty2
    yesterday = (date.today() - timedelta(days=2)).isoformat()
    created = client.post(
        "/api/action-items",
        headers=hod_hdr,
        json={
            "task_description": "Publish updated lab rubric",
            "owner_user_id": fac2_id,
            "priority": "high",
            "due_date": yesterday,
            "status": "not_started",
        },
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["status"] == "not_started"
    assert task["priority"] == "high"
    assert task["is_overdue"] is True
    assert task["can_edit"] is True  # HOD can edit

    # 3. Faculty 1 (NOT owner) sees can_edit=False and gets 403 on update
    my_f1 = client.get("/api/action-items?scope=my", headers=fac1_hdr).json()
    assert len(my_f1) == 0
    all_f1 = client.get("/api/action-items?scope=all", headers=fac1_hdr).json()
    assert all_f1[0]["can_edit"] is False

    upd_forbidden = client.patch(
        f"/api/action-items/{task['id']}",
        headers=fac1_hdr,
        json={"status": "completed"},
    )
    assert upd_forbidden.status_code == 403

    # 4. Faculty 2 (assigned owner) CAN update status but CANNOT reassign
    my_f2 = client.get("/api/action-items?scope=my", headers=fac2_hdr).json()
    assert len(my_f2) == 1
    assert my_f2[0]["can_edit"] is True
    assert my_f2[0]["can_reassign"] is False

    reassign_forbidden = client.patch(
        f"/api/action-items/{task['id']}",
        headers=fac2_hdr,
        json={"owner_name": "Dr. Priya Nair"},
    )
    assert reassign_forbidden.status_code == 403

    upd_prog = client.patch(
        f"/api/action-items/{task['id']}",
        headers=fac2_hdr,
        json={"status": "in_progress", "progress_notes": "Rubric drafted"},
    )
    assert upd_prog.status_code == 200
    assert upd_prog.json()["status"] == "in_progress"
    assert upd_prog.json()["is_overdue"] is True

    upd_blocked = client.patch(
        f"/api/action-items/{task['id']}",
        headers=fac2_hdr,
        json={"status": "blocked", "progress_notes": "Waiting on lab slots"},
    )
    assert upd_blocked.status_code == 200
    assert upd_blocked.json()["status"] == "blocked"

    upd_done = client.patch(
        f"/api/action-items/{task['id']}",
        headers=fac2_hdr,
        json={"status": "completed"},
    )
    assert upd_done.status_code == 200
    assert upd_done.json()["status"] == "completed"
    assert upd_done.json()["is_overdue"] is False  # Completed tasks are no longer overdue
    hist = upd_done.json()["history"]
    assert len(hist) >= 4
    transitions = [(h["previous_status"], h["new_status"]) for h in hist if h["event_type"] == "status_changed"]
    assert ("not_started", "in_progress") in transitions
    assert ("in_progress", "blocked") in transitions
    assert ("blocked", "completed") in transitions

    # 5. Pagination header works
    paged = client.get("/api/action-items?limit=1&offset=0", headers=hod_hdr)
    assert paged.status_code == 200
    assert paged.headers.get("X-Total-Count") == "1"


def test_assistant_direct_db_fast_path_and_streaming(client):
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    # Seed an issue & proposal directly
    iss = client.post(
        "/api/issues",
        headers=fac_hdr,
        json={
            "title": "Lab capacity bottleneck",
            "description": "Need more seats for CSE101.",
            "priority": "high",
        },
    ).json()
    client.post(
        "/api/proposals",
        headers=fac_hdr,
        json={
            "issue_id": iss["id"],
            "title": "Expand Lab 3 Hours",
            "description": "Add evening slots.",
            "proposed_solution": "Extend lab schedule to 6 PM.",
            "submit_now": True,
        },
    )

    # Factual queries MUST use direct_db and NEVER invoke Ollama chat_text
    with patch("app.services.ollama_client.OllamaClient.chat_text", new=AsyncMock(side_effect=AssertionError("LLM must not be called for direct DB counts!"))):
        r1 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "How many open issues are there?"})
        assert r1.status_code == 200
        assert r1.json()["retrieval_mode"] == "direct_db"
        # Submitting the proposal moves the issue from Open -> In Review, so Open must be 0!
        assert "**0** **Open** issue(s)" in r1.json()["answer"]
        assert "**1** In Review" in r1.json()["answer"]

        r2 = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "Which proposals are awaiting approval?"})
        assert r2.status_code == 200
        assert r2.json()["retrieval_mode"] == "direct_db"
        assert "Expand Lab 3 Hours" in r2.json()["answer"]

        # Streaming endpoint works for direct DB fast-path too
        stream_resp = client.post("/api/assistant/ask/stream", headers=fac_hdr, json={"question": "Which proposals are awaiting approval?"})
        assert stream_resp.status_code == 200
        assert "event: meta" in stream_resp.text
        assert "event: token" in stream_resp.text
        assert "event: done" in stream_resp.text
        assert "direct_db" in stream_resp.text

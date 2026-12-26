from pathlib import Path
from unittest.mock import AsyncMock, patch

from tests.conftest import TestingSessionLocal, auth_header
from app.models import Department, User, UserRole
from app.security import hash_password


def _add_peer_faculty():
    db = TestingSessionLocal()
    dept = db.query(Department).first()
    u = User(
        department_id=dept.id,
        full_name="Prof. Peer Faculty",
        email="peer@test.edu",
        password_hash=hash_password("Faculty@123"),
        role=UserRole.FACULTY,
    )
    db.add(u)
    db.commit()
    db.close()


def test_hod_cannot_upload_mom_but_can_view(client, sample_mom_path: Path):
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    hod_hdr = auth_header(client, "hod@test.edu", "Hod@12345")

    # HOD upload MUST be rejected with 403
    with open(sample_mom_path, "rb") as f:
        r_hod = client.post(
            "/api/moms/upload",
            headers=hod_hdr,
            files={"file": ("Sample-MoMs.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
    assert r_hod.status_code == 403

    # Faculty upload succeeds and persists job_status
    with patch("app.services.ollama_client.OllamaClient.chat_json", new=AsyncMock(return_value={"title": "Test"})):
        with open(sample_mom_path, "rb") as f:
            r_fac = client.post(
                "/api/moms/upload",
                headers=fac_hdr,
                files={"file": ("Sample-MoMs.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
    assert r_fac.status_code == 201
    mom_id = r_fac.json()["id"]
    assert r_fac.json()["job_status"] == "review_required"

    # HOD CAN list, view detail, and poll job status
    assert len(client.get("/api/moms", headers=hod_hdr).json()) == 1
    assert client.get(f"/api/moms/{mom_id}", headers=hod_hdr).status_code == 200
    assert client.get(f"/api/moms/{mom_id}/job-status", headers=hod_hdr).status_code == 200

    # HOD CANNOT retry extraction, verify, or delete
    assert client.post(f"/api/moms/{mom_id}/retry-extraction", headers=hod_hdr).status_code == 403
    assert client.delete(f"/api/moms/{mom_id}", headers=hod_hdr).status_code == 403


def test_personal_notes_strict_privacy(client):
    _add_peer_faculty()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    peer_hdr = auth_header(client, "peer@test.edu", "Faculty@123")
    hod_hdr = auth_header(client, "hod@test.edu", "Hod@12345")

    task = client.post(
        "/api/action-items",
        headers=fac_hdr,
        json={"task_description": "Prepare syllabus review notes"},
    ).json()

    created = client.post(
        "/api/notes",
        headers=fac_hdr,
        json={"title": "Reminder", "content": "Double-check lab slot numbers", "action_item_id": task["id"]},
    )
    assert created.status_code == 201
    note_id = created.json()["id"]

    # Owner can list, read, update
    assert len(client.get("/api/notes", headers=fac_hdr).json()) == 1
    assert len(client.get(f"/api/notes?action_item_id={task['id']}", headers=fac_hdr).json()) == 1
    upd = client.patch(f"/api/notes/{note_id}", headers=fac_hdr, json={"content": "Updated reminder"})
    assert upd.status_code == 200
    assert upd.json()["content"] == "Updated reminder"

    # Peer faculty sees 0 notes and gets 403 on direct access/edit/delete
    assert client.get("/api/notes", headers=peer_hdr).json() == []
    assert client.get(f"/api/notes?action_item_id={task['id']}", headers=peer_hdr).json() == []
    assert client.get(f"/api/notes/{note_id}", headers=peer_hdr).status_code == 403
    assert client.patch(f"/api/notes/{note_id}", headers=peer_hdr, json={"content": "tamper"}).status_code == 403
    assert client.delete(f"/api/notes/{note_id}", headers=peer_hdr).status_code == 403

    # HOD is strictly blocked from ALL faculty My Notes endpoints (403)
    assert client.get("/api/notes", headers=hod_hdr).status_code == 403
    assert client.post("/api/notes", headers=hod_hdr, json={"content": "hod note"}).status_code == 403
    assert client.get(f"/api/notes/{note_id}", headers=hod_hdr).status_code == 403
    assert client.patch(f"/api/notes/{note_id}", headers=hod_hdr, json={"content": "tamper"}).status_code == 403
    assert client.delete(f"/api/notes/{note_id}", headers=hod_hdr).status_code == 403

    # Owner can delete
    assert client.delete(f"/api/notes/{note_id}", headers=fac_hdr).status_code == 204
    assert client.get("/api/notes", headers=fac_hdr).json() == []


def test_issue_status_dropdown_permissions(client):
    _add_peer_faculty()
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    peer_hdr = auth_header(client, "peer@test.edu", "Faculty@123")
    hod_hdr = auth_header(client, "hod@test.edu", "Hod@12345")

    iss = client.post(
        "/api/issues",
        headers=fac_hdr,
        json={"title": "Course overlap issue", "description": "Audit CS208 and AI204.", "priority": "high"},
    ).json()
    assert iss["can_edit"] is True

    # Peer faculty sees can_edit=False and gets 403 on PATCH
    peer_view = client.get(f"/api/issues/{iss['id']}", headers=peer_hdr).json()
    assert peer_view["can_edit"] is False
    assert client.patch(f"/api/issues/{iss['id']}", headers=peer_hdr, json={"status": "resolved"}).status_code == 403

    # HOD can monitor and update
    hod_view = client.get(f"/api/issues/{iss['id']}", headers=hod_hdr).json()
    assert hod_view["can_edit"] is True
    assert client.patch(f"/api/issues/{iss['id']}", headers=hod_hdr, json={"status": "in_review"}).status_code == 200

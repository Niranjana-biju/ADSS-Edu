from pathlib import Path
from unittest.mock import AsyncMock, patch

from tests.conftest import auth_header
from tests.test_extraction_pipeline import MOCK_EXTRACTION_PAYLOADS


def test_unauthenticated_access_blocked(client):
    assert client.get("/api/issues").status_code == 401
    assert client.get("/api/dashboard/hod").status_code == 401
    bad_login = client.post("/api/auth/login", json={"email": "faculty@test.edu", "password": "wrong"})
    assert bad_login.status_code == 401


def test_end_to_end_extraction_verification_approval_and_rag(client, sample_mom_path: Path):
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")
    hod_hdr = auth_header(client, "hod@test.edu", "Hod@12345")

    # 1. Faculty cannot access HOD dashboard
    assert client.get("/api/dashboard/hod", headers=fac_hdr).status_code == 403

    # 2. Upload Sample-MoMs.docx with mocked Ollama extraction
    with patch("app.services.ollama_client.OllamaClient.chat_json", new=AsyncMock(side_effect=MOCK_EXTRACTION_PAYLOADS)):
        with open(sample_mom_path, "rb") as f:
            upload = client.post(
                "/api/moms/upload",
                headers=fac_hdr,
                files={"file": ("Sample-MoMs.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
    assert upload.status_code == 201, upload.text
    mom = upload.json()
    assert mom["extraction_status"] == "awaiting_verification"
    assert mom["meeting_count"] == 3
    assert mom["is_verified"] is False

    # Policies MUST NOT be auto-created before verification/HOD approval
    assert len(client.get("/api/policies", headers=fac_hdr).json()) == 0

    # 3. Faculty edits one field & verifies
    edited_meetings = mom["extracted_meetings"]
    edited_meetings[0]["venue"] = "CSE Seminar Hall B-204 (Edited)"
    with patch("app.services.ollama_client.OllamaClient.embed_text", new=AsyncMock(return_value=None)):
        ver = client.post(
            f"/api/moms/{mom['id']}/verify",
            headers=fac_hdr,
            json={"meetings": edited_meetings},
        )
    assert ver.status_code == 200, ver.text
    ver_data = ver.json()
    assert ver_data["is_verified"] is True
    assert len(ver_data["saved_meeting_ids"]) == 3
    assert ver_data["extracted_meetings"][0]["venue"] == "CSE Seminar Hall B-204 (Edited)"

    # Still NO auto-created policies!
    assert len(client.get("/api/policies", headers=fac_hdr).json()) == 0

    # 4. Issues and action items populated from verified extraction
    issues = client.get("/api/issues", headers=fac_hdr).json()
    assert len(issues) == 3
    ai_issue = next(i for i in issues if "AI204" in i["title"])
    actions = client.get("/api/action-items", headers=fac_hdr).json()
    # All 8 table action items across the 3 meetings in Sample-MoMs.docx are captured
    assert len(actions) == 8

    # 5. Faculty creates proposal & submits
    with patch("app.services.ollama_client.OllamaClient.embed_text", new=AsyncMock(return_value=None)):
        prop_res = client.post(
            "/api/proposals",
            headers=fac_hdr,
            json={
                "issue_id": ai_issue["id"],
                "title": "Pilot 1-1-1 LTP Structure",
                "description": "Address tutorial gap in AI204 and CS301.",
                "proposed_solution": "Adopt 1-1-1 LTP for two Semester V electives.",
                "submit_now": True,
            },
        )
    assert prop_res.status_code == 201, prop_res.text
    prop = prop_res.json()
    assert prop["status"] == "submitted"

    # 6. Faculty MUST NOT be able to approve proposals
    forbidden = client.post(
        f"/api/proposals/{prop['id']}/review",
        headers=fac_hdr,
        json={"action": "approve", "remarks": "self-approve attempt"},
    )
    assert forbidden.status_code == 403

    # 7. HOD request changes requires remarks
    bad_req = client.post(
        f"/api/proposals/{prop['id']}/review",
        headers=hod_hdr,
        json={"action": "request_changes", "remarks": "  "},
    )
    assert bad_req.status_code == 400

    with patch("app.services.ollama_client.OllamaClient.embed_text", new=AsyncMock(return_value=None)):
        chg = client.post(
            f"/api/proposals/{prop['id']}/review",
            headers=hod_hdr,
            json={"action": "request_changes", "remarks": "Add lab capacity confirmation."},
        )
    assert chg.status_code == 200
    assert chg.json()["status"] == "changes_requested"

    # 8. Faculty revises and resubmits
    with patch("app.services.ollama_client.OllamaClient.embed_text", new=AsyncMock(return_value=None)):
        upd = client.patch(
            f"/api/proposals/{prop['id']}",
            headers=fac_hdr,
            json={"proposed_solution": "Adopt 1-1-1 LTP in Lab C-2 with confirmed Block C capacity."},
        )
        assert upd.status_code == 200
        resub = client.post(f"/api/proposals/{prop['id']}/submit", headers=fac_hdr)
        assert resub.status_code == 200
        assert resub.json()["revision_number"] == 2
        assert resub.json()["status"] == "submitted"

    # 9. HOD approves -> creates exactly ONE policy record
    with patch("app.services.ollama_client.OllamaClient.embed_text", new=AsyncMock(return_value=None)):
        appr = client.post(
            f"/api/proposals/{prop['id']}/review",
            headers=hod_hdr,
            json={"action": "approve", "remarks": "Approved for pilot implementation."},
        )
    assert appr.status_code == 200
    assert appr.json()["status"] == "approved"
    assert appr.json()["policy_code"] == "POL-001"

    # Reviewing again must fail (no duplicate policy possible)
    dup_review = client.post(
        f"/api/proposals/{prop['id']}/review",
        headers=hod_hdr,
        json={"action": "approve", "remarks": "second attempt"},
    )
    assert dup_review.status_code == 400

    policies = client.get("/api/policies", headers=fac_hdr).json()
    assert len(policies) == 1
    assert policies[0]["proposal_code"] == prop["proposal_code"]

    history = client.get("/api/policies/history", headers=fac_hdr).json()
    assert any(h["event_type"] == "policy_approved" for h in history)

    # 10. AI Assistant cites source meetings and refuses unknown queries
    with patch("app.services.ollama_client.OllamaClient.embed_text", new=AsyncMock(return_value=None)), \
         patch("app.services.ollama_client.OllamaClient.chat_text", new=AsyncMock(return_value="1-1-1 LTP was approved in principle [Source: Curriculum Design & Outcome-Based Restructuring].")):
        ans = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "What was decided about 1-1-1 LTP?"})
    assert ans.status_code == 200
    assert len(ans.json()["sources"]) >= 1
    assert any("Curriculum Design" in (s["meeting_title"] or "") for s in ans.json()["sources"])

    with patch("app.services.ollama_client.OllamaClient.embed_text", new=AsyncMock(return_value=None)):
        refusal = client.post("/api/assistant/ask", headers=fac_hdr, json={"question": "What is the campus cafeteria parking tariff?"})
    assert refusal.status_code == 200
    assert "do not contain" in refusal.json()["answer"].lower()
    assert refusal.json()["sources"] == []

    # 11. Analytics uses live database counts
    analytics = client.get("/api/analytics", headers=hod_hdr).json()
    assert analytics["totals"]["issues"] == 3
    assert analytics["totals"]["proposals"] == 1
    assert analytics["totals"]["approved_policies"] == 1

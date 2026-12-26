from tests.conftest import TestingSessionLocal
from app.models import User


def _base_payload(**overrides):
    data = {
        "full_name": "Dr. Kavita Sharma",
        "email": "kavita.sharma@college.edu",
        "password": "Password123",
        "confirm_password": "Password123",
        "college_name": "National Institute of Engineering",
        "department": "Data Science and AI",
    }
    data.update(overrides)
    return data


def test_faculty_registration_login_and_persistence(client):
    # 1. Existing demo Faculty & HOD logins continue working
    r_fac = client.post("/api/auth/login", json={"email": "faculty@test.edu", "password": "Faculty@123"})
    assert r_fac.status_code == 200
    assert r_fac.json()["user"]["role"] == "faculty"

    r_hod = client.post("/api/auth/login", json={"email": "hod@test.edu", "password": "Hod@12345"})
    assert r_hod.status_code == 200
    assert r_hod.json()["user"]["role"] == "hod"

    # 2. New Faculty can register with college & department
    reg = client.post("/api/auth/register", json=_base_payload())
    assert reg.status_code == 201, reg.text
    created = reg.json()
    assert created["email"] == "kavita.sharma@college.edu"
    assert created["role"] == "faculty"
    assert created["college_name"] == "National Institute of Engineering"
    assert created["department_name"] == "Data Science and AI"
    assert "password_hash" not in created
    assert "password" not in created

    # Verify password is stored hashed (never plaintext)
    db = TestingSessionLocal()
    try:
        u = db.query(User).filter(User.email == "kavita.sharma@college.edu").first()
        assert u is not None
        assert u.password_hash != "Password123"
        assert u.college_name == "National Institute of Engineering"
    finally:
        db.close()

    # 3. Newly registered Faculty can log in and see college + department via /me
    login_new = client.post("/api/auth/login", json={"email": "kavita.sharma@college.edu", "password": "Password123"})
    assert login_new.status_code == 200
    tok = login_new.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200
    assert me.json()["role"] == "faculty"
    assert me.json()["college_name"] == "National Institute of Engineering"
    assert me.json()["department_name"] == "Data Science and AI"

    # 4. Existing RBAC remains intact: newly registered Faculty CANNOT perform HOD-only actions
    assert client.post("/api/proposals/999/review", headers={"Authorization": f"Bearer {tok}"}, json={"action": "approve"}).status_code == 403


def test_registration_validation_and_role_escalation_blocked(client):
    # Duplicate email (existing seed account, case-insensitive)
    dup = client.post("/api/auth/register", json=_base_payload(email="FACULTY@test.edu"))
    assert dup.status_code == 409

    # Weak / invalid password (too short or missing digits)
    assert client.post("/api/auth/register", json=_base_payload(password="short", confirm_password="short")).status_code == 422
    assert client.post("/api/auth/register", json=_base_payload(password="onlyletters", confirm_password="onlyletters")).status_code == 422

    # Mismatched password confirmation
    assert client.post("/api/auth/register", json=_base_payload(confirm_password="Different123")).status_code == 422

    # Attempting to register as HOD or pass extra fields MUST be rejected (extra="forbid")
    hod_attempt = client.post("/api/auth/register", json=_base_payload(email="evil.hod@college.edu", role="hod"))
    assert hod_attempt.status_code == 422

    admin_attempt = client.post("/api/auth/register", json=_base_payload(email="evil.admin@college.edu", is_admin=True))
    assert admin_attempt.status_code == 422
    assert client.post("/api/auth/login", json={"email": "evil.hod@college.edu", "password": "Password123"}).status_code == 401

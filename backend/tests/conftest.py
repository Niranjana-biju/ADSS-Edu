import os
from pathlib import Path
import tempfile
import pytest

# Configure isolated SQLite test DB before importing app modules
_TEST_DIR = tempfile.mkdtemp(prefix="adss_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TEST_DIR) / 'test_adss.db'}"
os.environ["UPLOAD_DIR"] = str(Path(_TEST_DIR) / "uploads")
os.environ["AUTO_SEED_DEMO"] = "false"
os.environ["SECRET_KEY"] = "test-secret-key-for-automated-pytest-suite-12345"

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.database import Base, engine, get_db
from app.main import app
from app.models import Department, User, UserRole
from app.security import hash_password
from app.seeds.sample_mom_generator import generate_sample_mom_docx

TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    dept = Department(name="Computer Science & Engineering", code="CSE")
    db.add(dept)
    db.flush()
    fac = User(
        department_id=dept.id,
        full_name="Dr. Priya Nair",
        email="faculty@test.edu",
        password_hash=hash_password("Faculty@123"),
        role=UserRole.FACULTY,
        designation="Associate Professor",
    )
    hod = User(
        department_id=dept.id,
        full_name="Dr. Rajesh Menon",
        email="hod@test.edu",
        password_hash=hash_password("Hod@12345"),
        role=UserRole.HOD,
        designation="Head of Department",
    )
    db.add_all([fac, hod])
    db.commit()
    db.close()
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def sample_mom_path() -> Path:
    path = Path(_TEST_DIR) / "Sample-MoMs.docx"
    return generate_sample_mom_docx(path)


def auth_header(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

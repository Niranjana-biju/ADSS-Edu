import re
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Department, User, UserRole
from app.schemas import DemoAccountInfo, FacultyRegisterRequest, LoginRequest, TokenResponse, UserSummary
from app.security import create_access_token, get_current_user, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _to_user_summary(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
        designation=user.designation,
        college_name=user.college_name,
        department_id=user.department_id,
        department_name=user.department.name if user.department else None,
    )


def _get_or_create_department(db: Session, department_name: str) -> Department:
    clean_name = " ".join(department_name.strip().split())
    existing = (
        db.query(Department)
        .filter(func.lower(Department.name) == clean_name.lower())
        .first()
    )
    if existing:
        return existing

    # Build a unique department code up to 30 characters
    words = [w for w in re.findall(r"[A-Za-z0-9]+", clean_name) if w.lower() not in ("of", "and", "the", "for")]
    if len(words) >= 2:
        base_code = "".join(w[0] for w in words[:8]).upper()
    else:
        base_code = re.sub(r"[^A-Za-z0-9]+", "", clean_name).upper()[:10] or "DEPT"

    code = base_code[:30]
    suffix = 1
    while db.query(Department.id).filter(Department.code == code).first() is not None:
        suffix += 1
        tail = f"-{suffix}"
        code = f"{base_code[:30 - len(tail)]}{tail}"

    dept = Department(name=clean_name[:150], code=code)
    db.add(dept)
    db.flush()
    return dept


@router.post("/register", response_model=UserSummary, status_code=status.HTTP_201_CREATED)
def register_faculty(payload: FacultyRegisterRequest, db: Session = Depends(get_db)):
    """Public self-registration endpoint: always creates a FACULTY account (never HOD)."""
    email = payload.email.strip().lower()
    if db.query(User.id).filter(func.lower(User.email) == email).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    dept = _get_or_create_department(db, payload.department)
    user = User(
        department_id=dept.id,
        full_name=payload.full_name,
        email=email,
        password_hash=hash_password(payload.password),
        role=UserRole.FACULTY,  # Always hardcoded on the backend — never client-supplied
        designation="Faculty Member",
        college_name=payload.college_name,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_user_summary(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    token = create_access_token(user_id=user.id, role=user.role.value, email=user.email)
    return TokenResponse(access_token=token, user=_to_user_summary(user))


@router.get("/me", response_model=UserSummary)
def get_me(current_user: User = Depends(get_current_user)):
    return _to_user_summary(current_user)


@router.get("/users", response_model=List[UserSummary])
def list_department_users(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return active users in the current user's department for task ownership selectors."""
    users = (
        db.query(User)
        .filter(User.department_id == current_user.department_id, User.is_active.is_(True))
        .order_by(User.full_name.asc())
        .all()
    )
    return [_to_user_summary(u) for u in users]


@router.get("/demo-accounts", response_model=List[DemoAccountInfo])
def list_demo_accounts():
    """Return clearly labelled demo accounts for local testing (only when AUTO_SEED_DEMO is enabled)."""
    settings = get_settings()
    if not settings.auto_seed_demo:
        return []
    return [
        DemoAccountInfo(
            label="Faculty Member",
            role=UserRole.FACULTY,
            email=settings.demo_faculty_email,
            password=settings.demo_faculty_password,
            full_name="Dr. Priya Nair",
            designation="Associate Professor & Curriculum Coordinator",
        ),
        DemoAccountInfo(
            label="Faculty Member (LMS Lead)",
            role=UserRole.FACULTY,
            email=settings.demo_faculty2_email,
            password=settings.demo_faculty2_password,
            full_name="Prof. Anita Rao",
            designation="Assistant Professor & LMS Rollout Lead",
        ),
        DemoAccountInfo(
            label="Head of Department (HOD)",
            role=UserRole.HOD,
            email=settings.demo_hod_email,
            password=settings.demo_hod_password,
            full_name="Dr. Rajesh Menon",
            designation="Professor & Head of Department",
        ),
    ]

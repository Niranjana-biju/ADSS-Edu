import asyncio
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import shutil
import uuid
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    ActionItem,
    ActionItemStatus,
    Attendee,
    Decision,
    DecisionHistory,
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
    ProposalReview,
    ProposalStatus,
    ReviewAction,
    Thread,
    ThreadStatus,
    User,
    UserRole,
)
from app.security import hash_password
from app.seeds.sample_mom_generator import generate_sample_mom_docx
from app.services.document_parser import parse_docx
from app.services.meeting_segmenter import segment_meetings
from app.services.rag_service import reindex_all_verified
from app.services.storage_service import compute_sha256


def seed_database(db: Session, run_rag_index: bool = True) -> None:
    """Idempotently populate realistic university administration demo data based on Sample-MoMs.docx."""
    settings = get_settings()

    dept = db.query(Department).filter(Department.code == "CSE").first()
    if not dept:
        dept = Department(
            name="Department of Computer Science & Engineering",
            code="CSE",
            description="AI-Driven Education Management pilot department for curriculum, faculty workload, and digital transformation.",
        )
        db.add(dept)
        db.flush()

    hod = db.query(User).filter(User.email == settings.demo_hod_email).first()
    if not hod:
        hod = User(
            department_id=dept.id,
            full_name="Dr. Rajesh Menon",
            email=settings.demo_hod_email,
            password_hash=hash_password(settings.demo_hod_password),
            role=UserRole.HOD,
            designation="Professor & Head of Department",
        )
        db.add(hod)

    fac1 = db.query(User).filter(User.email == settings.demo_faculty_email).first()
    if not fac1:
        fac1 = User(
            department_id=dept.id,
            full_name="Dr. Priya Nair",
            email=settings.demo_faculty_email,
            password_hash=hash_password(settings.demo_faculty_password),
            role=UserRole.FACULTY,
            designation="Associate Professor & Curriculum Coordinator",
        )
        db.add(fac1)

    fac2 = db.query(User).filter(User.email == settings.demo_faculty2_email).first()
    if not fac2:
        fac2 = User(
            department_id=dept.id,
            full_name="Prof. Anita Rao",
            email=settings.demo_faculty2_email,
            password_hash=hash_password(settings.demo_faculty2_password),
            role=UserRole.FACULTY,
            designation="Assistant Professor & LMS Rollout Lead",
        )
        db.add(fac2)
    db.flush()

    # Skip content seeding if threads already exist
    if db.query(Thread).count() > 0:
        db.commit()
        return

    now = datetime.now(timezone.utc)

    # 1. Create sample threads
    t_curr = Thread(
        department_id=dept.id,
        code="THR-001",
        title="Curriculum Design & 1-1-1 LTP Restructuring",
        description="Ongoing review of core course contact hours, AI204/CS208 overlap, and piloting the 1-1-1 LTP structure for skill-oriented electives.",
        category="Curriculum Design",
        status=ThreadStatus.OPEN,
        created_by_id=fac1.id,
    )
    t_load = Thread(
        department_id=dept.id,
        code="THR-002",
        title="Faculty Course Allocation & Workload Management",
        description="Balancing weekly teaching/lab hours, course preference submission deadlines, and TA co-facilitation.",
        category="Workload Management",
        status=ThreadStatus.OPEN,
        created_by_id=fac1.id,
    )
    t_lms = Thread(
        department_id=dept.id,
        code="THR-003",
        title="LMS Adoption & Digital Transformation",
        description="Phased migration of syllabi, assignment rubrics, and assessment tracking to the institutional LMS.",
        category="Digital Transformation",
        status=ThreadStatus.OPEN,
        created_by_id=fac2.id,
    )
    db.add_all([t_curr, t_load, t_lms])
    db.flush()

    # 2. Generate and register Sample-MoMs.docx
    sample_dir = Path(__file__).resolve().parents[3] / "sample_data"
    sample_path = sample_dir / "Sample-MoMs.docx"
    if not sample_path.exists():
        generate_sample_mom_docx(sample_path)

    content = sample_path.read_bytes()
    file_hash = compute_sha256(content)
    stored_filename = f"seed_{uuid.uuid4().hex[:12]}.docx"
    dest_path = settings.upload_path / stored_filename
    shutil.copy2(sample_path, dest_path)

    raw_text, page_count = parse_docx(dest_path)
    segments = segment_meetings(raw_text)

    mom_doc = MomDocument(
        department_id=dept.id,
        uploaded_by_id=fac1.id,
        original_filename="Sample-MoMs.docx",
        stored_filename=stored_filename,
        file_path=str(dest_path),
        file_ext=".docx",
        mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        file_size_bytes=len(content),
        file_hash=file_hash,
        title_hint="Odd Semester Departmental Meetings (Curriculum, Workload, LMS)",
        raw_text=raw_text,
        page_count=page_count,
        extraction_status=ExtractionStatus.VERIFIED,
        extraction_model="verified-seed",
        meeting_count=3,
        is_verified=True,
        verified_by_id=fac1.id,
        verified_at=now - timedelta(days=12),
    )
    db.add(mom_doc)
    db.flush()

    seg_texts = [s[1] for s in segments] + ["", "", ""]

    # 3. Verified Meetings
    m1 = Meeting(
        mom_document_id=mom_doc.id,
        thread_id=t_curr.id,
        sequence_index=1,
        title="Curriculum Design & Outcome-Based Restructuring",
        theme="Curriculum Design",
        meeting_date=date(2026, 9, 12),
        meeting_date_text="2026-09-12",
        start_time="10:00 AM",
        end_time="11:45 AM",
        venue="CSE Seminar Hall B-204",
        chairperson="Dr. Rajesh Menon, Head of Department",
        summary="Reviewed undergraduate core course structures for Semester V and discussed aligning contact hours with hands-on laboratory requirements under the proposed 1-1-1 LTP structure for skill-oriented electives.",
        discussion_points=[
            "Moving CS301 to a 3-0-2 model while piloting a 1-1-1 LTP structure for emerging AI skill electives.",
            "Suggested forming an industry advisory subcommittee to review CO-PO mappings before the BoS meeting.",
        ],
        concerns=["Lab slot saturation in Block C if extra tutorial-cum-lab blocks are introduced without timetable revision."],
        proposed_solutions=[
            "Pilot the 1-1-1 LTP structure for two new Semester V AI skill electives.",
            "Constitute a two-member syllabus harmonization panel to deduplicate CS208 and AI204.",
        ],
        proposals_mentioned=[{"title": "Adopt 1-1-1 LTP structure departmental-wide after pilot evaluation", "status": "proposed"}],
        policies_mentioned=[],
        source_excerpt=seg_texts[0],
        is_verified=True,
    )
    m2 = Meeting(
        mom_document_id=mom_doc.id,
        thread_id=t_load.id,
        sequence_index=2,
        title="Faculty Course Allocation and Workload Management",
        theme="Faculty Course Allocation and Workload Management",
        meeting_date=date(2026, 9, 24),
        meeting_date_text="2026-09-24",
        start_time="02:30 PM",
        end_time=None,
        venue="Department Conference Room A-102",
        chairperson="Dr. Rajesh Menon, Head of Department",
        summary="Reviewed uneven teaching load distribution across faculty members for the upcoming semester, particularly heavy laboratory supervision loads for junior faculty handling first-year programming labs.",
        discussion_points=[
            "Lab credit weighting inconsistencies presented by Dr. Meera Deshmukh.",
            "Revisit graduate Teaching Assistant (TA) co-facilitation for introductory Python lab sections (deferred pending Dean stipend approval).",
        ],
        concerns=["Heavy lab hours are reducing research advising bandwidth for junior faculty."],
        proposed_solutions=["Standardize course preference collection 4 weeks before semester start."],
        proposals_mentioned=[],
        policies_mentioned=[{"title": "University Faculty Workload Norm (14-16 weekly equivalent hours)", "status": "existing reference"}],
        source_excerpt=seg_texts[1],
        is_verified=True,
    )
    m3 = Meeting(
        mom_document_id=mom_doc.id,
        thread_id=t_lms.id,
        sequence_index=3,
        title="LMS Adoption and Digital Transformation",
        theme="LMS Adoption and Digital Transformation",
        meeting_date=date(2026, 10, 3),
        meeting_date_text="2026-10-03",
        start_time="11:00 AM",
        end_time="12:30 PM",
        venue="Digital Learning Studio C-301",
        chairperson="Dr. Rajesh Menon, Head of Department",
        summary="Evaluated current faculty adoption rates of the institutional LMS, tracked technical onboarding bottlenecks, and reviewed timelines for migrating course rubrics and assessment grades onto the LMS.",
        discussion_points=[
            "Only 42% of core courses currently publish assignments and grading rubrics on the LMS.",
            "Faculty prefer short hands-on clinics over long PDF manuals.",
            "IT identified a session-timeout misconfiguration in the SSO gateway.",
        ],
        concerns=["Intermittent SSO login failures during peak morning quiz sessions."],
        proposed_solutions=["Run two 60-minute faculty LMS rubric grading workshops and fix SSO timeout configuration."],
        proposals_mentioned=[],
        policies_mentioned=[],
        source_excerpt=seg_texts[2],
        is_verified=True,
    )
    db.add_all([m1, m2, m3])
    db.flush()

    # Attendees
    db.add_all([
        Attendee(meeting_id=m1.id, user_id=hod.id, name="Dr. Rajesh Menon", role="Head of Department (Chair)", attendance_status="Present"),
        Attendee(meeting_id=m1.id, user_id=fac1.id, name="Dr. Priya Nair", role="Associate Professor & Curriculum Coordinator", attendance_status="Present"),
        Attendee(meeting_id=m1.id, user_id=fac2.id, name="Prof. Anita Rao", role="Assistant Professor (AI & Data Science)", attendance_status="Present"),
        Attendee(meeting_id=m1.id, name="Dr. Vikram Kulkarni", role="Professor (Systems Engineering)", attendance_status="Present"),
        Attendee(meeting_id=m2.id, user_id=hod.id, name="Dr. Rajesh Menon", role="Head of Department (Chair)", attendance_status="Present"),
        Attendee(meeting_id=m2.id, name="Dr. Meera Deshmukh", role="Timetable Coordinator", attendance_status="Present"),
        Attendee(meeting_id=m2.id, name="Prof. Karthik Subramanian", role="Assistant Professor", attendance_status="Present"),
        Attendee(meeting_id=m3.id, user_id=hod.id, name="Dr. Rajesh Menon", role="Head of Department (Chair)", attendance_status="Present"),
        Attendee(meeting_id=m3.id, user_id=fac2.id, name="Prof. Anita Rao", role="LMS Rollout Lead", attendance_status="Present"),
        Attendee(meeting_id=m3.id, name="Mr. Arvind Patel", role="IT Infrastructure Coordinator", attendance_status="Present"),
    ])

    # Decisions (distinguishing suggestions vs approved in principle vs approved)
    d1 = Decision(
        meeting_id=m1.id,
        thread_id=t_curr.id,
        title="Pilot 1-1-1 LTP structure for two Semester V AI skill electives",
        details="Endorsed in principle to pilot the 1-1-1 LTP structure for two new Semester V AI skill electives starting the next odd semester, pending final syllabus submission and formal HOD/BoS sign-off.",
        decision_status=DecisionStatus.APPROVED_IN_PRINCIPLE,
        source_reference="Meeting 1 — Proposed Solutions & Decisions",
    )
    d2 = Decision(
        meeting_id=m1.id,
        thread_id=t_curr.id,
        title="Constitute CS208/AI204 syllabus harmonization panel",
        details="Dr. Priya Nair and Prof. Anita Rao constituted as a two-member panel to audit overlap between CS208 and AI204 and submit a revised module matrix.",
        decision_status=DecisionStatus.APPROVED,
        source_reference="Meeting 1 — Proposed Solutions & Decisions",
    )
    d3 = Decision(
        meeting_id=m1.id,
        thread_id=t_curr.id,
        title="Industry advisory subcommittee for CO-PO review",
        details="Prof. Anita Rao suggested forming an industry advisory subcommittee to review updated CO-PO mappings before the next BoS meeting. No formal vote was taken.",
        decision_status=DecisionStatus.SUGGESTION,
        source_reference="Meeting 1 — Discussion Points",
    )
    d4 = Decision(
        meeting_id=m2.id,
        thread_id=t_load.id,
        title="Four-week advance deadline for course preference forms",
        details="Course preference forms must be submitted at least four weeks prior to semester commencement using the standardized departmental allocation template.",
        decision_status=DecisionStatus.APPROVED,
        source_reference="Meeting 2 — Decisions Taken",
    )
    d5 = Decision(
        meeting_id=m3.id,
        thread_id=t_lms.id,
        title="Designate Prof. Anita Rao as LMS Rollout Lead",
        details="Prof. Anita Rao is officially responsible for coordinating faculty onboarding clinics and weekly LMS adoption tracking.",
        decision_status=DecisionStatus.APPROVED,
        source_reference="Meeting 3 — Decisions Taken",
    )
    d6 = Decision(
        meeting_id=m3.id,
        thread_id=t_lms.id,
        title="Phased migration of syllabi and rubrics to LMS",
        details="Approved in principle to migrate Semester III–VII syllabi, attendance summaries, and assignment rubrics to the LMS by end of semester, subject to SSO stability confirmation.",
        decision_status=DecisionStatus.APPROVED_IN_PRINCIPLE,
        source_reference="Meeting 3 — Decisions Taken",
    )
    db.add_all([d1, d2, d3, d4, d5, d6])

    # Issues
    i1 = Issue(
        issue_code="ISS-001",
        department_id=dept.id,
        thread_id=t_curr.id,
        meeting_id=m1.id,
        title="Lecture vs. practical hour imbalance in AI204 and CS301",
        description="Students reported insufficient guided tutorial time prior to lab assessments in AI204 (Foundations of Machine Learning) and CS301 (Database Systems). Committee evaluating the 1-1-1 LTP structure for skill-oriented electives.",
        responsible_person="Dr. Priya Nair",
        assigned_user_id=fac1.id,
        priority=IssuePriority.HIGH,
        status=IssueStatus.IN_REVIEW,
        source_reference="Meeting 1 — Issues Raised #1",
        is_from_mom=True,
        created_by_id=fac1.id,
    )
    i2 = Issue(
        issue_code="ISS-002",
        department_id=dept.id,
        thread_id=t_curr.id,
        meeting_id=m1.id,
        title="Syllabus overlap between CS208 and AI204 probability modules",
        description="Overlapping probability and statistics topics between CS208 (Discrete Structures) and AI204 are causing redundant lecture coverage.",
        responsible_person="Prof. Anita Rao",
        assigned_user_id=fac2.id,
        priority=IssuePriority.MEDIUM,
        status=IssueStatus.IN_PROGRESS,
        source_reference="Meeting 1 — Issues Raised #2",
        is_from_mom=True,
        created_by_id=fac1.id,
    )
    i3 = Issue(
        issue_code="ISS-003",
        department_id=dept.id,
        thread_id=t_load.id,
        meeting_id=m2.id,
        title="Unequal teaching load exceeding 14-16 hour norm for junior faculty",
        description="Three Assistant Professors are assigned 18–20 weekly hours including introductory labs, exceeding the departmental norm of 14–16 hours.",
        responsible_person="Dr. Meera Deshmukh",
        priority=IssuePriority.HIGH,
        status=IssueStatus.OPEN,
        source_reference="Meeting 2 — Issues Raised #1",
        is_from_mom=True,
        created_by_id=fac1.id,
    )
    i4 = Issue(
        issue_code="ISS-004",
        department_id=dept.id,
        thread_id=t_load.id,
        meeting_id=m2.id,
        title="Late faculty course preference submissions",
        description="Delayed course preference forms postponed finalization of the odd semester timetable.",
        responsible_person="Dr. Meera Deshmukh",
        priority=IssuePriority.MEDIUM,
        status=IssueStatus.RESOLVED,
        source_reference="Meeting 2 — Issues Raised #2",
        is_from_mom=True,
        created_by_id=fac1.id,
    )
    i5 = Issue(
        issue_code="ISS-005",
        department_id=dept.id,
        thread_id=t_lms.id,
        meeting_id=m3.id,
        title="Low LMS adoption for rubric-based grading (42% core courses)",
        description="Only 42% of core courses currently publish assignments and grading rubrics on the institutional LMS.",
        responsible_person="Prof. Anita Rao",
        assigned_user_id=fac2.id,
        priority=IssuePriority.HIGH,
        status=IssueStatus.IN_PROGRESS,
        source_reference="Meeting 3 — Issues Raised #1",
        is_from_mom=True,
        created_by_id=fac2.id,
    )
    i6 = Issue(
        issue_code="ISS-006",
        department_id=dept.id,
        thread_id=t_lms.id,
        meeting_id=m3.id,
        title="Intermittent SSO login failures during morning LMS quizzes",
        description="Session-timeout misconfiguration in the SSO gateway causes login drops during peak morning quiz sessions.",
        responsible_person="Mr. Arvind Patel",
        priority=IssuePriority.CRITICAL,
        status=IssueStatus.OPEN,
        source_reference="Meeting 3 — Issues Raised #2",
        is_from_mom=True,
        created_by_id=fac2.id,
    )
    db.add_all([i1, i2, i3, i4, i5, i6])
    db.flush()

    today = date.today()
    # Action Items (mix of upcoming, overdue, completed so dashboards are genuinely informative)
    db.add_all([
        ActionItem(
            meeting_id=m1.id, issue_id=i1.id, thread_id=t_curr.id,
            task_description="Prepare detailed 1-1-1 LTP pilot syllabus draft for Semester V AI electives",
            owner_name="Dr. Priya Nair", owner_user_id=fac1.id,
            due_date=today + timedelta(days=9), due_date_text=(today + timedelta(days=9)).isoformat(),
            status=ActionItemStatus.IN_PROGRESS, source_reference="Meeting 1 — Action Items",
        ),
        ActionItem(
            meeting_id=m1.id, issue_id=i2.id, thread_id=t_curr.id,
            task_description="Audit CS208 and AI204 overlap and submit topic deduplication sheet",
            owner_name="Prof. Anita Rao", owner_user_id=fac2.id,
            due_date=today + timedelta(days=4), due_date_text=(today + timedelta(days=4)).isoformat(),
            status=ActionItemStatus.IN_PROGRESS, source_reference="Meeting 1 — Action Items",
        ),
        ActionItem(
            meeting_id=m1.id, issue_id=i1.id, thread_id=t_curr.id,
            task_description="Assess Block C lab slot capacity for extra practical sessions",
            owner_name="Dr. Vikram Kulkarni", priority=IssuePriority.HIGH,
            due_date=today - timedelta(days=3), due_date_text=(today - timedelta(days=3)).isoformat(),
            status=ActionItemStatus.NOT_STARTED, source_reference="Meeting 1 — Action Items",
        ),
        ActionItem(
            meeting_id=m2.id, issue_id=i3.id, thread_id=t_load.id,
            task_description="Rebalance contact hours using updated lab weighting formula and share draft matrix",
            owner_name="Dr. Meera Deshmukh", priority=IssuePriority.MEDIUM,
            due_date=today + timedelta(days=14), due_date_text=(today + timedelta(days=14)).isoformat(),
            status=ActionItemStatus.NOT_STARTED, source_reference="Meeting 2 — Action Items",
        ),
        ActionItem(
            meeting_id=m3.id, issue_id=i6.id, thread_id=t_lms.id,
            task_description="Resolve SSO gateway session-timeout issue and publish uptime report",
            owner_name="Mr. Arvind Patel", priority=IssuePriority.CRITICAL,
            due_date=today - timedelta(days=5), due_date_text=(today - timedelta(days=5)).isoformat(),
            status=ActionItemStatus.IN_PROGRESS, source_reference="Meeting 3 — Action Items",
        ),
        ActionItem(
            meeting_id=m3.id, issue_id=i5.id, thread_id=t_lms.id,
            task_description="Conduct two 60-minute faculty LMS rubric grading workshops",
            owner_name="Prof. Anita Rao", owner_user_id=fac2.id, priority=IssuePriority.MEDIUM,
            due_date=today + timedelta(days=12), due_date_text=(today + timedelta(days=12)).isoformat(),
            status=ActionItemStatus.NOT_STARTED, source_reference="Meeting 3 — Action Items",
        ),
        ActionItem(
            meeting_id=m3.id, issue_id=i5.id, thread_id=t_lms.id,
            task_description="Share course-by-course LMS migration readiness checklist with faculty",
            owner_name="Prof. Anita Rao", owner_user_id=fac2.id,
            due_date=today - timedelta(days=8), due_date_text=(today - timedelta(days=8)).isoformat(),
            status=ActionItemStatus.COMPLETED, completed_at=now - timedelta(days=9),
            source_reference="Meeting 3 — Action Items",
        ),
    ])

    # Proposals
    p1 = Proposal(
        proposal_code="PROP-001",
        department_id=dept.id,
        issue_id=i1.id,
        thread_id=t_curr.id,
        supporting_meeting_id=m1.id,
        title="Adopt 1-1-1 LTP Pilot Structure for Semester V AI Skill Electives",
        description="Proposal to pilot 1 hour Lecture, 1 hour Tutorial, and 1 hour Practical (1-1-1 LTP) for two new Semester V AI skill electives to address the guided practice gap reported in AI204.",
        proposed_solution="Convert two Semester V skill electives to a 1-1-1 LTP format with continuous rubric-based lab assessment. Review student outcomes after one semester before expanding department-wide.",
        expected_impact="Improves hands-on readiness and balances weekly lab congestion.",
        status=ProposalStatus.SUBMITTED,
        revision_number=1,
        submitted_by_id=fac1.id,
        submitted_at=now - timedelta(days=2),
    )
    p2 = Proposal(
        proposal_code="PROP-002",
        department_id=dept.id,
        issue_id=i4.id,
        thread_id=t_load.id,
        supporting_meeting_id=m2.id,
        title="Standardize Four-Week Advance Course Preference Submission",
        description="Eliminates last-minute timetable bottlenecks by mandating course preference submissions through the departmental template four weeks prior to semester start.",
        proposed_solution="Enforce a fixed T-28 days submission cutoff with automated timetable review at T-21 days.",
        expected_impact="Timely timetable publication and fairer allocation review window.",
        status=ProposalStatus.APPROVED,
        revision_number=1,
        latest_remarks="Approved for immediate adoption from the upcoming academic term.",
        submitted_by_id=fac1.id,
        submitted_at=now - timedelta(days=10),
        reviewed_by_id=hod.id,
        reviewed_at=now - timedelta(days=7),
    )
    p3 = Proposal(
        proposal_code="PROP-003",
        department_id=dept.id,
        issue_id=i5.id,
        thread_id=t_lms.id,
        supporting_meeting_id=m3.id,
        title="Mandatory LMS Rubric Publishing for Core Courses",
        description="Proposes requiring all core courses (Semesters III–VII) to publish assignments and grading rubrics on the LMS to lift adoption from 42% to 100%.",
        proposed_solution="Tie rubric onboarding to two short faculty clinics led by Prof. Anita Rao and complete migration prior to mid-semester exams.",
        expected_impact="Consistent transparent evaluation across core courses.",
        status=ProposalStatus.CHANGES_REQUESTED,
        revision_number=1,
        latest_remarks="Please attach the IT confirmation timeline for resolving the SSO session-timeout issue before mandating LMS quizzes and rubrics.",
        submitted_by_id=fac2.id,
        submitted_at=now - timedelta(days=6),
        reviewed_by_id=hod.id,
        reviewed_at=now - timedelta(days=3),
    )
    db.add_all([p1, p2, p3])
    db.flush()

    db.add_all([
        ProposalReview(
            proposal_id=p2.id, reviewer_id=hod.id, action=ReviewAction.APPROVE,
            remarks="Approved for immediate adoption from the upcoming academic term.",
            previous_status=ProposalStatus.SUBMITTED, new_status=ProposalStatus.APPROVED,
            revision_number=1, created_at=now - timedelta(days=7),
        ),
        ProposalReview(
            proposal_id=p3.id, reviewer_id=hod.id, action=ReviewAction.REQUEST_CHANGES,
            remarks="Please attach the IT confirmation timeline for resolving the SSO session-timeout issue before mandating LMS quizzes and rubrics.",
            previous_status=ProposalStatus.SUBMITTED, new_status=ProposalStatus.CHANGES_REQUESTED,
            revision_number=1, created_at=now - timedelta(days=3),
        ),
    ])

    pol1 = Policy(
        policy_code="POL-001",
        department_id=dept.id,
        proposal_id=p2.id,
        issue_id=i4.id,
        thread_id=t_load.id,
        source_meeting_id=m2.id,
        title="Four-Week Advance Course Preference Submission Policy",
        summary=p2.description,
        approved_solution=p2.proposed_solution,
        approved_by_id=hod.id,
        approval_remarks=p2.latest_remarks,
        approved_at=now - timedelta(days=7),
        effective_date=date(2026, 11, 1),
        is_active=True,
    )
    db.add(pol1)
    db.flush()

    # Decision History timeline
    db.add_all([
        DecisionHistory(
            department_id=dept.id, event_type="mom_verified",
            title="Verified Sample-MoMs.docx (3 Meetings)",
            description="Faculty verified extracted metadata, issues, decisions, and action items for Curriculum Design, Faculty Workload, and LMS Adoption meetings.",
            actor_id=fac1.id, actor_name=fac1.full_name, thread_id=t_curr.id, meeting_id=m1.id,
            event_date=now - timedelta(days=12),
        ),
        DecisionHistory(
            department_id=dept.id, event_type="proposal_submitted",
            title="Submitted PROP-002: Four-Week Advance Course Preference Submission",
            description="Linked to ISS-004 from Faculty Course Allocation & Workload Management meeting.",
            actor_id=fac1.id, actor_name=fac1.full_name, thread_id=t_load.id, issue_id=i4.id, proposal_id=p2.id,
            event_date=now - timedelta(days=10),
        ),
        DecisionHistory(
            department_id=dept.id, event_type="policy_approved",
            title="Approved POL-001: Four-Week Advance Course Preference Submission Policy",
            description="HOD Dr. Rajesh Menon approved PROP-002 and recorded it as official departmental policy POL-001.",
            actor_id=hod.id, actor_name=hod.full_name, thread_id=t_load.id, issue_id=i4.id, proposal_id=p2.id, policy_id=pol1.id,
            event_date=now - timedelta(days=7),
        ),
        DecisionHistory(
            department_id=dept.id, event_type="proposal_changes_requested",
            title="Changes Requested on PROP-003: Mandatory LMS Rubric Publishing",
            description="HOD requested IT SSO resolution timeline prior to mandatory LMS adoption.",
            actor_id=hod.id, actor_name=hod.full_name, thread_id=t_lms.id, issue_id=i5.id, proposal_id=p3.id,
            event_date=now - timedelta(days=3),
        ),
        DecisionHistory(
            department_id=dept.id, event_type="proposal_submitted",
            title="Submitted PROP-001: Adopt 1-1-1 LTP Pilot Structure",
            description="Awaiting HOD review for Semester V AI skill electives.",
            actor_id=fac1.id, actor_name=fac1.full_name, thread_id=t_curr.id, issue_id=i1.id, proposal_id=p1.id,
            event_date=now - timedelta(days=2),
        ),
    ])

    db.commit()

    if run_rag_index:
        try:
            asyncio.run(reindex_all_verified(db))
        except RuntimeError:
            # Already inside an event loop; caller can schedule reindex separately
            pass

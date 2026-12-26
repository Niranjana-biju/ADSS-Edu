from pathlib import Path
from docx import Document
from docx.shared import Pt, RGBColor


def _add_kv_table(doc: Document, rows: list[tuple[str, str]]) -> None:
    table = doc.add_table(rows=len(rows), cols=2)
    table.style = "Table Grid"
    for i, (k, v) in enumerate(rows):
        c0, c1 = table.rows[i].cells[0], table.rows[i].cells[1]
        c0.text = k
        c1.text = v
        for run in c0.paragraphs[0].runs:
            run.bold = True


def _add_action_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    table = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    table.style = "Table Grid"
    for j, h in enumerate(headers):
        cell = table.rows[0].cells[j]
        cell.text = h
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            table.rows[i].cells[j].text = val


def generate_sample_mom_docx(output_path: str | Path) -> Path:
    """Generate a realistic multi-meeting Sample-MoMs.docx covering:
    1. Curriculum Design (including 1-1-1 LTP structure & CS301/AI204)
    2. Faculty Course Allocation and Workload Management
    3. LMS Adoption and Digital Transformation

    Intentionally includes:
    - Tables and structured headings
    - Clear distinction between suggestions, approval in principle, and approved decisions
    - Missing fields (e.g., end time / effective date absent in one meeting) to test non-fabrication
    - Explicit action item owners and deadlines
    """
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()

    title = doc.add_heading("Department of Computer Science & Engineering — Consolidated Minutes of Meetings", level=0)
    for run in title.runs:
        run.font.color.rgb = RGBColor(15, 37, 68)
    doc.add_paragraph("Academic Year 2026–2027 | Odd Semester Administrative Review Record")
    doc.add_paragraph("Compiled by the Departmental Academic Office for review, verification, and archival.")

    doc.add_page_break()

    # --- MEETING 1 ---
    doc.add_heading("Minutes of Meeting 1: Curriculum Design & Outcome-Based Restructuring", level=1)
    _add_kv_table(doc, [
        ("Theme", "Curriculum Design"),
        ("Date", "2026-09-12"),
        ("Time", "10:00 AM - 11:45 AM"),
        ("Venue", "CSE Seminar Hall B-204"),
        ("Chairperson", "Dr. Rajesh Menon, Head of Department"),
    ])

    doc.add_heading("Attendees", level=2)
    _add_action_table(doc, ["Name", "Role", "Status"], [
        ["Dr. Rajesh Menon", "Head of Department (Chair)", "Present"],
        ["Dr. Priya Nair", "Associate Professor & Curriculum Coordinator", "Present"],
        ["Prof. Anita Rao", "Assistant Professor (AI & Data Science)", "Present"],
        ["Dr. Vikram Kulkarni", "Professor (Systems Engineering)", "Present"],
        ["Mr. Suresh Iyer", "Academic Affairs Officer", "Present"],
    ])

    doc.add_heading("Summary", level=2)
    doc.add_paragraph(
        "The committee reviewed undergraduate core course structures for Semester V and discussed aligning "
        "contact hours with hands-on laboratory requirements under the proposed 1-1-1 LTP structure for "
        "skill-oriented electives."
    )

    doc.add_heading("Issues Raised", level=2)
    doc.add_paragraph(
        "1. Imbalance between lecture and practical hours in AI204 (Foundations of Machine Learning) and "
        "CS301 (Database Systems): students reported insufficient guided tutorial time prior to lab assessments.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "2. Overlapping content between CS208 (Discrete Structures) and AI204 probability modules leading to redundant coverage.",
        style="List Bullet",
    )

    doc.add_heading("Discussion Points & Concerns", level=2)
    doc.add_paragraph(
        "Dr. Priya Nair noted that moving CS301 to a 3-0-2 model while piloting a 1-1-1 LTP structure for emerging "
        "AI skill electives would improve continuous evaluation. Dr. Vikram Kulkarni raised concerns about lab "
        "slot saturation in Block C if extra tutorial-cum-lab blocks are introduced without timetable revision.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "Suggestion: Prof. Anita Rao suggested forming an industry advisory subcommittee to review updated "
        "CO-PO mappings before the next Board of Studies (BoS) meeting. No formal vote was taken on this suggestion.",
        style="List Bullet",
    )

    doc.add_heading("Proposed Solutions & Decisions", level=2)
    doc.add_paragraph(
        "Approved in Principle: The committee endorsed in principle piloting the 1-1-1 LTP structure for two "
        "new Semester V AI skill electives starting the next odd semester, pending final syllabus submission "
        "and formal HOD/BoS sign-off.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "Decision Taken (Approved): A two-member syllabus harmonization panel (Dr. Priya Nair and Prof. Anita Rao) "
        "is constituted to audit overlap between CS208 and AI204 and submit a revised module matrix.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "Proposal Mentioned: Formal curriculum proposal to adopt the 1-1-1 LTP structure departmental-wide "
        "after pilot evaluation.",
        style="List Bullet",
    )

    doc.add_heading("Action Items", level=2)
    _add_action_table(doc, ["Task Description", "Responsible Person", "Deadline", "Status"], [
        ["Prepare detailed 1-1-1 LTP pilot syllabus draft for Semester V AI electives", "Dr. Priya Nair", "2026-10-05", "Pending"],
        ["Audit CS208 and AI204 overlap and submit topic deduplication sheet", "Prof. Anita Rao", "2026-09-28", "In Progress"],
        ["Assess Block C lab slot capacity for extra practical sessions", "Dr. Vikram Kulkarni", "2026-10-10", "Pending"],
    ])

    doc.add_page_break()

    # --- MEETING 2 ---
    doc.add_heading("Minutes of Meeting 2: Faculty Course Allocation and Workload Management", level=1)
    _add_kv_table(doc, [
        ("Theme", "Faculty Course Allocation and Workload Management"),
        ("Date", "2026-09-24"),
        ("Time", "02:30 PM"),
        ("Venue", "Department Conference Room A-102"),
        ("Chairperson", "Dr. Rajesh Menon, Head of Department"),
    ])
    # Note: End time intentionally omitted to test non-fabrication

    doc.add_heading("Attendees", level=2)
    _add_action_table(doc, ["Name", "Role", "Status"], [
        ["Dr. Rajesh Menon", "Head of Department (Chair)", "Present"],
        ["Dr. Meera Deshmukh", "Timetable Coordinator", "Present"],
        ["Dr. Vikram Kulkarni", "Professor", "Present"],
        ["Prof. Karthik Subramanian", "Assistant Professor", "Present"],
    ])

    doc.add_heading("Summary", level=2)
    doc.add_paragraph(
        "Reviewed uneven teaching load distribution across faculty members for the upcoming semester, "
        "particularly heavy laboratory supervision loads for junior faculty handling first-year programming labs."
    )

    doc.add_heading("Issues Raised", level=2)
    doc.add_paragraph(
        "1. Unequal contact hours: three Assistant Professors are assigned 18–20 weekly hours including labs, "
        "exceeding the departmental norm of 14–16 hours.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "2. Late course preference submissions delayed finalization of the odd semester timetable.",
        style="List Bullet",
    )

    doc.add_heading("Discussion Points & Concerns", level=2)
    doc.add_paragraph(
        "Dr. Meera Deshmukh presented current load sheets showing lab credit weighting inconsistencies. "
        "Prof. Karthik Subramanian raised concern that heavy lab hours are reducing research advising bandwidth.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "Suggestion: Revisit whether graduate Teaching Assistants (TAs) can co-facilitate introductory "
        "Python lab sections to ease faculty load. Deferred pending Dean approval of TA stipends.",
        style="List Bullet",
    )

    doc.add_heading("Decisions Taken", level=2)
    doc.add_paragraph(
        "Decision Taken (Approved): Course preference forms must be submitted at least four weeks prior to "
        "semester commencement using the standardized departmental allocation template.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "Policy Mentioned: Existing University Faculty Workload Norm (14–16 weekly equivalent hours) remains "
        "the baseline reference pending revised HOD policy approval.",
        style="List Bullet",
    )

    doc.add_heading("Action Items", level=2)
    _add_action_table(doc, ["Task Description", "Responsible Person", "Deadline", "Status"], [
        ["Rebalance contact hours using updated lab weighting formula and share draft matrix", "Dr. Meera Deshmukh", "2026-10-08", "Pending"],
        ["Submit formal proposal for TA co-facilitation in CS101 Programming Labs", "Prof. Karthik Subramanian", "2026-10-15", "Pending"],
    ])

    doc.add_page_break()

    # --- MEETING 3 ---
    doc.add_heading("Minutes of Meeting 3: LMS Adoption and Digital Transformation", level=1)
    _add_kv_table(doc, [
        ("Theme", "LMS Adoption and Digital Transformation"),
        ("Date", "2026-10-03"),
        ("Time", "11:00 AM - 12:30 PM"),
        ("Venue", "Digital Learning Studio C-301"),
        ("Chairperson", "Dr. Rajesh Menon, Head of Department"),
    ])

    doc.add_heading("Attendees", level=2)
    _add_action_table(doc, ["Name", "Role", "Status"], [
        ["Dr. Rajesh Menon", "Head of Department (Chair)", "Present"],
        ["Prof. Anita Rao", "LMS Rollout Lead", "Present"],
        ["Mr. Arvind Patel", "IT Infrastructure Coordinator", "Present"],
        ["Dr. Priya Nair", "Associate Professor", "Present"],
    ])

    doc.add_heading("Summary", level=2)
    doc.add_paragraph(
        "Evaluated current faculty adoption rates of the institutional Learning Management System (LMS), "
        "tracked technical onboarding bottlenecks, and reviewed timelines for migrating course rubrics "
        "and continuous assessment grades onto the LMS."
    )

    doc.add_heading("Issues Raised", level=2)
    doc.add_paragraph(
        "1. Low LMS adoption for rubric-based grading: only 42% of core courses currently publish "
        "assignments and grading rubrics on the LMS.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "2. Intermittent SSO login failures reported during peak morning quiz sessions.",
        style="List Bullet",
    )

    doc.add_heading("Discussion Points & Concerns", level=2)
    doc.add_paragraph(
        "Prof. Anita Rao reported that faculty need short hands-on clinics rather than long documentation PDFs. "
        "Mr. Arvind Patel confirmed the IT team identified a session-timeout misconfiguration in the SSO gateway.",
        style="List Bullet",
    )

    doc.add_heading("Decisions Taken", level=2)
    doc.add_paragraph(
        "Decision Taken (Approved): Prof. Anita Rao is designated as the departmental LMS Rollout Lead "
        "to coordinate onboarding clinics and weekly adoption tracking.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "Approved in Principle: Phased migration of all Semester III–VII syllabi, attendance summaries, and "
        "assignment rubrics to the LMS by the end of the current academic semester, subject to SSO stability confirmation.",
        style="List Bullet",
    )
    doc.add_paragraph(
        "Suggestion: Add an automated reminder email 48 hours before assignment deadlines; deferred for IT feasibility review.",
        style="List Bullet",
    )

    doc.add_heading("Action Items", level=2)
    _add_action_table(doc, ["Task Description", "Responsible Person", "Deadline", "Status"], [
        ["Resolve SSO gateway session-timeout issue and publish uptime report", "Mr. Arvind Patel", "2026-10-12", "In Progress"],
        ["Conduct two 60-minute faculty LMS rubric grading workshops", "Prof. Anita Rao", "2026-10-20", "Pending"],
        ["Share course-by-course LMS migration readiness checklist with faculty", "Prof. Anita Rao", "2026-10-14", "Pending"],
    ])

    doc.save(str(dest))
    return dest


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[3] / "sample_data" / "Sample-MoMs.docx"
    generate_sample_mom_docx(out)
    print(f"Generated: {out}")

# Administrative Decision Support System (ADSS)
**for AI-Driven Education Management**

A full-stack university administration portal built with **React + TypeScript + Tailwind CSS**, **FastAPI**, **PostgreSQL + pgvector**, **SQLAlchemy + Alembic**, and **local Ollama** inference. Zero paid APIs or cloud AI subscriptions are required.

---

## Architecture & Workflow

```
Faculty uploads PDF/DOCX MOM
  → Backend validates file (extension, size, magic bytes, SHA-256 duplicate check)
  → Document text extracted in true reading order (tables + headings + bullets / page markers)
  → Multi-meeting segmentation detects individual meetings inside one consolidated document
  → Each meeting (chunked if long) is sent to local Ollama (/api/chat, format: json)
  → JSON validated via Pydantic (no hallucinated missing fields; suggestions ≠ approvals)
  → Faculty reviews & edits in split-screen Verification Page
  → Verify & Save persists records to PostgreSQL and indexes chunks for RAG
  → Issues & Action Items are tracked with owners, priorities, and overdue flags
  → Faculty creates & submits Proposal linked to an Issue and supporting MOM
  → HOD Reviews (Approve / Request Changes / Reject; remarks required for reject/revise)
  → Approved Proposal converts into ONE official Policy record (duplicate-safe)
  → Chronological Decision History is maintained and searchable
```

> **Governance Guarantee:** AI never makes final approval decisions and **never** auto-creates approved policies from extracted MOM text. Only an authenticated **Head of Department (HOD)** can approve proposals (`403 Forbidden` enforced in the backend for faculty).

---

## Project Structure

```
adss-edu/
├── backend/
│   ├── app/
│   │   ├── main.py                    # FastAPI app, CORS, startup seed check
│   │   ├── config.py                  # Pydantic Settings (.env driven)
│   │   ├── database.py                # SQLAlchemy 2.0 + pgvector detection
│   │   ├── security.py                # bcrypt password hashing, JWT, RBAC deps
│   │   ├── models.py                  # 14 normalized relational tables
│   │   ├── schemas.py                 # Pydantic request/response/extraction schemas
│   │   ├── routers/                   # auth, dashboard, moms, meetings, threads, issues,
│   │   │                              # proposals, policies, action_items, assistant, analytics
│   │   ├── services/
│   │   │   ├── storage_service.py     # Upload validation & SHA-256 dedupe
│   │   │   ├── document_parser.py     # PDF & DOCX reading-order text extraction
│   │   │   ├── meeting_segmenter.py   # Multi-meeting splitter & long-doc chunker
│   │   │   ├── ollama_client.py       # Backend-only Ollama HTTP client & health check
│   │   │   ├── extraction_service.py  # Extraction pipeline, validation & manual fallback
│   │   │   ├── rag_service.py         # pgvector cosine RAG + grounded citations
│   │   │   └── code_gen.py            # Sequential ISS/PROP/POL/THR codes
│   │   └── seeds/
│   │       ├── sample_mom_generator.py # Generates realistic 3-meeting Sample-MoMs.docx
│   │       └── seed.py                # Idempotent demo data seeder
│   ├── alembic/                       # Database migrations (conditional pgvector HNSW)
│   ├── tests/                         # Automated pytest suite
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/client.ts              # Configurable VITE_API_BASE_URL REST client
│   │   ├── context/                   # AuthContext & ToastContext
│   │   ├── components/                # Compact collapsible navy AppShell & UI primitives
│   │   ├── pages/                     # Login, Faculty/HOD Dashboards, MOM Management,
│   │   │                              # Split-Screen Verification, Threads, Issues,
│   │   │                              # Proposals, HOD Review, Policies & History,
│   │   │                              # Action Items, AI Assistant, Analytics
│   │   └── types/
│   └── .env.example
├── sample_data/Sample-MoMs.docx       # Multi-meeting test document
├── scripts/                           # PowerShell startup scripts
└── docker-compose.pgvector.yml        # Optional local PostgreSQL + pgvector container
```

---

## 1. Prerequisites

- **Python 3.11+** (tested with 3.12.4)
- **Node.js 20+** (tested with 24.16.0)
- **PostgreSQL 15–18** with **pgvector** extension recommended
- **Ollama** installed locally for AI extraction and RAG generation

---

## 2. Standard PostgreSQL Setup (No pgvector Required)

The application uses standard PostgreSQL and stores `nomic-embed-text` embeddings in a `JSON` column (`document_embeddings.embedding_json`), performing similarity search with pure-Python cosine similarity. No `pgvector` extension, Docker, or C++ build tools are required.

1. Ensure PostgreSQL is running and create the database:
   ```sql
   CREATE DATABASE adss_edu;
   ```
2. Set `DATABASE_URL` in `backend/.env`:
   ```env
   DATABASE_URL=postgresql+psycopg://postgres:YOUR_POSTGRES_PASSWORD@localhost:5432/adss_edu
   ```
3. Run migrations (non-destructive; safe on existing databases):
   ```powershell
   cd backend
   .\.venv\Scripts\alembic upgrade head
   ```

*(An optional `docker-compose.pgvector.yml` file remains in the repository solely for reference.)*

---

## 3. Ollama Installation & Model Download

1. Download and install Ollama from https://ollama.com/download
2. Pull a strong local structured-extraction model and embedding model:
   ```powershell
   ollama pull qwen2.5:7b-instruct
   ollama pull nomic-embed-text
   ```
   *(On machines with less RAM, you can use `qwen2.5:3b-instruct` or `llama3.2:3b` by updating `OLLAMA_MODEL` in `backend/.env`.)*
3. Confirm Ollama is running locally at `http://localhost:11434`.

> **Graceful Offline Mode:** If Ollama is unavailable when a user uploads a MOM, the document is **preserved**, multi-meeting boundaries are still segmented, and the Verification Page opens in **Manual Entry** mode with a **Retry Extraction** button.

---

## 4. Backend Setup & Run

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
# Edit backend/.env with your PostgreSQL DATABASE_URL and a strong random SECRET_KEY

# Run database migrations
.\.venv\Scripts\alembic upgrade head

# Start the FastAPI server (auto-seeds demo data on first run if AUTO_SEED_DEMO=true)
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`

---

## 5. Frontend Setup & Run

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open `http://localhost:5173`.

---

## 6. Demo Accounts (Local Testing)

Seeded automatically on first start when `AUTO_SEED_DEMO=true` (set to `false` in production):

| Role | Name | Email | Password |
|---|---|---|---|
| **Faculty** | Dr. Priya Nair | `faculty@university.edu` | `Faculty@123` |
| **Faculty (LMS Lead)** | Prof. Anita Rao | `anita.rao@university.edu` | `Faculty@123` |
| **HOD** | Dr. Rajesh Menon | `hod@university.edu` | `Hod@12345` |

---

## 7. Running Automated Tests

The test suite uses an isolated temporary SQLite database and validates multi-meeting extraction (`Sample-MoMs.docx`), chunking, malformed/unavailable Ollama fallback, invalid file & duplicate upload rejection, RBAC enforcement, proposal revision & duplicate-safe policy approval, decision history, and grounded RAG citations/refusals:

```powershell
cd backend
.\.venv\Scripts\python -m pytest -v
```

*(Optionally, regenerate `sample_data/Sample-MoMs.docx` with `.\.venv\Scripts\python -m app.seeds.sample_mom_generator`.)*

---

## 8. Shared Team Access & Demonstration

For low-cost team demos while running the AI model on your host machine:

1. Keep **PostgreSQL**, **Ollama**, and **FastAPI** running on the host machine (the host machine must stay online during shared access).
2. **Never** expose PostgreSQL (`5432`) or Ollama (`11434`) to the internet. Only expose the authenticated FastAPI backend (`8000`).
3. Create an HTTPS tunnel to port `8000` (e.g., Cloudflare Tunnel: `cloudflared tunnel --url http://127.0.0.1:8000`).
4. Set `CORS_ORIGINS` in `backend/.env` to your frontend URL (e.g., `https://your-adss-demo.pages.dev`).
5. Set `VITE_API_BASE_URL` in `frontend/.env` (or your static host's build env vars) to the tunnel HTTPS URL — **no `localhost` is hardcoded in the frontend build**.
6. Deploy the static `frontend/dist` bundle (built with `npm run build`) to any free static host (e.g., Cloudflare Pages, Netlify, Vercel) or serve it internally.
7. Set `AUTO_SEED_DEMO=false` and replace demo passwords & `SECRET_KEY` before exposing publicly.

---

## Security & Governance Notes

- All AI calls go exclusively through authenticated FastAPI endpoints; Ollama is never exposed to browsers.
- File uploads validate extension, max size (`MAX_UPLOAD_MB`), PDF/DOCX magic bytes, and SHA-256 content hashes to prevent duplicates.
- Passwords are salted and hashed with `bcrypt`. JWT tokens protect all endpoints except `/api/auth/login`, `/api/auth/demo-accounts` (when enabled), and `/api/health`.
- HOD-only routes enforce `require_hod` on the server (`403 Forbidden` for faculty).
- `policies.proposal_id` carries a `UNIQUE` database constraint guaranteeing approved proposals never create duplicate policy records.

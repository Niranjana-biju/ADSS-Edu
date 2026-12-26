from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import Base, SessionLocal, engine
import app.models  # noqa: F401
from app.routers import (
    action_items,
    analytics,
    assistant,
    auth,
    dashboard,
    issues,
    meetings,
    moms,
    notes,
    policies,
    proposals,
    threads,
)
from app.seeds.seed import seed_database
from app.services.rag_service import reindex_all_verified

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure tables exist cleanly on startup (Alembic migrations also provided in backend/alembic)
    Base.metadata.create_all(bind=engine)

    if settings.auto_seed_demo:
        db = SessionLocal()
        try:
            seed_database(db, run_rag_index=False)
            from app.models import DocumentEmbedding
            if db.query(DocumentEmbedding).count() == 0:
                await reindex_all_verified(db)
        except Exception as exc:
            logger.exception("Startup seed check encountered an issue: %s", exc)
        finally:
            db.close()

    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "REST API for the Administrative Decision Support System for AI-Driven Education Management. "
        "All AI inference is routed through the backend to a local Ollama instance."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count"],
)

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(moms.router)
app.include_router(meetings.router)
app.include_router(threads.router)
app.include_router(issues.router)
app.include_router(action_items.router)
app.include_router(proposals.router)
app.include_router(policies.router)
app.include_router(notes.router)
app.include_router(assistant.router)
app.include_router(analytics.router)


@app.get("/api/health", tags=["Health"])
def health_check():
    return {
        "status": "ok",
        "app": settings.app_name,
        "rag_backend": "postgresql_json_cosine",
        "pgvector_enabled": False,
    }


@app.get("/api/health/readiness", tags=["Health"])
async def presentation_readiness_check():
    """Diagnostic readiness check before a live demo/presentation (exposes no secrets)."""
    from sqlalchemy import text
    from app.services.ollama_client import OllamaClient
    from app.services.system_memory import get_memory_info

    # 1. PostgreSQL check
    db_ok = False
    db_msg = "Database unavailable"
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
        db_msg = "Connected"
    except Exception as exc:
        logger.error("Readiness DB check failed: %s", exc)
        db_msg = "Database connection failed"
    finally:
        db.close()

    # 2. Ollama & models check
    ollama_client = OllamaClient()
    oll = await ollama_client.check_status(force=True)
    primary_ok = bool(oll.get("model_installed"))
    fallback_ok = bool(oll.get("fallback_model_installed"))
    embed_ok = bool(oll.get("embed_model_installed"))

    # 3. System RAM check
    mem = get_memory_info()
    free_gb = mem.get("free_gb")
    mem_warning = None
    if mem.get("measurable") and free_gb is not None and free_gb < settings.ollama_min_free_ram_gb:
        mem_warning = (
            f"Low free RAM ({free_gb:.2f} GB free). Close heavy apps before running extraction "
            f"so '{settings.ollama_model}' has sufficient headroom."
        )
    elif mem.get("measurable") and free_gb is not None and free_gb < 1.2:
        mem_warning = (
            f"Moderate free RAM ({free_gb:.2f} GB free). Extraction will unload unused models "
            f"and fall back to '{settings.ollama_fallback_model}' if needed."
        )

    # 4. Extraction queue state
    queue_state = moms.get_extraction_queue_state()
    extraction_ready = db_ok and bool(oll.get("available")) and (primary_ok or fallback_ok)

    if db_ok and oll.get("available") and primary_ok and embed_ok and not mem_warning:
        overall = "ready"
    elif extraction_ready:
        overall = "degraded"
    else:
        overall = "not_ready"

    return {
        "status": overall,
        "database": {"ok": db_ok, "message": db_msg},
        "ollama": {
            "available": bool(oll.get("available")),
            "base_url": oll.get("base_url"),
            "loaded_models": oll.get("loaded_models", []),
            "message": oll.get("message"),
        },
        "models": {
            "primary": {"name": settings.ollama_model, "installed": primary_ok},
            "fallback": {"name": settings.ollama_fallback_model, "installed": fallback_ok},
            "embedding": {"name": settings.ollama_embed_model, "installed": embed_ok},
        },
        "memory": {
            **mem,
            "min_recommended_free_gb": settings.ollama_min_free_ram_gb,
            "warning": mem_warning,
        },
        "extraction_service": {
            "ready": extraction_ready,
            "active_jobs": queue_state["active_jobs"],
            "queue_locked": queue_state["queue_locked"],
            "max_chunk_chars": settings.ollama_max_chunk_chars,
            "num_ctx": settings.ollama_num_ctx,
            "keep_alive": settings.ollama_keep_alive,
            "message": (
                "Ready for MOM extraction."
                if extraction_ready
                else "MOM extraction unavailable (check PostgreSQL, Ollama, and installed models)."
            ),
        },
    }

from pathlib import Path
from unittest.mock import AsyncMock, patch

from tests.conftest import auth_header
from app.services.extraction_service import extract_meetings_from_text
from app.services.ollama_client import (
    FRIENDLY_MEMORY_ERROR,
    OllamaClient,
    OllamaMemoryError,
    _is_memory_error,
)


def test_memory_error_detection_and_friendly_message():
    assert _is_memory_error("llama runner process has terminated: failed to allocate buffer")
    assert _is_memory_error("ggml_backend_cpu_buffer_type_alloc_buffer: unable to allocate CPU_REPACK")
    assert _is_memory_error("out of memory while loading model")
    assert not _is_memory_error("invalid json syntax")
    assert "available system memory is insufficient" in FRIENDLY_MEMORY_ERROR
    assert "preserved" in FRIENDLY_MEMORY_ERROR


async def test_extraction_falls_back_to_smaller_model_on_memory_error():
    calls = []

    async def fake_chat_json(self, sys_p, usr_p, model_override=None, **kwargs):
        calls.append(model_override)
        if model_override == "qwen2.5:1.5b":
            raise OllamaMemoryError(FRIENDLY_MEMORY_ERROR)
        return {
            "title": "Fallback Test Meeting",
            "meeting_date": "2027-01-08",
            "venue": "Block B",
            "decisions_taken": [{"title": "Approved Pilot", "details": "Approved.", "decision_status": "approved"}],
            "action_items": [{"task_description": "Submit draft", "owner_name": "Dr. Kavita Rao", "due_date": "2027-01-20"}],
        }

    client = OllamaClient(model="qwen2.5:1.5b", fallback_model="qwen2.5:0.5b")
    with (
        patch.object(OllamaClient, "chat_json", new=fake_chat_json),
        patch.object(OllamaClient, "release_unused_models", new=AsyncMock(return_value=[])),
    ):
        meetings, model_used, warning = await extract_meetings_from_text(
            "Meeting: Fallback Test Meeting\nDate: January 08, 2027\nVenue: Block B\nDecision: Approved Pilot.",
            ollama_client=client,
        )

    assert calls == ["qwen2.5:1.5b", "qwen2.5:0.5b"]
    assert model_used == "qwen2.5:0.5b"
    assert warning and "fallback model 'qwen2.5:0.5b'" in warning
    assert len(meetings) == 1
    assert meetings[0].title == "Fallback Test Meeting"


def test_upload_preserves_document_and_shows_friendly_error_when_both_models_oom(client, sample_mom_path: Path):
    fac_hdr = auth_header(client, "faculty@test.edu", "Faculty@123")

    with (
        patch.object(OllamaClient, "chat_json", new=AsyncMock(side_effect=OllamaMemoryError(FRIENDLY_MEMORY_ERROR))),
        patch.object(OllamaClient, "release_unused_models", new=AsyncMock(return_value=[])),
    ):
        with open(sample_mom_path, "rb") as f:
            r = client.post(
                "/api/moms/upload",
                headers=fac_hdr,
                files={"file": ("Sample-MoMs.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
    assert r.status_code == 201
    data = r.json()
    assert data["extraction_status"] == "failed"
    assert data["job_status"] == "failed"
    assert data["extraction_error"] == FRIENDLY_MEMORY_ERROR
    assert "CPU_REPACK" not in (data["extraction_error"] or "")
    # Raw document text and manual skeletons are preserved for retry/manual entry
    assert data["raw_text"] and len(data["raw_text"]) > 100
    assert len(data["extracted_meetings"]) == 3

    # Retry succeeds once memory recovers (no re-upload required!)
    with (
        patch.object(OllamaClient, "chat_json", new=AsyncMock(return_value={"title": "Recovered Meeting"})),
        patch.object(OllamaClient, "release_unused_models", new=AsyncMock(return_value=[])),
    ):
        retry = client.post(f"/api/moms/{data['id']}/retry-extraction", headers=fac_hdr)
    assert retry.status_code == 200
    assert retry.json()["extraction_status"] == "awaiting_verification"
    assert retry.json()["job_status"] == "review_required"


def test_presentation_readiness_endpoint_reports_all_checks(client):
    fake_status = {
        "available": True,
        "base_url": "http://localhost:11434",
        "configured_model": "qwen2.5:1.5b",
        "configured_fallback_model": "qwen2.5:0.5b",
        "configured_embed_model": "nomic-embed-text",
        "model_installed": True,
        "fallback_model_installed": True,
        "embed_model_installed": True,
        "available_models": ["qwen2.5:1.5b", "qwen2.5:0.5b", "nomic-embed-text"],
        "loaded_models": [],
        "message": "Ollama is online.",
    }
    with patch.object(OllamaClient, "check_status", new=AsyncMock(return_value=fake_status)):
        r = client.get("/api/health/readiness")
    assert r.status_code == 200
    d = r.json()
    assert d["database"]["ok"] is True
    assert d["ollama"]["available"] is True
    assert d["models"]["primary"]["installed"] is True
    assert d["models"]["fallback"]["installed"] is True
    assert d["models"]["embedding"]["installed"] is True
    assert "measurable" in d["memory"]
    assert d["extraction_service"]["ready"] is True
    # Ensure no secrets leaked
    raw = r.text.lower()
    assert "password" not in raw and "secret_key" not in raw

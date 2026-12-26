import json
import logging
import re
import time
from typing import Any, AsyncGenerator, Dict, List, Optional
import httpx

from app.config import get_settings
from app.services.system_memory import get_memory_info

logger = logging.getLogger(__name__)

_STATUS_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_STATUS_CACHE_TTL = 30.0

FRIENDLY_MEMORY_ERROR = (
    "AI extraction could not start because the available system memory is insufficient. "
    "Your uploaded document has been preserved. You can retry extraction or complete the meeting details manually."
)

_MEMORY_ERROR_MARKERS = (
    "allocate",
    "out of memory",
    "cpu_repack",
    "failed to load model",
    "insufficient",
    "not enough memory",
    "unable to allocate",
)


class OllamaError(Exception):
    """Base error for Ollama communication failures."""


class OllamaUnavailableError(OllamaError):
    """Raised when Ollama server cannot be reached."""


class OllamaModelMissingError(OllamaError):
    """Raised when configured model is not pulled locally."""


class OllamaInvalidJSONError(OllamaError):
    """Raised when Ollama returns unparseable JSON."""


class OllamaTimeoutError(OllamaError):
    """Raised when Ollama request times out."""


class OllamaMemoryError(OllamaError):
    """Raised when Ollama cannot allocate sufficient RAM/buffers to load or run a model."""


def _is_memory_error(body_preview: str) -> bool:
    low = (body_preview or "").lower()
    return any(marker in low for marker in _MEMORY_ERROR_MARKERS)


def _model_matches(configured: str, installed_list: List[str]) -> bool:
    cfg = (configured or "").lower().strip()
    if not cfg:
        return False
    for m in installed_list:
        ml = m.lower().strip()
        if ml == cfg or (ml.split(":")[0] == cfg.split(":")[0] and (":" not in cfg or ml == cfg)):
            return True
    return False


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Parse JSON strictly, with safe recovery for markdown fences or leading/trailing prose."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        cleaned = cleaned.strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
        raise OllamaInvalidJSONError("Model returned valid JSON, but expected a JSON object.")
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        candidate = cleaned[start : end + 1]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            raise OllamaInvalidJSONError(f"Model returned malformed JSON: {exc}") from exc

    raise OllamaInvalidJSONError("Model response did not contain a valid JSON object.")


class OllamaClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        fallback_model: Optional[str] = None,
        embed_model: Optional[str] = None,
        timeout: Optional[float] = None,
        num_ctx: Optional[int] = None,
        keep_alive: Optional[str] = None,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.model = model or settings.ollama_model
        self.fallback_model = (
            fallback_model if fallback_model is not None else settings.ollama_fallback_model
        )
        self.embed_model = embed_model or settings.ollama_embed_model
        self.timeout = timeout or settings.ollama_timeout_seconds
        self.num_ctx = num_ctx or settings.ollama_num_ctx
        self.keep_alive = keep_alive or settings.ollama_keep_alive

    async def list_loaded_models(self) -> List[str]:
        """Return model names currently loaded in Ollama RAM via GET /api/ps."""
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(f"{self.base_url}/api/ps")
                if resp.status_code != 200:
                    return []
                data = resp.json()
                return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except Exception:
            return []

    async def unload_model(self, model_name: str) -> None:
        """Ask Ollama to unload a model from RAM immediately (keep_alive=0)."""
        if not model_name:
            return
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                await client.post(
                    f"{self.base_url}/api/generate",
                    json={"model": model_name, "keep_alive": 0, "prompt": ""},
                )
            logger.info("Unloaded Ollama model '%s' to free memory.", model_name)
        except Exception as exc:
            logger.debug("Could not unload Ollama model '%s': %s", model_name, exc)

    async def release_unused_models(self, keep_model: str = "") -> List[str]:
        """Unload any loaded Ollama model other than keep_model to prevent dual-model RAM spikes."""
        loaded = await self.list_loaded_models()
        unloaded: List[str] = []
        keep_l = (keep_model or "").lower().strip()
        for m in loaded:
            ml = m.lower().strip()
            if keep_l and (ml == keep_l or (":" not in keep_l and ml.split(":")[0] == keep_l)):
                continue
            await self.unload_model(m)
            unloaded.append(m)
        return unloaded

    async def _ensure_memory_room(
        self,
        target_model: str,
        min_free_gb: float = 2.0,
        allow_coexist_models: Optional[List[str]] = None,
    ) -> None:
        """Before loading target_model, unload conflicting models when free RAM is tight.

        Large models (e.g. 3B/7B) are always unloaded when switching to a different model.
        Small interactive models (qwen2.5:1.5b + nomic-embed-text) may coexist when RAM
        stays above min_free_gb to avoid repeated disk reloads on every chat question.
        """
        mem = get_memory_info()
        free_gb = mem.get("free_gb")
        loaded = await self.list_loaded_models()
        if not loaded:
            return
        keep_l = (target_model or "").lower().strip()
        coexist = {m.lower().strip() for m in (allow_coexist_models or [])}
        need_unload_tight = free_gb is None or free_gb < min_free_gb
        for m in loaded:
            ml = m.lower().strip()
            base = ml.split(":")[0]
            if keep_l and (ml == keep_l or (":" not in keep_l and base == keep_l)):
                continue
            is_small_coexist = ml in coexist or base in coexist
            if need_unload_tight or not is_small_coexist:
                await self.unload_model(m)

    async def check_status(self, force: bool = False) -> Dict[str, Any]:
        """Check whether Ollama is reachable and whether required models are installed (cached 30s)."""
        now = time.monotonic()
        if not force and _STATUS_CACHE["data"] is not None and (now - _STATUS_CACHE["ts"]) < _STATUS_CACHE_TTL:
            return _STATUS_CACHE["data"]
        url = f"{self.base_url}/api/tags"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            return {
                "available": False,
                "base_url": self.base_url,
                "configured_model": self.model,
                "configured_fallback_model": self.fallback_model,
                "configured_embed_model": self.embed_model,
                "model_installed": False,
                "fallback_model_installed": False,
                "embed_model_installed": False,
                "available_models": [],
                "loaded_models": [],
                "message": (
                    f"Ollama is not reachable at {self.base_url}. "
                    "Start Ollama locally (or check OLLAMA_BASE_URL) to enable AI extraction and RAG generation. "
                    "Manual entry and document upload remain available."
                ),
                "error": str(exc),
            }

        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        model_ok = _model_matches(self.model, models)
        fallback_ok = _model_matches(self.fallback_model, models) if self.fallback_model else False
        embed_ok = _model_matches(self.embed_model, models)
        loaded = await self.list_loaded_models()

        if model_ok and embed_ok:
            msg = f"Ollama is online with {self.model} and {self.embed_model}."
        elif model_ok and not embed_ok:
            msg = (
                f"Ollama is online, but embedding model '{self.embed_model}' is not installed. "
                f"Run: ollama pull {self.embed_model}"
            )
        else:
            msg = (
                f"Ollama is online, but extraction model '{self.model}' is not installed. "
                f"Run: ollama pull {self.model}"
            )

        result = {
            "available": True,
            "base_url": self.base_url,
            "configured_model": self.model,
            "configured_fallback_model": self.fallback_model,
            "configured_embed_model": self.embed_model,
            "model_installed": model_ok,
            "fallback_model_installed": fallback_ok,
            "embed_model_installed": embed_ok,
            "available_models": models,
            "loaded_models": loaded,
            "message": msg,
        }
        _STATUS_CACHE["ts"] = time.monotonic()
        _STATUS_CACHE["data"] = result
        return result

    async def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        model_override: Optional[str] = None,
        num_ctx: Optional[int] = None,
        num_predict: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Call Ollama /api/chat requesting strict structured JSON output with safe RAM handling."""
        target_model = model_override or self.model
        await self._ensure_memory_room(target_model, min_free_gb=2.2)

        url = f"{self.base_url}/api/chat"
        payload = {
            "model": target_model,
            "stream": False,
            "keep_alive": self.keep_alive,
            "format": "json",
            "options": {
                "temperature": 0.05,
                "num_ctx": min(num_ctx or self.num_ctx, 3072),
                "num_predict": num_predict or 1400,
                "repeat_penalty": 1.05,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(
                f"Ollama timed out after {self.timeout:.0f}s while processing with model '{target_model}'."
            ) from exc
        except httpx.ConnectError as exc:
            raise OllamaUnavailableError(
                f"Cannot connect to Ollama at {self.base_url}. Ensure Ollama is running."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"Ollama HTTP communication error: {exc}") from exc

        if resp.status_code == 404:
            raise OllamaModelMissingError(
                f"Model '{target_model}' was not found in Ollama. Run: ollama pull {target_model}"
            )
        if resp.status_code >= 400:
            body_preview = resp.text[:350]
            logger.error("Ollama chat_json error (%s) for model '%s': %s", resp.status_code, target_model, body_preview)
            if _is_memory_error(body_preview):
                raise OllamaMemoryError(FRIENDLY_MEMORY_ERROR)
            raise OllamaError(f"Ollama returned error {resp.status_code} for model '{target_model}'.")

        try:
            body = resp.json()
            content = body.get("message", {}).get("content", "")
        except Exception as exc:
            raise OllamaInvalidJSONError(f"Invalid envelope received from Ollama: {exc}") from exc

        if not content:
            raise OllamaInvalidJSONError("Ollama returned an empty message content.")

        return extract_json_object(content)

    async def chat_text(
        self,
        system_prompt: str,
        user_prompt: str,
        num_predict: Optional[int] = None,
        num_ctx: Optional[int] = None,
        model_override: Optional[str] = None,
    ) -> str:
        """Call Ollama /api/chat returning plain grounded text."""
        target_model = model_override or self.model
        # Allow small embed model to coexist with primary 1.5B chat model while RAM stays safe (>=0.55 GB free)
        await self._ensure_memory_room(
            target_model,
            min_free_gb=0.55,
            allow_coexist_models=[self.embed_model] if target_model == self.model else None,
        )

        url = f"{self.base_url}/api/chat"
        payload = {
            "model": target_model,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": 0.2 if (num_predict and num_predict > 700) else 0.1,
                "num_ctx": min(num_ctx or self.num_ctx, 3072),
                "num_predict": num_predict or 550,
                "repeat_penalty": 1.05,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, json=payload)
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(f"Ollama timed out after {self.timeout:.0f}s.") from exc
        except httpx.ConnectError as exc:
            raise OllamaUnavailableError(f"Cannot connect to Ollama at {self.base_url}.") from exc
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"Ollama HTTP error: {exc}") from exc

        if resp.status_code == 404:
            raise OllamaModelMissingError(
                f"Model '{target_model}' not found in Ollama. Run: ollama pull {target_model}"
            )
        if resp.status_code >= 400:
            body_preview = resp.text[:350]
            logger.error("Ollama chat_text error (%s) for model '%s': %s", resp.status_code, target_model, body_preview)
            if _is_memory_error(body_preview):
                raise OllamaMemoryError(FRIENDLY_MEMORY_ERROR)
            raise OllamaError(f"Ollama error {resp.status_code} for model '{target_model}'.")

        body = resp.json()
        return (body.get("message", {}).get("content", "") or "").strip()

    async def chat_text_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        num_predict: Optional[int] = None,
        num_ctx: Optional[int] = None,
        model_override: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        """Stream progressive text tokens from Ollama /api/chat."""
        target_model = model_override or self.model
        await self._ensure_memory_room(
            target_model,
            min_free_gb=0.55,
            allow_coexist_models=[self.embed_model] if target_model == self.model else None,
        )

        url = f"{self.base_url}/api/chat"
        payload = {
            "model": target_model,
            "stream": True,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": 0.2 if (num_predict and num_predict > 700) else 0.1,
                "num_ctx": min(num_ctx or self.num_ctx, 3072),
                "num_predict": num_predict or 550,
                "repeat_penalty": 1.05,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", url, json=payload) as resp:
                    if resp.status_code == 404:
                        raise OllamaModelMissingError(
                            f"Model '{target_model}' not found in Ollama. Run: ollama pull {target_model}"
                        )
                    if resp.status_code >= 400:
                        raw = await resp.aread()
                        body_preview = raw.decode("utf-8", errors="ignore")[:350]
                        logger.error("Ollama stream error (%s) for model '%s': %s", resp.status_code, target_model, body_preview)
                        if _is_memory_error(body_preview):
                            raise OllamaMemoryError(FRIENDLY_MEMORY_ERROR)
                        raise OllamaError(f"Ollama error {resp.status_code} for model '{target_model}'.")
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        tok = data.get("message", {}).get("content", "")
                        if tok:
                            yield tok
                        if data.get("done"):
                            break
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(f"Ollama timed out after {self.timeout:.0f}s.") from exc
        except httpx.ConnectError as exc:
            raise OllamaUnavailableError(f"Cannot connect to Ollama at {self.base_url}.") from exc
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"Ollama HTTP error: {exc}") from exc

    async def embed_text(self, text: str) -> Optional[List[float]]:
        """Generate embedding vector via Ollama /api/embeddings (returns None if unavailable)."""
        # Always unload large 3B/7B models; keep lightweight primary 1.5B warm if free RAM >= 0.55 GB
        await self._ensure_memory_room(
            self.embed_model,
            min_free_gb=0.55,
            allow_coexist_models=[self.model, self.fallback_model] if self.model in ("qwen2.5:1.5b", "qwen2.5:0.5b") else None,
        )
        url = f"{self.base_url}/api/embeddings"
        payload = {"model": self.embed_model, "prompt": text[:6000], "keep_alive": self.keep_alive}
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code != 200:
                    logger.debug("Ollama embedding returned %s: %s", resp.status_code, resp.text[:200])
                    return None
                data = resp.json()
                emb = data.get("embedding")
                if isinstance(emb, list) and emb and isinstance(emb[0], (int, float)):
                    return [float(x) for x in emb]
        except Exception as exc:
            logger.debug("Ollama embedding request failed: %s", exc)
        return None

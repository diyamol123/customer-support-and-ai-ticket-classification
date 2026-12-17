"""Gemini REST API client with structured JSON output and safe offline fallback.

Uses httpx directly against Google's Gemini generateContent REST endpoint so
there are zero package conflicts. When GEMINI_API_KEY is missing, rate-limited,
or unreachable, callers receive None and seamlessly use structured deterministic logic.
"""

import json
from functools import lru_cache
from typing import Any
import httpx

from app.core.config import Settings, get_settings

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_DEFAULT_GEN_FALLBACKS = ("gemini-3-flash-preview", "gemini-3.1-flash-lite")
_DEAD_GEN_MODELS: set[str] = set()


def _thinking_config_for_model(model_name: str) -> dict[str, Any] | None:
    """Minimize hidden reasoning overhead so output tokens are never starved mid-reply."""
    lowered = (model_name or "").lower()
    if "gemini-3" in lowered:
        return {"thinkingLevel": "minimal"}
    if "gemini-2.5" in lowered:
        return {"thinkingBudget": 0}
    return None


@lru_cache(maxsize=1)
def _get_pooled_gemini_http_client() -> httpx.Client:
    """Reuse one Keep-Alive HTTPS connection pool across Gemini API calls."""
    return httpx.Client(
        timeout=httpx.Timeout(5.0, connect=2.5),
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
    )


class GeminiClient:
    """Thin structured JSON client for Google Gemini API."""

    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.settings = settings or get_settings()
        self.api_key = self.settings.gemini_api_key.strip()
        self.model = self.settings.gemini_model or "gemini-2.5-flash"
        self._transport = transport

    def _post(self, url: str, payload: dict[str, Any]) -> httpx.Response:
        if self._transport is not None:
            with httpx.Client(timeout=12.0, transport=self._transport) as client:
                return client.post(url, params={"key": self.api_key}, json=payload)
        return _get_pooled_gemini_http_client().post(
            url, params={"key": self.api_key}, json=payload
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _candidate_models(self) -> list[str]:
        ordered: list[str] = []
        for m in (self.model, *_DEFAULT_GEN_FALLBACKS):
            name = (m or "").strip()
            if name and name not in ordered:
                if self._transport is None and name in _DEAD_GEN_MODELS:
                    continue
                ordered.append(name)
        return ordered or [self.model or "gemini-3-flash-preview"]

    def generate_json(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> dict[str, Any] | None:
        """Call Gemini generateContent expecting a JSON object response; return None on failure."""
        if not self.is_configured:
            return None

        for model_name in self._candidate_models():
            gen_cfg: dict[str, Any] = {
                "temperature": temperature,
                "responseMimeType": "application/json",
            }
            think_cfg = _thinking_config_for_model(model_name)
            if think_cfg is not None:
                gen_cfg["thinkingConfig"] = think_cfg
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": system_instruction}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": gen_cfg,
            }
            url = f"{GEMINI_API_BASE}/models/{model_name}:generateContent"
            try:
                resp = self._post(url, payload)
                if resp.status_code == 404:
                    if self._transport is None:
                        _DEAD_GEN_MODELS.add(model_name)
                    continue
                if resp.status_code >= 400:
                    return None
                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    return None
                parts = candidates[0].get("content", {}).get("parts") or []
                raw_text = "".join(p.get("text", "") for p in parts).strip()
                if not raw_text:
                    return None
                parsed = json.loads(raw_text)
                return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None

        return None

    def generate_text(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
        temperature: float = 0.35,
        max_output_tokens: int = 2048,
    ) -> str | None:
        """Call Gemini generateContent for natural conversational replies; return None on failure."""
        if not self.is_configured:
            return None

        contents: list[dict[str, Any]] = []
        for turn in history or []:
            text = (turn.get("text") or "").strip()
            if not text:
                continue
            role = "model" if turn.get("role") == "model" else "user"
            contents.append({"role": role, "parts": [{"text": text[:2000]}]})
        contents.append({"role": "user", "parts": [{"text": user_prompt}]})

        for model_name in self._candidate_models():
            gen_cfg: dict[str, Any] = {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            }
            think_cfg = _thinking_config_for_model(model_name)
            if think_cfg is not None:
                gen_cfg["thinkingConfig"] = think_cfg
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": system_instruction}]},
                "contents": contents,
                "generationConfig": gen_cfg,
            }
            url = f"{GEMINI_API_BASE}/models/{model_name}:generateContent"
            try:
                resp = self._post(url, payload)
                if resp.status_code == 404:
                    if self._transport is None:
                        _DEAD_GEN_MODELS.add(model_name)
                    continue
                if resp.status_code >= 400:
                    return None
                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    return None
                parts = candidates[0].get("content", {}).get("parts") or []
                raw_text = "".join(p.get("text", "") for p in parts).strip()
                finish_reason = str(candidates[0].get("finishReason") or "").upper()
                if finish_reason == "MAX_TOKENS" and raw_text and raw_text[-1] not in ".!?)`":
                    return None
                if raw_text:
                    return raw_text
            except Exception:
                return None

        return None

    def embed_text(
        self,
        text: str,
        *,
        task_type: str = "SEMANTIC_SIMILARITY",
        output_dimensionality: int = 256,
    ) -> list[float] | None:
        """Call Gemini embedContent REST endpoint and return L2-normalized floats, or None."""
        cleaned = text.strip()
        if not self.is_configured or not cleaned:
            return None

        for model_name in ("gemini-embedding-001", "text-embedding-004"):
            url = f"{GEMINI_API_BASE}/models/{model_name}:embedContent"
            payload: dict[str, Any] = {
                "model": f"models/{model_name}",
                "content": {"parts": [{"text": cleaned[:4000]}]},
                "taskType": task_type,
                "outputDimensionality": output_dimensionality,
            }
            try:
                resp = self._post(url, payload)
                if resp.status_code == 404:
                    continue
                if resp.status_code >= 400:
                    return None
                data = resp.json()
                values = data.get("embedding", {}).get("values")
                if not isinstance(values, list) or not values:
                    return None
                floats = [float(v) for v in values]
                norm = sum(v * v for v in floats) ** 0.5
                if norm <= 0.0:
                    return None
                return [round(v / norm, 6) for v in floats]
            except Exception:
                return None

        return None

    def embed_batch(
        self,
        texts: list[str],
        *,
        task_type: str = "SEMANTIC_SIMILARITY",
        output_dimensionality: int = 256,
    ) -> list[list[float] | None]:
        """Batch-embed multiple complaint texts in one batchEmbedContents request."""
        if not self.is_configured or not texts:
            return [None] * len(texts)

        for model_name in ("gemini-embedding-001", "text-embedding-004"):
            url = f"{GEMINI_API_BASE}/models/{model_name}:batchEmbedContents"
            requests_payload = [
                {
                    "model": f"models/{model_name}",
                    "content": {"parts": [{"text": (t or "").strip()[:4000] or "support inquiry"}]},
                    "taskType": task_type,
                    "outputDimensionality": output_dimensionality,
                }
                for t in texts
            ]
            try:
                resp = self._post(url, {"requests": requests_payload})
                if resp.status_code == 404:
                    continue
                if resp.status_code >= 400:
                    return [None] * len(texts)
                items = resp.json().get("embeddings") or []
                if len(items) != len(texts):
                    return [None] * len(texts)
                results: list[list[float] | None] = []
                for entry in items:
                    values = entry.get("values") if isinstance(entry, dict) else None
                    if not isinstance(values, list) or not values:
                        results.append(None)
                        continue
                    floats = [float(v) for v in values]
                    norm = sum(v * v for v in floats) ** 0.5
                    results.append(
                        [round(v / norm, 6) for v in floats] if norm > 0.0 else None
                    )
                return results
            except Exception:
                return [None] * len(texts)

        return [None] * len(texts)


def get_gemini_client() -> GeminiClient:
    """Return a GeminiClient configured from backend environment variables."""
    return GeminiClient(get_settings())

from __future__ import annotations

from dataclasses import dataclass
import json
from time import monotonic
from typing import Iterator

import httpx

from app.core.config import Settings


class OllamaServiceError(RuntimeError):
    pass


@dataclass(frozen=True)
class OllamaChatResult:
    content: str
    model: str


@dataclass(frozen=True)
class OllamaChatDelta:
    content: str
    model: str
    done: bool = False


@dataclass(frozen=True)
class OllamaReadiness:
    status: str
    base_url: str
    chat_model: str
    available_chat_models: list[str]
    embedding_model: str
    chat_num_ctx: int
    reachable: bool
    chat_model_available: bool
    embedding_model_available: bool
    error: str | None = None


class OllamaClient:
    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.ollama_base_url.rstrip("/")
        self._chat_model = settings.ollama_chat_model
        self._embedding_model = settings.ollama_embedding_model
        self._chat_num_ctx = settings.ollama_chat_num_ctx
        self._chat_num_predict = settings.ollama_chat_num_predict
        self._readiness_cache: OllamaReadiness | None = None
        self._readiness_checked_at = 0.0
        self._readiness_cache_ttl_seconds = 30.0

    @property
    def chat_model(self) -> str:
        return self._chat_model

    @property
    def embedding_model(self) -> str:
        return self._embedding_model

    def resolve_chat_model(self, model: str | None = None) -> str:
        resolved = (model or "").strip()
        return resolved or self._chat_model

    def chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> OllamaChatResult:
        payload = self._build_chat_payload(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model=model,
        )
        requested_model = self.resolve_chat_model(model)

        try:
            with httpx.Client(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
                response = client.post(f"{self._base_url}/api/chat", json=payload)
                response.raise_for_status()
        except httpx.HTTPError as error:
            raise OllamaServiceError("Unable to reach Ollama for chat generation.") from error

        data = response.json()
        message = data.get("message", {})
        content = str(message.get("content", "")).strip()

        if not content:
            raise OllamaServiceError("Ollama returned an empty response.")

        return OllamaChatResult(content=content, model=str(data.get("model", requested_model)))

    def chat_stream(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> Iterator[OllamaChatDelta]:
        payload = self._build_chat_payload(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model=model,
        )
        payload["stream"] = True
        requested_model = self.resolve_chat_model(model)

        try:
            with httpx.Client(timeout=httpx.Timeout(180.0, connect=10.0)) as client:
                with client.stream("POST", f"{self._base_url}/api/chat", json=payload) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if not line:
                            continue

                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError as error:
                            raise OllamaServiceError(
                                "Ollama returned an unreadable streamed response."
                            ) from error

                        message = data.get("message", {})
                        yield OllamaChatDelta(
                            content=str(message.get("content", "")),
                            model=str(data.get("model", requested_model)),
                            done=bool(data.get("done", False)),
                        )
        except httpx.HTTPError as error:
            raise OllamaServiceError("Unable to reach Ollama for chat generation.") from error

    def _build_chat_payload(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
    ) -> dict[str, object]:
        resolved_model = self.resolve_chat_model(model)
        payload = {
            "model": resolved_model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": {
                "num_ctx": self._chat_num_ctx,
            },
        }
        if self._chat_num_predict is not None:
            payload["options"]["num_predict"] = self._chat_num_predict
        return payload

    def readiness(self, *, force_refresh: bool = False) -> OllamaReadiness:
        if (
            not force_refresh
            and self._readiness_cache is not None
            and (monotonic() - self._readiness_checked_at) < self._readiness_cache_ttl_seconds
        ):
            return self._readiness_cache

        try:
            with httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
                response = client.get(f"{self._base_url}/api/tags")
                response.raise_for_status()
        except httpx.HTTPError:
            readiness = OllamaReadiness(
                status="degraded",
                base_url=self._base_url,
                chat_model=self._chat_model,
                available_chat_models=[],
                embedding_model=self._embedding_model,
                chat_num_ctx=self._chat_num_ctx,
                reachable=False,
                chat_model_available=False,
                embedding_model_available=False,
                error="Unable to reach Ollama.",
            )
            self._readiness_cache = readiness
            self._readiness_checked_at = monotonic()
            return readiness

        try:
            data = response.json()
        except ValueError:
            readiness = OllamaReadiness(
                status="degraded",
                base_url=self._base_url,
                chat_model=self._chat_model,
                available_chat_models=[],
                embedding_model=self._embedding_model,
                chat_num_ctx=self._chat_num_ctx,
                reachable=True,
                chat_model_available=False,
                embedding_model_available=False,
                error="Ollama returned an unreadable model list.",
            )
            self._readiness_cache = readiness
            self._readiness_checked_at = monotonic()
            return readiness

        models = data.get("models", [])
        model_names = {str(model.get("name", "")) for model in models}
        available_chat_models = sorted(name for name in model_names if name)
        chat_model_available = self._model_name_available(self._chat_model, model_names)
        embedding_model_available = self._model_name_available(
            self._embedding_model,
            model_names,
        )

        missing_reasons: list[str] = []
        if not chat_model_available:
            missing_reasons.append(f'Chat model "{self._chat_model}" is not available.')
        if not embedding_model_available:
            missing_reasons.append(
                f'Embedding model "{self._embedding_model}" is not available.'
            )

        readiness = OllamaReadiness(
            status="ok" if chat_model_available and embedding_model_available else "degraded",
            base_url=self._base_url,
            chat_model=self._chat_model,
            available_chat_models=available_chat_models,
            embedding_model=self._embedding_model,
            chat_num_ctx=self._chat_num_ctx,
            reachable=True,
            chat_model_available=chat_model_available,
            embedding_model_available=embedding_model_available,
            error=" ".join(missing_reasons) or None,
        )
        self._readiness_cache = readiness
        self._readiness_checked_at = monotonic()
        return readiness

    def _model_name_available(
        self,
        configured_model: str,
        available_models: set[str],
    ) -> bool:
        if configured_model in available_models:
            return True

        configured_without_latest = self._strip_latest_tag(configured_model)
        for available_model in available_models:
            if self._strip_latest_tag(available_model) == configured_without_latest:
                return True

        return False

    def _strip_latest_tag(self, model_name: str) -> str:
        return model_name[:-7] if model_name.endswith(":latest") else model_name

    def embedding_model_available(self) -> bool:
        return self.readiness().embedding_model_available

    def embed_text(self, text: str) -> list[float]:
        if not self.embedding_model_available():
            raise OllamaServiceError(
                f'Embedding model "{self._embedding_model}" is not available in Ollama.'
            )

        embeddings = self._embed_inputs_without_check(text)
        if not embeddings:
            raise OllamaServiceError("Ollama returned an empty embedding response.")

        return embeddings[0]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        if not self.embedding_model_available():
            raise OllamaServiceError(
                f'Embedding model "{self._embedding_model}" is not available in Ollama.'
            )

        return self._embed_inputs_without_check(texts)

    def _embed_inputs_without_check(self, inputs: str | list[str]) -> list[list[float]]:
        payload = {
            "model": self._embedding_model,
            "input": inputs,
        }

        try:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
                response = client.post(f"{self._base_url}/api/embed", json=payload)
                response.raise_for_status()
        except httpx.HTTPError as error:
            raise OllamaServiceError("Unable to reach Ollama for embeddings.") from error

        data = response.json()
        embeddings = data.get("embeddings", [])
        if not embeddings:
            raise OllamaServiceError("Ollama returned an empty embedding response.")

        return [[float(value) for value in embedding] for embedding in embeddings]

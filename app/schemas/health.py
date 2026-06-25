from typing import Literal

from pydantic import BaseModel


HealthStatus = Literal["ok", "degraded"]


class DatabaseHealthResponse(BaseModel):
    status: Literal["ok"]
    engine: Literal["duckdb"]
    version: str
    path: str
    table_count: int


class OllamaHealthResponse(BaseModel):
    status: HealthStatus
    base_url: str
    chat_model: str
    available_chat_models: list[str]
    embedding_model: str
    chat_num_ctx: int
    reachable: bool
    chat_model_available: bool
    embedding_model_available: bool
    error: str | None = None


class HealthCheckResponse(BaseModel):
    status: HealthStatus
    service: str
    version: str
    environment: str
    database: DatabaseHealthResponse
    ollama: OllamaHealthResponse

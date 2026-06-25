from fastapi import APIRouter, Response, status

from app.core.config import settings
from app.deps import DatabaseDep, OllamaClientDep
from app.schemas.health import HealthCheckResponse

router = APIRouter(tags=["health"])


@router.get("/health_check", response_model=HealthCheckResponse)
def health_check(
    database: DatabaseDep,
    ollama_client: OllamaClientDep,
    response: Response,
) -> HealthCheckResponse:
    ollama = ollama_client.readiness()
    overall_status = "ok" if ollama.status == "ok" else "degraded"
    if overall_status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthCheckResponse(
        status=overall_status,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database=database.health(),
        ollama=ollama.__dict__,
    )

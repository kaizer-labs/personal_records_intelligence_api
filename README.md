# Personal Records Intelligence API

FastAPI backend for the Personal Records Intelligence MVP: a local-first service
for indexing personal records and asking source-grounded questions over them.

## Demo

Lightweight product preview:

![Personal Records Intelligence demo](docs/assets/demo/personal_records_intelligence_demo_light.gif)

## Current Status

This service is an MVP backend for a single-user, single-machine local app. It
is useful today for browser-uploaded records, local text extraction, DuckDB
indexing, optional Ollama embeddings, and source-backed chat answers.

Implemented today:

- health and dependency configuration metadata
- browser-uploaded folder and file ingestion
- local example-document ingestion
- text extraction for PDF, TXT, Markdown, CSV, and JSON files
- local artifact storage under `data/`
- DuckDB persistence for folders, documents, chunks, embeddings, conversations,
  and chat messages
- grounded chat responses with source excerpts
- streaming chat responses as newline-delimited JSON events
- folder, document, and conversation listing/deletion helpers for the UI

Not implemented yet:

- multi-user accounts, sync, or hosted deployment support
- OCR for scanned or image-only documents
- normalized facts, deterministic calculators, or persisted calculation traces
- background ingestion jobs with durable progress state
- production-grade readiness, monitoring, or audit trails

The architecture docs describe both the current MVP and the target system. Treat
facts, validators, calculators, and query traces as roadmap direction unless the
code or API contract says otherwise.

## What This Repo Runs

- FastAPI backend on `http://localhost:8000`
- DuckDB as embedded local storage
- Ollama integration for local chat and embeddings
- Poetry-managed local Python environment

## Prerequisites

Before starting local development, make sure:

- Python `3.11`
- Poetry
- Ollama is installed and running on the Mac host
- the required models are available in Ollama

Check models:

```bash
ollama list
```

If needed, pull them:

```bash
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
```

## Local Model Defaults

- chat model: `qwen2.5:7b`
- embedding model: `nomic-embed-text`
- Ollama base URL from Docker: `http://host.docker.internal:11434`
- recommended chat context on this Mac: `4096`

## Local Development

From inside this repo:

```bash
cd /Users/kaizer/Desktop/personal_records_intelligence/personal_records_intelligence_api
poetry install
poetry run uvicorn app.main:app --reload
```

Poetry is configured to create the virtual environment inside this repo at `.venv/`.

### Open The Backend

- API docs: `http://localhost:8000/docs`
- API health check: `http://localhost:8000/health_check`

### Run Tests

```bash
poetry run pytest -q
```

## Docker Option

If you want to run only the backend container:

```bash
cd /Users/kaizer/Desktop/personal_records_intelligence/personal_records_intelligence_api
docker compose up --build api
```

### Verify The Backend

The health check should report:

- `status: ok`
- DuckDB path under `/app/data/duckdb/app.duckdb`
- Ollama chat model `qwen2.5:7b`
- Ollama embedding model `nomic-embed-text`

## Local Data And Privacy

- Indexed files and DuckDB data live under `data/`
- `data/` is gitignored and should remain local-only
- The `examples/` folder is for local demo/sample documents and is also ignored by git, except for `examples/README.md`

To reset local indexed data, stop the API container and clear `data/`.

## What Exists Today

- `GET /health_check` for service, DuckDB, and Ollama configuration metadata
- document ingestion from browser uploads and local example files
- local chat over indexed records, with conversation persistence
- source excerpts returned with chat answers
- DuckDB startup initialization and local artifact storage
- optional embedding storage when Ollama embedding calls succeed
- OpenAPI docs at `/docs`
- local Python development through Poetry
- AI-friendly repository markdown files for onboarding and safe iteration

## Key Endpoints

- `GET /health_check`
- `GET /docs`
- `POST /api/library/examples/sync`
- `POST /api/library/folders/upload`
- `GET /api/library/folders`
- `DELETE /api/library/folders/{folder_name}`
- `DELETE /api/library/documents/{document_id}`
- `GET /api/library/documents/{document_id}/file`
- `GET /api/chat/conversations`
- `GET /api/chat/conversations/{conversation_id}`
- `DELETE /api/chat/conversations/{conversation_id}`
- `POST /api/chat/answers`
- `POST /api/chat/answers/stream`

## Docs

- `AGENTS.md`
- `docs/architecture.md`
- `docs/low-level-architecture.md`
- `docs/duckdb-setup.md`
- `docs/docker-setup.md`
- `docs/api-contract.md`
- `docs/development-workflow.md`

## Project Layout

- `AGENTS.md`: fast contributor and AI-assistant onboarding guide
- `app/main.py`: FastAPI app factory and startup wiring
- `app/api/v1/endpoints/health.py`: health check endpoint
- `app/api/v1/endpoints/library.py`: document and folder ingestion routes
- `app/api/v1/endpoints/chat.py`: chat and streaming routes
- `app/core/config.py`: environment-driven settings
- `app/deps.py`: shared dependency helpers for routes
- `app/db/connection.py`: DuckDB connection and bootstrap logic
- `app/repositories/`: SQL-backed persistence layer
- `app/services/library.py`: library ingestion and file management
- `app/services/chat.py`: retrieval and answer orchestration
- `app/services/ollama.py`: local model client
- `Dockerfile`: API image definition
- `docker-compose.yml`: optional containerized backend startup
- `pyproject.toml`: Poetry project definition
- `poetry.toml`: Poetry local environment settings
- `skills.md`: AI development guide for this repo

## Next Suggested Backend Steps

1. Make health checks reflect dependency readiness, not only configuration.
2. Make embedding failures visible in ingestion status and tests.
3. Add background ingestion job state so larger uploads do not block requests.
4. Improve structured extraction for financial and admin records.
5. Add OCR support for scanned PDFs and image-heavy files.
6. Add stronger evaluation, citation confidence, and audit-trace workflows.

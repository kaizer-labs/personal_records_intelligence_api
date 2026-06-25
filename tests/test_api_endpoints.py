from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main as app_main
from app.api.router import api_router
from app.core.config import Settings
from app.schemas.chat import (
    ChatConversationDetailResponse,
    ChatConversationListResponse,
    ChatConversationSummary,
    ChatMessage,
    ChatResponse,
    ChatSource,
)
from app.schemas.health import DatabaseHealthResponse
from app.schemas.library import (
    DocumentSummary,
    FolderListResponse,
    FolderSummary,
    FolderSyncResponse,
    ProcessedFileResult,
)
from app.schemas.bookmarks import (
    BookmarkImportRunResponse,
    BookmarkImportPreviewResponse,
    BookmarkPreviewFolder,
    BookmarkPreviewItem,
)
from app.services.library import IngestFile, StoredDocumentFile
from app.services.ollama import OllamaReadiness, OllamaServiceError


class FakeDatabase:
    def health(self) -> DatabaseHealthResponse:
        return DatabaseHealthResponse(
            status="ok",
            engine="duckdb",
            version="test-version",
            path="/tmp/test.duckdb",
            table_count=7,
        )


class FakeOllamaClient:
    def __init__(self, *, status: str = "ok") -> None:
        self._status = status

    def readiness(self) -> OllamaReadiness:
        return OllamaReadiness(
            status=self._status,
            base_url="http://127.0.0.1:11434",
            chat_model="chat-model",
            available_chat_models=["chat-model", "ministral-3:8b"],
            embedding_model="embed-model",
            chat_num_ctx=4096,
            reachable=self._status == "ok",
            chat_model_available=self._status == "ok",
            embedding_model_available=self._status == "ok",
            error=None if self._status == "ok" else "Unable to reach Ollama.",
        )


class FakeLibraryService:
    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path
        self.upload_batches: list[list[IngestFile]] = []
        self.deleted_documents: list[str] = []
        self.cleared_folders: list[str] = []

    def list_folders(self) -> FolderListResponse:
        return FolderListResponse(
            folders=[
                FolderSummary(
                    name="Finance",
                    origin="browser_upload",
                    updated_at="2026-04-12T10:00:00",
                    document_count=1,
                    chunk_count=3,
                    documents=[
                        DocumentSummary(
                            id="doc-1",
                            filename="statement.txt",
                            relative_path="statement.txt",
                            media_type="text/plain",
                            char_count=42,
                            chunk_count=3,
                            updated_at="2026-04-12T10:00:00",
                        )
                    ],
                )
            ]
        )

    def sync_example_files(self) -> FolderSyncResponse:
        return FolderSyncResponse(
            folders=self.list_folders().folders,
            processed_files=[
                ProcessedFileResult(
                    folder_name="Examples",
                    relative_path="example.txt",
                    filename="example.txt",
                    status="ingested",
                    document_id="doc-1",
                    char_count=12,
                    chunk_count=1,
                )
            ],
        )

    def sync_browser_uploads(self, files: list[IngestFile]) -> FolderSyncResponse:
        self.upload_batches.append(files)
        return FolderSyncResponse(
            folders=self.list_folders().folders,
            processed_files=[
                ProcessedFileResult(
                    folder_name="Finance",
                    relative_path=file.relative_path,
                    filename=file.filename,
                    status="ingested",
                    document_id=f"doc-{index}",
                    char_count=len(file.data),
                    chunk_count=1,
                )
                for index, file in enumerate(files, start=1)
            ],
        )

    def remove_document(self, document_id: str) -> FolderListResponse:
        self.deleted_documents.append(document_id)
        return self.list_folders()

    def get_document_file(self, document_id: str) -> StoredDocumentFile | None:
        if document_id == "missing":
            return None
        return StoredDocumentFile(
            document_id=document_id,
            filename="statement.txt",
            media_type="text/plain",
            storage_path=self.file_path,
        )

    def clear_folder(self, folder_name: str) -> FolderListResponse:
        self.cleared_folders.append(folder_name)
        return FolderListResponse(folders=[])


class FakeChatService:
    def __init__(self) -> None:
        self.deleted_conversations: list[str] = []
        self.answer_calls: list[tuple[str, list[str], str | None, str | None]] = []
        self.stream_calls: list[tuple[str, list[str], str | None, str | None]] = []

    def list_conversations(self) -> ChatConversationListResponse:
        return ChatConversationListResponse(
            conversations=[
                ChatConversationSummary(
                    id="conv-1",
                    title="Subscription review",
                    folder_names=["Finance"],
                    updated_at="2026-04-12T10:00:00",
                    message_count=2,
                    preview="The gym renews on January 15.",
                )
            ]
        )

    def get_conversation(self, conversation_id: str) -> ChatConversationDetailResponse | None:
        if conversation_id == "missing":
            return None
        return ChatConversationDetailResponse(
            conversation=self.list_conversations().conversations[0],
            messages=[
                ChatMessage(
                    id="msg-1",
                    role="assistant",
                    content="The gym renews on January 15.",
                    sources=[
                        ChatSource(
                            document_id="doc-1",
                            folder_name="Finance",
                            document_name="gym.pdf",
                            relative_path="gym.pdf",
                            excerpt="Renewal date January 15.",
                            score=4.8,
                        )
                    ],
                    created_at="2026-04-12T10:00:01",
                )
            ],
        )

    def delete_conversation(self, conversation_id: str) -> ChatConversationListResponse:
        self.deleted_conversations.append(conversation_id)
        return self.list_conversations()

    def answer_question(
        self,
        *,
        question: str,
        folder_names: list[str],
        conversation_id: str | None = None,
        model: str | None = None,
    ) -> ChatResponse:
        self.answer_calls.append((question, folder_names, conversation_id, model))
        if question == "fail":
            raise OllamaServiceError("Ollama unavailable")
        return ChatResponse(
            conversation_id=conversation_id or "conv-1",
            conversation_title="Subscription review",
            answer=f"Answer for {question}",
            model="chat-model",
            selected_folders=folder_names,
            sources=[],
        )

    def stream_answer_question(
        self,
        *,
        question: str,
        folder_names: list[str],
        conversation_id: str | None = None,
        model: str | None = None,
    ):
        self.stream_calls.append((question, folder_names, conversation_id, model))
        yield '{"type":"start","conversation_id":"conv-1"}\n'
        yield f'{{"type":"delta","delta":"{question}"}}\n'
        yield '{"type":"final","answer":"done"}\n'


class FakeBookmarkService:
    def __init__(self) -> None:
        self.created_runs: list[tuple[str | None, list[list[str]]]] = []
        self.executed_batches: list[int] = []
        self.run = BookmarkImportRunResponse(
            import_run_id="import-run-1",
            source_filename="bookmarks.html",
            total_bookmark_count=3,
            selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
            status="queued",
            warning_count=0,
            queued_count=2,
            indexed_count=0,
            failed_count=0,
            items=[
                {
                    "import_item_id": "item-1",
                    "source_id": "source-1",
                    "title": "Coinbase System Design Interview: The Complete Guide",
                    "original_url": "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                    "normalized_url": "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                    "folder_path": ["Bookmarks Bar", "System Design References"],
                    "status": "queued",
                    "warning": None,
                    "final_url": None,
                    "content_type": None,
                    "snapshot_id": None,
                },
                {
                    "import_item_id": "item-2",
                    "source_id": "source-2",
                    "title": "Caching for System Design Interviews | Hello Interview System Design in a Hurry",
                    "original_url": "https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                    "normalized_url": "https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                    "folder_path": ["Bookmarks Bar", "System Design References"],
                    "status": "queued",
                    "warning": None,
                    "final_url": None,
                    "content_type": None,
                    "snapshot_id": None,
                },
            ],
        )

    def preview_import(
        self,
        *,
        html_bytes: bytes,
        source_filename: str | None,
        max_bookmarks: int,
    ) -> BookmarkImportPreviewResponse:
        del html_bytes
        return BookmarkImportPreviewResponse(
            source_filename=source_filename,
            total_bookmark_count=3,
            preview_count=min(max_bookmarks, 2),
            truncated=max_bookmarks < 3,
            folders=[
                BookmarkPreviewFolder(
                    name="Bookmarks Bar",
                    path=["Bookmarks Bar"],
                    depth=1,
                    bookmark_count=2,
                ),
                BookmarkPreviewFolder(
                    name="System Design References",
                    path=["Bookmarks Bar", "System Design References"],
                    depth=2,
                    bookmark_count=2,
                ),
            ],
            bookmarks=[
                BookmarkPreviewItem(
                    title="Coinbase System Design Interview: The Complete Guide",
                    url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                    folder_path=["Bookmarks Bar", "System Design References"],
                    add_date="1770401738",
                ),
                BookmarkPreviewItem(
                    title="Caching for System Design Interviews | Hello Interview System Design in a Hurry",
                    url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                    folder_path=["Bookmarks Bar", "System Design References"],
                    add_date="1770402018",
                ),
            ][:max_bookmarks],
        )

    def create_import_run(
        self,
        *,
        html_bytes: bytes,
        source_filename: str | None,
        selected_folder_paths: list[list[str]],
    ) -> BookmarkImportRunResponse:
        del html_bytes
        self.created_runs.append((source_filename, selected_folder_paths))
        self.run = BookmarkImportRunResponse(
            import_run_id=self.run.import_run_id,
            source_filename=source_filename,
            total_bookmark_count=3,
            selected_folder_paths=selected_folder_paths,
            status="queued",
            warning_count=0,
            queued_count=2,
            indexed_count=0,
            failed_count=0,
            items=[
                {
                    "import_item_id": "item-1",
                    "source_id": "source-1",
                    "title": "Coinbase System Design Interview: The Complete Guide",
                    "original_url": "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                    "normalized_url": "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                    "folder_path": ["Bookmarks Bar", "System Design References"],
                    "status": "queued",
                    "warning": None,
                    "final_url": None,
                    "content_type": None,
                    "snapshot_id": None,
                },
                {
                    "import_item_id": "item-2",
                    "source_id": "source-2",
                    "title": "Caching for System Design Interviews | Hello Interview System Design in a Hurry",
                    "original_url": "https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                    "normalized_url": "https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                    "folder_path": ["Bookmarks Bar", "System Design References"],
                    "status": "queued",
                    "warning": None,
                    "final_url": None,
                    "content_type": None,
                    "snapshot_id": None,
                },
            ],
        )
        return self.run

    def get_import_run(self, import_run_id: str) -> BookmarkImportRunResponse | None:
        if import_run_id == "missing":
            return None
        return self.run.model_copy(
            update={"import_run_id": import_run_id},
        )

    def execute_import_run(
        self,
        import_run_id: str,
        *,
        batch_size: int = 25,
    ) -> BookmarkImportRunResponse | None:
        if import_run_id == "missing":
            return None
        self.executed_batches.append(batch_size)
        self.run = self.run.model_copy(
            update={
                "import_run_id": import_run_id,
                "status": "completed",
                "queued_count": 0,
                "indexed_count": len(self.run.items),
                "failed_count": 0,
                "items": [
                    item.model_copy(
                        update={
                            "status": "indexed",
                            "final_url": item.original_url,
                            "content_type": "text/html",
                            "snapshot_id": f"snapshot-{index + 1}",
                        }
                    )
                    for index, item in enumerate(self.run.items)
                ],
            }
        )
        return self.run


class RejectingBookmarkService:
    def preview_import(
        self,
        *,
        html_bytes: bytes,
        source_filename: str | None,
        max_bookmarks: int,
    ) -> BookmarkImportPreviewResponse:
        del html_bytes
        del source_filename
        del max_bookmarks
        raise ValueError("No bookmarks were found in the uploaded bookmark HTML file.")


def build_test_app(
    file_path: Path,
    *,
    bookmark_service: object | None = None,
) -> FastAPI:
    app = FastAPI()
    app.state.db = FakeDatabase()
    app.state.ollama_client = FakeOllamaClient()
    app.state.library_service = FakeLibraryService(file_path)
    app.state.chat_service = FakeChatService()
    app.state.bookmark_service = bookmark_service or FakeBookmarkService()
    app.include_router(api_router)
    return app


def test_api_endpoints_use_app_state_services(tmp_path: Path) -> None:
    file_path = tmp_path / "statement.txt"
    file_path.write_text("stored text", encoding="utf-8")

    app = build_test_app(file_path)
    with TestClient(app) as client:
        folders_response = client.get("/api/library/folders")
        assert folders_response.status_code == 200
        assert folders_response.json()["folders"][0]["name"] == "Finance"

        health_response = client.get("/health_check")
        assert health_response.status_code == 200
        assert health_response.json()["ollama"]["status"] == "ok"
        assert health_response.json()["ollama"]["available_chat_models"] == [
            "chat-model",
            "ministral-3:8b",
        ]

        examples_response = client.post("/api/library/examples/sync")
        assert examples_response.status_code == 200
        assert examples_response.json()["processed_files"][0]["status"] == "ingested"

        upload_response = client.post(
            "/api/library/folders/upload",
            files=[
                (
                    "files",
                    ("Finance/invoice.txt", b"invoice data", "text/plain"),
                )
            ],
        )
        assert upload_response.status_code == 200
        assert (
            upload_response.json()["processed_files"][0]["relative_path"]
            == "Finance/invoice.txt"
        )

        download_response = client.get("/api/library/documents/doc-1/file")
        assert download_response.status_code == 200
        assert download_response.content == b"stored text"

        missing_download = client.get("/api/library/documents/missing/file")
        assert missing_download.status_code == 404

        delete_document = client.delete("/api/library/documents/doc-1")
        assert delete_document.status_code == 200

        clear_folder = client.delete("/api/library/folders/Finance%20Folder")
        assert clear_folder.status_code == 200

        conversations = client.get("/api/chat/conversations")
        assert conversations.status_code == 200
        assert conversations.json()["conversations"][0]["id"] == "conv-1"

        conversation = client.get("/api/chat/conversations/conv-1")
        assert conversation.status_code == 200
        assert conversation.json()["messages"][0]["sources"][0]["document_name"] == "gym.pdf"

        missing_conversation = client.get("/api/chat/conversations/missing")
        assert missing_conversation.status_code == 404

        delete_conversation = client.delete("/api/chat/conversations/conv-1")
        assert delete_conversation.status_code == 200

        answer = client.post(
            "/api/chat/answers",
            json={
                "question": "What renews next?",
                "folder_names": ["Finance"],
                "model": "ministral-3:8b",
            },
        )
        assert answer.status_code == 200
        assert answer.json()["answer"] == "Answer for What renews next?"
        assert app.state.chat_service.answer_calls[-1] == (
            "What renews next?",
            ["Finance"],
            None,
            "ministral-3:8b",
        )

        answer_error = client.post(
            "/api/chat/answers",
            json={"question": "fail", "folder_names": []},
        )
        assert answer_error.status_code == 503
        assert answer_error.json()["detail"] == "Ollama unavailable"

        stream_response = client.post(
            "/api/chat/answers/stream",
            json={
                "question": "stream me",
                "folder_names": [],
                "model": "ministral-3:8b",
            },
        )
        assert stream_response.status_code == 200
        assert '"type":"delta"' in stream_response.text
        assert app.state.chat_service.stream_calls[-1] == (
            "stream me",
            [],
            None,
            "ministral-3:8b",
        )

        preview_response = client.post(
            "/api/bookmarks/imports/preview?max_bookmarks=2",
            files=[
                (
                    "bookmark_file",
                    ("bookmarks.html", b"fake bookmarks payload", "text/html"),
                )
            ],
        )
        assert preview_response.status_code == 200
        preview_payload = preview_response.json()
        assert preview_payload["preview_count"] == 2
        assert (
            preview_payload["bookmarks"][0]["url"]
            == "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/"
        )
        assert preview_payload["folders"][1]["path"] == [
            "Bookmarks Bar",
            "System Design References",
        ]

        create_import_response = client.post(
            "/api/bookmarks/imports",
            data={
                "selected_folder_paths_json": '[["Bookmarks Bar", "System Design References"]]'
            },
            files=[
                (
                    "bookmark_file",
                    ("bookmarks.html", b"fake bookmarks payload", "text/html"),
                )
            ],
        )
        assert create_import_response.status_code == 201
        create_import_payload = create_import_response.json()
        assert create_import_payload["import_run_id"] == "import-run-1"
        assert create_import_payload["queued_count"] == 2
        assert create_import_payload["selected_folder_paths"] == [
            ["Bookmarks Bar", "System Design References"]
        ]

        execute_import_response = client.post("/api/bookmarks/imports/import-run-1/execute")
        assert execute_import_response.status_code == 200
        execute_payload = execute_import_response.json()
        assert execute_payload["status"] == "completed"
        assert execute_payload["indexed_count"] == 2
        assert execute_payload["items"][0]["snapshot_id"] == "snapshot-1"
        assert app.state.bookmark_service.executed_batches[-1] == 25

        execute_import_batched = client.post(
            "/api/bookmarks/imports/import-run-1/execute?batch_size=10"
        )
        assert execute_import_batched.status_code == 200
        assert app.state.bookmark_service.executed_batches[-1] == 10

        import_status = client.get("/api/bookmarks/imports/import-run-1")
        assert import_status.status_code == 200
        assert import_status.json()["items"][0]["status"] == "indexed"
        assert import_status.json()["items"][0]["folder_path"] == [
            "Bookmarks Bar",
            "System Design References",
        ]


def test_create_app_root_reflects_current_settings(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("APP_NAME", "PRI API")
    monkeypatch.setenv("APP_VERSION", "0.1.0")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "data" / "app.duckdb"))
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setenv("EXAMPLES_PATH", str(tmp_path / "examples"))
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "chat-model")
    monkeypatch.setenv("OLLAMA_EMBEDDING_MODEL", "embed-model")
    monkeypatch.setenv("OLLAMA_CHAT_NUM_CTX", "4096")

    settings = Settings.from_env()
    monkeypatch.setattr(app_main, "settings", settings)

    app = app_main.create_app()
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["message"] == "Personal Records Intelligence API"
    assert payload["health_check_url"] == "/health_check"
    assert payload["duckdb_path"] == settings.duckdb_path
    assert payload["storage_root"] == settings.storage_root
    assert payload["examples_path"] == settings.examples_path
    assert payload["ollama_base_url"] == settings.ollama_base_url
    assert payload["ollama_chat_model"] == settings.ollama_chat_model
    assert payload["ollama_embedding_model"] == settings.ollama_embedding_model


def test_bookmark_preview_returns_bad_request_for_invalid_html(tmp_path: Path) -> None:
    file_path = tmp_path / "statement.txt"
    file_path.write_text("stored text", encoding="utf-8")

    app = build_test_app(file_path, bookmark_service=RejectingBookmarkService())
    with TestClient(app) as client:
        response = client.post(
            "/api/bookmarks/imports/preview?max_bookmarks=2",
            files=[
                (
                    "bookmark_file",
                    ("bookmarks.html", b"<html></html>", "text/html"),
                )
            ],
        )

    assert response.status_code == 400
    assert response.json()["detail"] == "No bookmarks were found in the uploaded bookmark HTML file."


def test_bookmark_import_run_returns_not_found_for_unknown_run(tmp_path: Path) -> None:
    file_path = tmp_path / "statement.txt"
    file_path.write_text("stored text", encoding="utf-8")

    app = build_test_app(file_path)
    with TestClient(app) as client:
        response = client.get("/api/bookmarks/imports/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "Bookmark import run not found."


def test_bookmark_import_execute_returns_not_found_for_unknown_run(tmp_path: Path) -> None:
    file_path = tmp_path / "statement.txt"
    file_path.write_text("stored text", encoding="utf-8")

    app = build_test_app(file_path)
    with TestClient(app) as client:
        response = client.post("/api/bookmarks/imports/missing/execute")

    assert response.status_code == 404
    assert response.json()["detail"] == "Bookmark import run not found."


def test_bookmark_import_rejects_invalid_selected_folder_json(tmp_path: Path) -> None:
    file_path = tmp_path / "statement.txt"
    file_path.write_text("stored text", encoding="utf-8")

    app = build_test_app(file_path)
    with TestClient(app) as client:
        response = client.post(
            "/api/bookmarks/imports",
            data={"selected_folder_paths_json": "not-json"},
            files=[
                (
                    "bookmark_file",
                    ("bookmarks.html", b"fake bookmarks payload", "text/html"),
                )
            ],
        )

    assert response.status_code == 400
    assert response.json()["detail"] == "selected_folder_paths_json must be valid JSON."


def test_dependency_helpers_return_app_state_objects() -> None:
    from fastapi import Request

    from app import deps

    app = FastAPI()
    app.state.db = object()
    app.state.ollama_client = object()
    app.state.library_service = object()
    app.state.chat_service = object()
    app.state.bookmark_service = object()

    request = Request(
        {
            "type": "http",
            "app": app,
            "method": "GET",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 123),
        }
    )

    assert deps.get_database(request) is app.state.db
    assert deps.get_ollama_client(request) is app.state.ollama_client
    assert deps.get_library_service(request) is app.state.library_service
    assert deps.get_chat_service(request) is app.state.chat_service
    assert deps.get_bookmark_service(request) is app.state.bookmark_service

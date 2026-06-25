from __future__ import annotations

from pathlib import Path

import pytest

from app.repositories.bookmarks import BookmarkRepository
from app.db.connection import DatabaseManager
from app.repositories.documents import DocumentRepository
from app.services.bookmarks import BookmarkFetchError, BookmarkFetchResult, BookmarkService
from app.services.library import LibraryService
from app.services.ollama import OllamaServiceError


class FakeBookmarkOllamaClient:
    def __init__(self) -> None:
        self.embedding_model = "embed-model"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [[float(index + 1), float(len(text))] for index, text in enumerate(texts)]


class FakeBookmarkFetcher:
    def __init__(
        self,
        *,
        responses: dict[str, BookmarkFetchResult],
        failures: dict[str, str] | None = None,
    ) -> None:
        self._responses = responses
        self._failures = failures or {}

    def fetch(self, url: str) -> BookmarkFetchResult:
        if url in self._failures:
            raise BookmarkFetchError(self._failures[url])
        return self._responses[url]


def build_bookmark_library_service(
    database: DatabaseManager,
    tmp_path: Path,
) -> LibraryService:
    storage_root = tmp_path / "storage"
    examples_root = tmp_path / "examples"
    storage_root.mkdir(parents=True, exist_ok=True)
    examples_root.mkdir(parents=True, exist_ok=True)
    return LibraryService(
        DocumentRepository(database),
        FakeBookmarkOllamaClient(),
        storage_root=str(storage_root),
        examples_root=str(examples_root),
    )


def test_bookmark_service_previews_first_two_urls_from_sample_export() -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"
    html_bytes = sample_path.read_bytes()

    service = BookmarkService()
    preview = service.preview_import(
        html_bytes=html_bytes,
        source_filename=sample_path.name,
        max_bookmarks=2,
    )

    assert preview.source_filename == sample_path.name
    assert preview.total_bookmark_count == 3
    assert preview.preview_count == 2
    assert preview.truncated is True
    assert [bookmark.url for bookmark in preview.bookmarks] == [
        "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
        "https://www.hellointerview.com/learn/system-design/core-concepts/caching",
    ]
    assert preview.bookmarks[0].folder_path == ["Bookmarks Bar", "System Design References"]
    assert preview.bookmarks[0].add_date == "1770401738"


def test_bookmark_service_reports_folder_counts_for_nested_paths() -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"

    service = BookmarkService()
    preview = service.preview_import(
        html_bytes=sample_path.read_bytes(),
        source_filename=sample_path.name,
        max_bookmarks=10,
    )

    assert preview.truncated is False
    assert {tuple(folder.path): folder.bookmark_count for folder in preview.folders} == {
        ("Bookmarks Bar",): 3,
        ("Bookmarks Bar", "System Design References"): 3,
    }


def test_bookmark_service_rejects_files_without_bookmarks() -> None:
    service = BookmarkService()

    with pytest.raises(ValueError, match="No bookmarks were found"):
        service.preview_import(
            html_bytes=b"<html><body><h1>No bookmarks here</h1></body></html>",
            source_filename="empty.html",
            max_bookmarks=2,
        )


def test_bookmark_fetcher_extracts_readable_article_text() -> None:
    fetcher = BookmarkService()._fetcher

    extracted_title, extracted_text = fetcher._extract_html(
        b"""
        <html>
          <head><title>Big Data Guide</title></head>
          <body>
            <nav>Menu Toggle Login Pricing</nav>
            <main class="docs-content">
              <article>
                <h1>Big Data Guide</h1>
                <p>Use Kafka for streaming pipelines.</p>
                <p>Use Spark for distributed transformations.</p>
              </article>
            </main>
            <footer>Privacy Policy</footer>
          </body>
        </html>
        """,
        fallback_url="https://example.com/guide",
    )

    assert extracted_title == "Big Data Guide"
    assert "Use Kafka for streaming pipelines" in extracted_text
    assert "Use Spark for distributed transformations" in extracted_text
    assert "Menu Toggle Login Pricing" not in extracted_text


def test_bookmark_service_creates_import_run_for_selected_folder(
    database: DatabaseManager,
) -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"

    service = BookmarkService(BookmarkRepository(database))
    run = service.create_import_run(
        html_bytes=sample_path.read_bytes(),
        source_filename=sample_path.name,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
    )

    assert run.source_filename == sample_path.name
    assert run.total_bookmark_count == 3
    assert run.selected_folder_paths == [["Bookmarks Bar", "System Design References"]]
    assert run.status == "queued"
    assert run.queued_count == 3
    assert run.indexed_count == 0
    assert run.failed_count == 0
    assert len(run.items) == 3
    assert all(item.status == "queued" for item in run.items)
    assert all(
        item.folder_path == ["Bookmarks Bar", "System Design References"]
        for item in run.items
    )


def test_bookmark_service_returns_import_run_status(
    database: DatabaseManager,
) -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"

    service = BookmarkService(BookmarkRepository(database))
    created_run = service.create_import_run(
        html_bytes=sample_path.read_bytes(),
        source_filename=sample_path.name,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
    )

    fetched_run = service.get_import_run(created_run.import_run_id)

    assert fetched_run is not None
    assert fetched_run.import_run_id == created_run.import_run_id
    assert fetched_run.queued_count == 3
    assert fetched_run.warning_count == 0


def test_bookmark_service_rejects_import_when_selected_folders_match_nothing(
    database: DatabaseManager,
) -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"

    service = BookmarkService(BookmarkRepository(database))

    with pytest.raises(ValueError, match="No bookmarks matched the selected folders"):
        service.create_import_run(
            html_bytes=sample_path.read_bytes(),
            source_filename=sample_path.name,
            selected_folder_paths=[["Bookmarks Bar", "Missing Folder"]],
        )


def test_bookmark_service_executes_import_run_and_indexes_snapshots(
    database: DatabaseManager,
    tmp_path: Path,
) -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"
    html_bytes = sample_path.read_bytes()
    repository = BookmarkRepository(database)
    library_service = build_bookmark_library_service(database, tmp_path)
    fetcher = FakeBookmarkFetcher(
        responses={
            "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/": BookmarkFetchResult(
                original_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                final_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                content_type="text/html",
                content_bytes=b"<html><head><title>Coinbase Guide</title></head><body><main>Designing Coinbase wallet systems and queues.</main></body></html>",
                extracted_title="Coinbase Guide",
                extracted_text="Designing Coinbase wallet systems and queues.",
                warning=None,
            ),
            "https://www.hellointerview.com/learn/system-design/core-concepts/caching": BookmarkFetchResult(
                original_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                final_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                content_type="text/html",
                content_bytes=b"<html><head><title>Caching</title></head><body><article>Cache eviction, read paths, and write invalidation.</article></body></html>",
                extracted_title="Caching",
                extracted_text="Cache eviction, read paths, and write invalidation.",
                warning=None,
            ),
            "https://www.hellointerview.com/dashboard": BookmarkFetchResult(
                original_url="https://www.hellointerview.com/dashboard",
                final_url="https://www.hellointerview.com/dashboard",
                content_type="text/html",
                content_bytes=b"<html><head><title>Hello Interview Dashboard</title></head><body><article>Interview prep dashboard and saved progress.</article></body></html>",
                extracted_title="Hello Interview Dashboard",
                extracted_text="Interview prep dashboard and saved progress.",
                warning=None,
            ),
        }
    )
    service = BookmarkService(repository, library_service, fetcher)

    created_run = service.create_import_run(
        html_bytes=html_bytes,
        source_filename=sample_path.name,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
    )
    executed_run = service.execute_import_run(created_run.import_run_id)

    assert executed_run is not None
    assert executed_run.status == "completed"
    assert executed_run.indexed_count == 3
    assert executed_run.failed_count == 0
    assert executed_run.queued_count == 0
    assert all(item.snapshot_id is not None for item in executed_run.items)

    sources = repository.list_sources()
    snapshot_count = sum(len(repository.list_snapshots(source.source_id)) for source in sources)
    assert snapshot_count == 3

    folders = library_service.list_folders().folders
    assert len(folders) == 1
    assert folders[0].name == "Bookmarks Bar / System Design References"
    assert folders[0].origin == "bookmark_import"
    assert folders[0].document_count == 3
    assert sorted(document.open_url for document in folders[0].documents if document.open_url) == [
        "https://www.hellointerview.com/dashboard",
        "https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
    ]


def test_bookmark_service_backfills_document_open_urls(
    database: DatabaseManager,
    tmp_path: Path,
) -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"
    html_bytes = sample_path.read_bytes()
    repository = BookmarkRepository(database)
    library_service = build_bookmark_library_service(database, tmp_path)
    fetcher = FakeBookmarkFetcher(
        responses={
            "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/": BookmarkFetchResult(
                original_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                final_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                content_type="text/html",
                content_bytes=b"<html><body><main>Coinbase design.</main></body></html>",
                extracted_title="Coinbase Guide",
                extracted_text="Coinbase design.",
                warning=None,
            ),
            "https://www.hellointerview.com/learn/system-design/core-concepts/caching": BookmarkFetchResult(
                original_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                final_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                content_type="text/html",
                content_bytes=b"<html><body><main>Caching guide.</main></body></html>",
                extracted_title="Caching",
                extracted_text="Caching guide.",
                warning=None,
            ),
            "https://www.hellointerview.com/dashboard": BookmarkFetchResult(
                original_url="https://www.hellointerview.com/dashboard",
                final_url="https://www.hellointerview.com/dashboard",
                content_type="text/html",
                content_bytes=b"<html><body><main>Dashboard guide.</main></body></html>",
                extracted_title="Dashboard",
                extracted_text="Dashboard guide.",
                warning=None,
            ),
        }
    )
    service = BookmarkService(repository, library_service, fetcher)

    created_run = service.create_import_run(
        html_bytes=html_bytes,
        source_filename=sample_path.name,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
    )
    executed_run = service.execute_import_run(created_run.import_run_id)
    assert executed_run is not None

    for folder in library_service.list_folders().folders:
        for document in folder.documents:
            library_service.annotate_document_source(document_id=document.id, source_url=None)

    assert service.backfill_document_sources() == 3
    backfilled_urls = [
        document.open_url
        for document in library_service.list_folders().folders[0].documents
    ]
    assert sorted(backfilled_urls) == [
        "https://www.hellointerview.com/dashboard",
        "https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
    ]


def test_bookmark_service_marks_import_run_partial_when_fetch_fails(
    database: DatabaseManager,
    tmp_path: Path,
) -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"
    repository = BookmarkRepository(database)
    library_service = build_bookmark_library_service(database, tmp_path)
    fetcher = FakeBookmarkFetcher(
        responses={
            "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/": BookmarkFetchResult(
                original_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                final_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                content_type="text/html",
                content_bytes=b"<html><body>Coinbase systems and queues.</body></html>",
                extracted_title="Coinbase Guide",
                extracted_text="Coinbase systems and queues.",
                warning=None,
            ),
            "https://www.hellointerview.com/dashboard": BookmarkFetchResult(
                original_url="https://www.hellointerview.com/dashboard",
                final_url="https://www.hellointerview.com/dashboard",
                content_type="text/html",
                content_bytes=b"<html><body>Interview prep dashboard and saved progress.</body></html>",
                extracted_title="Hello Interview Dashboard",
                extracted_text="Interview prep dashboard and saved progress.",
                warning=None,
            ),
        },
        failures={
            "https://www.hellointerview.com/learn/system-design/core-concepts/caching": "Request timed out while fetching bookmark target."
        },
    )
    service = BookmarkService(repository, library_service, fetcher)
    created_run = service.create_import_run(
        html_bytes=sample_path.read_bytes(),
        source_filename=sample_path.name,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
    )

    executed_run = service.execute_import_run(created_run.import_run_id)

    assert executed_run is not None
    assert executed_run.status == "partial"
    assert executed_run.indexed_count == 2
    assert executed_run.failed_count == 1
    assert executed_run.warning_count == 1
    assert any(
        item.warning == "Request timed out while fetching bookmark target."
        for item in executed_run.items
    )


def test_bookmark_service_executes_import_run_in_batches(
    database: DatabaseManager,
    tmp_path: Path,
) -> None:
    sample_path = Path(__file__).parent / "fixtures" / "bookmarks_preview_sample.html"
    html_bytes = sample_path.read_bytes()
    repository = BookmarkRepository(database)
    library_service = build_bookmark_library_service(database, tmp_path)
    fetcher = FakeBookmarkFetcher(
        responses={
            "https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/": BookmarkFetchResult(
                original_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                final_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
                content_type="text/html",
                content_bytes=b"<html><body>Coinbase systems and queues.</body></html>",
                extracted_title="Coinbase Guide",
                extracted_text="Coinbase systems and queues.",
                warning=None,
            ),
            "https://www.hellointerview.com/learn/system-design/core-concepts/caching": BookmarkFetchResult(
                original_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                final_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
                content_type="text/html",
                content_bytes=b"<html><body>Cache eviction and invalidation.</body></html>",
                extracted_title="Caching",
                extracted_text="Cache eviction and invalidation.",
                warning=None,
            ),
            "https://www.hellointerview.com/dashboard": BookmarkFetchResult(
                original_url="https://www.hellointerview.com/dashboard",
                final_url="https://www.hellointerview.com/dashboard",
                content_type="text/html",
                content_bytes=b"<html><body>Interview prep dashboard.</body></html>",
                extracted_title="Dashboard",
                extracted_text="Interview prep dashboard.",
                warning=None,
            ),
        }
    )
    service = BookmarkService(repository, library_service, fetcher)

    created_run = service.create_import_run(
        html_bytes=html_bytes,
        source_filename=sample_path.name,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
    )

    first_batch = service.execute_import_run(created_run.import_run_id, batch_size=2)
    assert first_batch is not None
    assert first_batch.status == "processing"
    assert first_batch.indexed_count == 2
    assert first_batch.failed_count == 0
    assert first_batch.queued_count == 1

    second_batch = service.execute_import_run(created_run.import_run_id, batch_size=2)
    assert second_batch is not None
    assert second_batch.status == "completed"
    assert second_batch.indexed_count == 3
    assert second_batch.failed_count == 0
    assert second_batch.queued_count == 0

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from pypdf import PdfReader

from app.repositories.bookmarks import BookmarkRepository
from app.schemas.bookmarks import (
    BookmarkImportItemResponse,
    BookmarkImportRunResponse,
    BookmarkImportPreviewResponse,
    BookmarkPreviewFolder,
    BookmarkPreviewItem,
)
from app.services.library import IngestFile, LibraryService
from app.services.text_processing import extract_readable_html, normalize_text


@dataclass(frozen=True)
class BookmarkFetchResult:
    original_url: str
    final_url: str
    content_type: str
    content_bytes: bytes
    extracted_title: str | None
    extracted_text: str
    warning: str | None = None


class BookmarkFetchError(RuntimeError):
    pass


class BookmarkFetcher:
    def fetch(self, url: str) -> BookmarkFetchResult:
        try:
            with httpx.Client(
                follow_redirects=True,
                timeout=httpx.Timeout(30.0, connect=10.0),
                headers={"User-Agent": "PersonalRecordsIntelligence/0.1"},
            ) as client:
                response = client.get(url)
                response.raise_for_status()
        except httpx.HTTPError as error:
            raise BookmarkFetchError(
                f"Unable to fetch bookmark target: {error}"
            ) from error

        content_type = self._normalize_content_type(
            response.headers.get("content-type")
        )
        extracted_title, extracted_text = self._extract_content(
            content_type=content_type,
            content=response.content,
            fallback_url=str(response.url),
        )

        if not extracted_text:
            raise BookmarkFetchError(
                "No machine-readable text could be extracted from the bookmark target."
            )

        return BookmarkFetchResult(
            original_url=url,
            final_url=str(response.url),
            content_type=content_type,
            content_bytes=response.content,
            extracted_title=extracted_title,
            extracted_text=extracted_text,
            warning=None,
        )

    def _normalize_content_type(self, raw_content_type: str | None) -> str:
        return (raw_content_type or "text/html").split(";", 1)[0].strip().lower()

    def _extract_content(
        self,
        *,
        content_type: str,
        content: bytes,
        fallback_url: str,
    ) -> tuple[str | None, str]:
        if content_type in {"text/html", "application/xhtml+xml"}:
            return self._extract_html(content, fallback_url=fallback_url)
        if content_type == "application/pdf":
            return self._extract_pdf(content)
        if content_type in {"text/plain", "text/markdown"} or content_type.startswith("text/"):
            return None, normalize_text(content.decode("utf-8", errors="ignore"))
        if content_type == "application/json":
            parsed = json.loads(content.decode("utf-8"))
            return None, normalize_text(json.dumps(parsed, indent=2, ensure_ascii=True))
        raise BookmarkFetchError(f"Unsupported bookmark content type: {content_type}")

    def _extract_html(
        self,
        content: bytes,
        *,
        fallback_url: str,
    ) -> tuple[str | None, str]:
        html_text = content.decode("utf-8", errors="ignore")
        extracted_title, text = extract_readable_html(
            html_text,
            fallback_title=fallback_url,
        )
        return extracted_title or fallback_url, text

    def _extract_pdf(self, content: bytes) -> tuple[str | None, str]:
        reader = PdfReader(BytesIO(content))
        text = "\n\n".join((page.extract_text() or "").strip() for page in reader.pages)
        return None, normalize_text(text)


class _BookmarkHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.bookmarks: list[BookmarkPreviewItem] = []
        self.folder_counts: dict[tuple[str, ...], int] = {}
        self._folder_stack: list[str] = []
        self._dl_stack: list[bool] = []
        self._collecting_folder_name = False
        self._folder_buffer: list[str] = []
        self._pending_folder_name: str | None = None
        self._active_link_attrs: dict[str, str | None] | None = None
        self._link_buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized_tag = tag.lower()
        attributes = dict(attrs)

        if normalized_tag == "h3":
            self._collecting_folder_name = True
            self._folder_buffer = []
            return

        if normalized_tag == "a":
            self._active_link_attrs = {
                "href": attributes.get("href"),
                "add_date": attributes.get("add_date"),
            }
            self._link_buffer = []
            return

        if normalized_tag == "dl":
            if self._pending_folder_name is not None:
                self._folder_stack.append(self._pending_folder_name)
                self.folder_counts.setdefault(tuple(self._folder_stack), 0)
                self._pending_folder_name = None
                self._dl_stack.append(True)
            else:
                self._dl_stack.append(False)

    def handle_endtag(self, tag: str) -> None:
        normalized_tag = tag.lower()

        if normalized_tag == "h3":
            self._collecting_folder_name = False
            folder_name = " ".join("".join(self._folder_buffer).split()).strip()
            self._folder_buffer = []
            if folder_name:
                self._pending_folder_name = folder_name
            return

        if normalized_tag == "a":
            if self._active_link_attrs is None:
                return

            href = self._active_link_attrs.get("href")
            if href:
                title = " ".join("".join(self._link_buffer).split()).strip() or href
                folder_path = list(self._folder_stack)
                self.bookmarks.append(
                    BookmarkPreviewItem(
                        title=title,
                        url=href,
                        folder_path=folder_path,
                        add_date=self._active_link_attrs.get("add_date"),
                    )
                )
                for index in range(1, len(folder_path) + 1):
                    path = tuple(folder_path[:index])
                    self.folder_counts[path] = self.folder_counts.get(path, 0) + 1

            self._active_link_attrs = None
            self._link_buffer = []
            return

        if normalized_tag == "dl" and self._dl_stack:
            opened_folder = self._dl_stack.pop()
            if opened_folder and self._folder_stack:
                self._folder_stack.pop()

    def handle_data(self, data: str) -> None:
        if self._collecting_folder_name:
            self._folder_buffer.append(data)
            return

        if self._active_link_attrs is not None:
            self._link_buffer.append(data)


class BookmarkService:
    def __init__(
        self,
        repository: BookmarkRepository | None = None,
        library_service: LibraryService | None = None,
        fetcher: BookmarkFetcher | None = None,
    ) -> None:
        self._repository = repository
        self._library_service = library_service
        self._fetcher = fetcher or BookmarkFetcher()

    def preview_import(
        self,
        *,
        html_bytes: bytes,
        source_filename: str | None,
        max_bookmarks: int,
    ) -> BookmarkImportPreviewResponse:
        if max_bookmarks < 1:
            raise ValueError("max_bookmarks must be at least 1.")

        bookmarks, folder_counts = self._parse_bookmarks(html_bytes)
        if not bookmarks:
            raise ValueError("No bookmarks were found in the uploaded bookmark HTML file.")

        preview_bookmarks = bookmarks[:max_bookmarks]
        folders = [
            BookmarkPreviewFolder(
                name=path[-1],
                path=list(path),
                depth=len(path),
                bookmark_count=count,
            )
            for path, count in sorted(folder_counts.items())
        ]

        return BookmarkImportPreviewResponse(
            source_filename=source_filename,
            total_bookmark_count=len(bookmarks),
            preview_count=len(preview_bookmarks),
            truncated=len(bookmarks) > max_bookmarks,
            folders=folders,
            bookmarks=preview_bookmarks,
        )

    def create_import_run(
        self,
        *,
        html_bytes: bytes,
        source_filename: str | None,
        selected_folder_paths: list[list[str]],
    ) -> BookmarkImportRunResponse:
        repository = self._require_repository()
        bookmarks, _folder_counts = self._parse_bookmarks(html_bytes)
        if not bookmarks:
            raise ValueError("No bookmarks were found in the uploaded bookmark HTML file.")

        normalized_selected_paths = self._normalize_selected_folder_paths(selected_folder_paths)
        selected_bookmarks = self._filter_bookmarks(bookmarks, normalized_selected_paths)
        if not selected_bookmarks:
            raise ValueError("No bookmarks matched the selected folders.")

        import_run_id = repository.create_import_run(
            source_filename=source_filename or "bookmark-import.html",
            total_bookmark_count=len(bookmarks),
            selected_folder_paths=normalized_selected_paths,
            status="queued",
        )

        for bookmark in selected_bookmarks:
            source_id = repository.upsert_source(
                source_filename=source_filename or "bookmark-import.html",
                title=bookmark.title,
                original_url=bookmark.url,
                normalized_url=self._normalize_url(bookmark.url),
                folder_path=bookmark.folder_path,
                add_date=bookmark.add_date,
            )
            repository.add_import_item(
                import_run_id=import_run_id,
                source_id=source_id,
                status="queued",
            )

        created_run = self.get_import_run(import_run_id)
        if created_run is None:
            raise RuntimeError("Bookmark import run could not be loaded after creation.")
        return created_run

    def get_import_run(self, import_run_id: str) -> BookmarkImportRunResponse | None:
        repository = self._require_repository()
        run_record = repository.get_import_run(import_run_id)
        if run_record is None:
            return None

        items = [
            BookmarkImportItemResponse(
                import_item_id=item.import_item_id,
                source_id=item.source_id,
                title=item.title,
                original_url=item.original_url,
                normalized_url=item.normalized_url,
                folder_path=json.loads(item.folder_path_json),
                status=item.status,
                warning=item.warning,
                final_url=item.final_url,
                content_type=item.content_type,
                snapshot_id=item.snapshot_id,
            )
            for item in repository.list_import_items(import_run_id)
        ]

        return BookmarkImportRunResponse(
            import_run_id=run_record.import_run_id,
            source_filename=run_record.source_filename,
            total_bookmark_count=run_record.total_bookmark_count,
            selected_folder_paths=json.loads(run_record.selected_folder_paths_json),
            status=run_record.status,
            warning_count=run_record.warning_count,
            queued_count=sum(1 for item in items if item.status == "queued"),
            indexed_count=sum(1 for item in items if item.status == "indexed"),
            failed_count=sum(1 for item in items if item.status == "failed"),
            items=items,
        )

    def execute_import_run(
        self,
        import_run_id: str,
        *,
        batch_size: int = 25,
    ) -> BookmarkImportRunResponse | None:
        repository = self._require_repository()
        library_service = self._require_library_service()
        run_record = repository.get_import_run(import_run_id)
        if run_record is None:
            return None
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1.")

        items = repository.list_import_items(import_run_id)
        if not items:
            return self.get_import_run(import_run_id)

        queued_items = [item for item in items if item.status == "queued"][:batch_size]
        if not queued_items:
            return self.get_import_run(import_run_id)

        repository.update_import_run(
            import_run_id=import_run_id,
            status="processing",
            warning_count=run_record.warning_count,
        )

        for item in queued_items:
            try:
                fetch_result = self._fetcher.fetch(item.original_url)
                snapshot_id = repository.create_web_snapshot(
                    source_id=item.source_id,
                    original_url=fetch_result.original_url,
                    final_url=fetch_result.final_url,
                    content_type=fetch_result.content_type,
                    content_hash=sha256(fetch_result.content_bytes).hexdigest(),
                    extracted_title=fetch_result.extracted_title,
                    extracted_text=fetch_result.extracted_text,
                    fetch_warning=fetch_result.warning,
                )
                ingest_result = library_service.ingest_file_to_folder(
                    folder_name=self._format_folder_name(json.loads(item.folder_path_json)),
                    origin="bookmark_import",
                    file=IngestFile(
                        relative_path=self._build_relative_path(
                            normalized_url=item.normalized_url,
                            content_type=fetch_result.content_type,
                        ),
                        filename=self._build_filename(
                            normalized_url=item.normalized_url,
                            content_type=fetch_result.content_type,
                        ),
                        content_type=fetch_result.content_type,
                        data=fetch_result.content_bytes,
                        source_url=fetch_result.final_url,
                    ),
                )

                if ingest_result.status == "ingested":
                    repository.update_import_item_result(
                        import_item_id=item.import_item_id,
                        status="indexed",
                        warning=fetch_result.warning or ingest_result.warning,
                        final_url=fetch_result.final_url,
                        content_type=fetch_result.content_type,
                        snapshot_id=snapshot_id,
                    )
                else:
                    repository.update_import_item_result(
                        import_item_id=item.import_item_id,
                        status="failed",
                        warning=ingest_result.reason or fetch_result.warning,
                        final_url=fetch_result.final_url,
                        content_type=fetch_result.content_type,
                        snapshot_id=snapshot_id,
                    )
            except BookmarkFetchError as error:
                repository.update_import_item_result(
                    import_item_id=item.import_item_id,
                    status="failed",
                    warning=str(error),
                    final_url=None,
                    content_type=None,
                    snapshot_id=None,
                )
            except Exception as error:
                repository.update_import_item_result(
                    import_item_id=item.import_item_id,
                    status="failed",
                    warning=f"Bookmark import execution failed: {error}",
                    final_url=None,
                    content_type=None,
                    snapshot_id=None,
                )

        return self._finalize_import_run(import_run_id)

    def backfill_document_sources(self) -> int:
        repository = self._require_repository()
        library_service = self._require_library_service()
        updated_count = 0
        seen_paths: set[tuple[str, str]] = set()

        for link in repository.list_indexed_document_links():
            folder_name = self._format_folder_name(json.loads(link.folder_path_json))
            relative_path = self._build_relative_path(
                normalized_url=link.normalized_url,
                content_type=link.content_type,
            )
            mapping_key = (folder_name, relative_path)
            if mapping_key in seen_paths:
                continue
            seen_paths.add(mapping_key)
            if library_service.annotate_document_source_by_path(
                folder_name=folder_name,
                relative_path=relative_path,
                source_url=link.open_url,
            ):
                updated_count += 1

        return updated_count

    def _decode_html(self, html_bytes: bytes) -> str:
        try:
            return html_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            return html_bytes.decode("latin-1")

    def _parse_bookmarks(
        self,
        html_bytes: bytes,
    ) -> tuple[list[BookmarkPreviewItem], dict[tuple[str, ...], int]]:
        parser = _BookmarkHTMLParser()
        parser.feed(self._decode_html(html_bytes))
        parser.close()
        return parser.bookmarks, parser.folder_counts

    def _normalize_selected_folder_paths(
        self,
        selected_folder_paths: list[list[str]],
    ) -> list[list[str]]:
        normalized: list[list[str]] = []
        seen: set[tuple[str, ...]] = set()

        for raw_path in selected_folder_paths:
            if not isinstance(raw_path, list):
                raise ValueError("selected_folder_paths must be a list of folder path arrays.")
            path = [segment.strip() for segment in raw_path if isinstance(segment, str) and segment.strip()]
            if not path:
                continue
            path_key = tuple(path)
            if path_key not in seen:
                seen.add(path_key)
                normalized.append(path)

        return normalized

    def _filter_bookmarks(
        self,
        bookmarks: list[BookmarkPreviewItem],
        selected_folder_paths: list[list[str]],
    ) -> list[BookmarkPreviewItem]:
        if not selected_folder_paths:
            return bookmarks

        matched: list[BookmarkPreviewItem] = []
        for bookmark in bookmarks:
            for selected_path in selected_folder_paths:
                if bookmark.folder_path[: len(selected_path)] == selected_path:
                    matched.append(bookmark)
                    break
        return matched

    def _normalize_url(self, url: str) -> str:
        split_url = urlsplit(url.strip())
        filtered_query = urlencode(
            [
                (key, value)
                for key, value in parse_qsl(split_url.query, keep_blank_values=True)
                if key.lower() not in {"fbclid", "gclid"} and not key.lower().startswith("utm_")
            ],
            doseq=True,
        )
        normalized_path = split_url.path or "/"
        return urlunsplit(
            (
                split_url.scheme.lower(),
                split_url.netloc.lower(),
                normalized_path,
                filtered_query,
                "",
            )
        )

    def _finalize_import_run(self, import_run_id: str) -> BookmarkImportRunResponse:
        repository = self._require_repository()
        run = self.get_import_run(import_run_id)
        if run is None:
            raise RuntimeError("Bookmark import run could not be loaded after execution.")

        if run.failed_count > 0 and run.indexed_count > 0:
            status = "partial"
        elif run.failed_count > 0:
            status = "failed"
        elif run.indexed_count > 0:
            status = "completed"
        elif run.queued_count > 0:
            status = "processing"
        else:
            status = "queued"

        if run.queued_count > 0 and (run.indexed_count > 0 or run.failed_count > 0):
            status = "processing"

        warning_count = sum(1 for item in run.items if item.warning)
        repository.update_import_run(
            import_run_id=import_run_id,
            status=status,
            warning_count=warning_count,
        )

        finalized_run = self.get_import_run(import_run_id)
        if finalized_run is None:
            raise RuntimeError("Bookmark import run could not be reloaded after finalization.")
        return finalized_run

    def _format_folder_name(self, folder_path: list[str]) -> str:
        if not folder_path:
            return "Bookmarks"
        return " / ".join(folder_path)

    def _build_relative_path(self, *, normalized_url: str, content_type: str) -> str:
        split_url = urlsplit(normalized_url)
        host = self._slugify(split_url.netloc or "bookmark")
        raw_segments = [segment for segment in split_url.path.split("/") if segment]
        segments = [self._slugify(segment) for segment in raw_segments[:-1]]
        filename = self._build_filename(
            normalized_url=normalized_url,
            content_type=content_type,
        )
        return str(Path(host, *segments, filename))

    def _build_filename(self, *, normalized_url: str, content_type: str) -> str:
        split_url = urlsplit(normalized_url)
        last_segment = next(
            (
                segment
                for segment in reversed(split_url.path.split("/"))
                if segment.strip()
            ),
            "index",
        )
        base_name = self._slugify(Path(last_segment).stem or last_segment)
        extension = Path(last_segment).suffix.lower() or self._extension_for_content_type(content_type)
        return f"{base_name}{extension}"

    def _extension_for_content_type(self, content_type: str) -> str:
        if content_type in {"text/html", "application/xhtml+xml"}:
            return ".html"
        if content_type == "application/pdf":
            return ".pdf"
        if content_type == "application/json":
            return ".json"
        if content_type == "text/markdown":
            return ".md"
        return ".txt"

    def _slugify(self, value: str) -> str:
        normalized = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-").lower()
        return normalized or "bookmark"

    def _require_repository(self) -> BookmarkRepository:
        if self._repository is None:
            raise RuntimeError("BookmarkService requires a repository for import operations.")
        return self._repository

    def _require_library_service(self) -> LibraryService:
        if self._library_service is None:
            raise RuntimeError("BookmarkService requires a library service for execution.")
        return self._library_service

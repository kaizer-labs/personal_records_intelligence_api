from __future__ import annotations

from dataclasses import dataclass
import json
from uuid import uuid4

from app.db.connection import DatabaseManager


@dataclass(frozen=True)
class BookmarkSourceRecord:
    source_id: str
    source_filename: str
    title: str
    original_url: str
    normalized_url: str
    folder_path_json: str
    add_date: str | None
    created_at: object
    updated_at: object


@dataclass(frozen=True)
class BookmarkImportRunRecord:
    import_run_id: str
    source_filename: str
    total_bookmark_count: int
    selected_folder_paths_json: str
    status: str
    warning_count: int
    created_at: object
    updated_at: object


@dataclass(frozen=True)
class BookmarkImportItemRecord:
    import_item_id: str
    import_run_id: str
    source_id: str
    title: str
    original_url: str
    normalized_url: str
    folder_path_json: str
    status: str
    warning: str | None
    final_url: str | None
    content_type: str | None
    snapshot_id: str | None
    updated_at: object


@dataclass(frozen=True)
class WebSnapshotRecord:
    snapshot_id: str
    source_id: str
    original_url: str
    final_url: str
    content_type: str
    content_hash: str
    extracted_title: str | None
    extracted_text: str
    fetch_warning: str | None
    fetched_at: object


@dataclass(frozen=True)
class BookmarkIndexedDocumentLinkRecord:
    source_id: str
    normalized_url: str
    folder_path_json: str
    content_type: str
    open_url: str


class BookmarkRepository:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    def upsert_source(
        self,
        *,
        source_filename: str,
        title: str,
        original_url: str,
        normalized_url: str,
        folder_path: list[str],
        add_date: str | None,
    ) -> str:
        folder_path_json = json.dumps(folder_path)
        existing = self._database.fetchone(
            """
            SELECT id
            FROM bookmark_sources
            WHERE normalized_url = ? AND folder_path_json = ?
            """,
            [normalized_url, folder_path_json],
        )

        if existing is not None:
            source_id = str(existing[0])
            self._database.execute(
                """
                UPDATE bookmark_sources
                SET
                    source_filename = ?,
                    title = ?,
                    original_url = ?,
                    add_date = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                [source_filename, title, original_url, add_date, source_id],
            )
            return source_id

        source_id = str(uuid4())
        self._database.execute(
            """
            INSERT INTO bookmark_sources (
                id,
                source_filename,
                title,
                original_url,
                normalized_url,
                folder_path_json,
                add_date
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                source_id,
                source_filename,
                title,
                original_url,
                normalized_url,
                folder_path_json,
                add_date,
            ],
        )
        return source_id

    def list_sources(self) -> list[BookmarkSourceRecord]:
        rows = self._database.fetchall(
            """
            SELECT
                id,
                source_filename,
                title,
                original_url,
                normalized_url,
                folder_path_json,
                add_date,
                created_at,
                updated_at
            FROM bookmark_sources
            ORDER BY folder_path_json ASC, normalized_url ASC
            """
        )

        return [
            BookmarkSourceRecord(
                source_id=str(row[0]),
                source_filename=str(row[1]),
                title=str(row[2]),
                original_url=str(row[3]),
                normalized_url=str(row[4]),
                folder_path_json=str(row[5]),
                add_date=str(row[6]) if row[6] else None,
                created_at=row[7],
                updated_at=row[8],
            )
            for row in rows
        ]

    def create_import_run(
        self,
        *,
        source_filename: str,
        total_bookmark_count: int,
        selected_folder_paths: list[list[str]],
        status: str,
    ) -> str:
        import_run_id = str(uuid4())
        self._database.execute(
            """
            INSERT INTO bookmark_import_runs (
                id,
                source_filename,
                total_bookmark_count,
                selected_folder_paths_json,
                status
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                import_run_id,
                source_filename,
                total_bookmark_count,
                json.dumps(selected_folder_paths),
                status,
            ],
        )
        return import_run_id

    def get_import_run(self, import_run_id: str) -> BookmarkImportRunRecord | None:
        row = self._database.fetchone(
            """
            SELECT
                id,
                source_filename,
                total_bookmark_count,
                selected_folder_paths_json,
                status,
                warning_count,
                created_at,
                updated_at
            FROM bookmark_import_runs
            WHERE id = ?
            """,
            [import_run_id],
        )
        if row is None:
            return None

        return BookmarkImportRunRecord(
            import_run_id=str(row[0]),
            source_filename=str(row[1]),
            total_bookmark_count=int(row[2]),
            selected_folder_paths_json=str(row[3]),
            status=str(row[4]),
            warning_count=int(row[5]),
            created_at=row[6],
            updated_at=row[7],
        )

    def update_import_run(
        self,
        *,
        import_run_id: str,
        status: str,
        warning_count: int,
    ) -> None:
        self._database.execute(
            """
            UPDATE bookmark_import_runs
            SET
                status = ?,
                warning_count = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            [status, warning_count, import_run_id],
        )

    def add_import_item(
        self,
        *,
        import_run_id: str,
        source_id: str,
        status: str,
    ) -> str:
        existing = self._database.fetchone(
            """
            SELECT id
            FROM bookmark_import_items
            WHERE import_run_id = ? AND source_id = ?
            """,
            [import_run_id, source_id],
        )
        if existing is not None:
            return str(existing[0])

        import_item_id = str(uuid4())
        self._database.execute(
            """
            INSERT INTO bookmark_import_items (
                id,
                import_run_id,
                source_id,
                status
            )
            VALUES (?, ?, ?, ?)
            """,
            [import_item_id, import_run_id, source_id, status],
        )
        return import_item_id

    def update_import_item_result(
        self,
        *,
        import_item_id: str,
        status: str,
        warning: str | None,
        final_url: str | None,
        content_type: str | None,
        snapshot_id: str | None,
    ) -> None:
        self._database.execute(
            """
            UPDATE bookmark_import_items
            SET
                status = ?,
                warning = ?,
                final_url = ?,
                content_type = ?,
                snapshot_id = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            [status, warning, final_url, content_type, snapshot_id, import_item_id],
        )

    def list_import_items(self, import_run_id: str) -> list[BookmarkImportItemRecord]:
        rows = self._database.fetchall(
            """
            SELECT
                bookmark_import_items.id,
                bookmark_import_items.import_run_id,
                bookmark_import_items.source_id,
                bookmark_sources.title,
                bookmark_sources.original_url,
                bookmark_sources.normalized_url,
                bookmark_sources.folder_path_json,
                bookmark_import_items.status,
                bookmark_import_items.warning,
                bookmark_import_items.final_url,
                bookmark_import_items.content_type,
                bookmark_import_items.snapshot_id,
                bookmark_import_items.updated_at
            FROM bookmark_import_items
            INNER JOIN bookmark_sources
                ON bookmark_sources.id = bookmark_import_items.source_id
            WHERE bookmark_import_items.import_run_id = ?
            ORDER BY bookmark_sources.folder_path_json ASC, bookmark_sources.normalized_url ASC
            """,
            [import_run_id],
        )

        return [
            BookmarkImportItemRecord(
                import_item_id=str(row[0]),
                import_run_id=str(row[1]),
                source_id=str(row[2]),
                title=str(row[3]),
                original_url=str(row[4]),
                normalized_url=str(row[5]),
                folder_path_json=str(row[6]),
                status=str(row[7]),
                warning=str(row[8]) if row[8] else None,
                final_url=str(row[9]) if row[9] else None,
                content_type=str(row[10]) if row[10] else None,
                snapshot_id=str(row[11]) if row[11] else None,
                updated_at=row[12],
            )
            for row in rows
        ]

    def create_web_snapshot(
        self,
        *,
        source_id: str,
        original_url: str,
        final_url: str,
        content_type: str,
        content_hash: str,
        extracted_title: str | None,
        extracted_text: str,
        fetch_warning: str | None,
    ) -> str:
        snapshot_id = str(uuid4())
        self._database.execute(
            """
            INSERT INTO web_snapshots (
                id,
                source_id,
                original_url,
                final_url,
                content_type,
                content_hash,
                extracted_title,
                extracted_text,
                fetch_warning
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                snapshot_id,
                source_id,
                original_url,
                final_url,
                content_type,
                content_hash,
                extracted_title,
                extracted_text,
                fetch_warning,
            ],
        )
        return snapshot_id

    def list_snapshots(self, source_id: str) -> list[WebSnapshotRecord]:
        rows = self._database.fetchall(
            """
            SELECT
                id,
                source_id,
                original_url,
                final_url,
                content_type,
                content_hash,
                extracted_title,
                extracted_text,
                fetch_warning,
                fetched_at
            FROM web_snapshots
            WHERE source_id = ?
            ORDER BY fetched_at ASC
            """,
            [source_id],
        )

        return [
            WebSnapshotRecord(
                snapshot_id=str(row[0]),
                source_id=str(row[1]),
                original_url=str(row[2]),
                final_url=str(row[3]),
                content_type=str(row[4]),
                content_hash=str(row[5]),
                extracted_title=str(row[6]) if row[6] else None,
                extracted_text=str(row[7]),
                fetch_warning=str(row[8]) if row[8] else None,
                fetched_at=row[9],
            )
            for row in rows
        ]

    def list_indexed_document_links(self) -> list[BookmarkIndexedDocumentLinkRecord]:
        rows = self._database.fetchall(
            """
            SELECT
                bookmark_sources.id,
                bookmark_sources.normalized_url,
                bookmark_sources.folder_path_json,
                COALESCE(
                    bookmark_import_items.content_type,
                    web_snapshots.content_type,
                    'text/html'
                ) AS content_type,
                COALESCE(
                    bookmark_import_items.final_url,
                    web_snapshots.final_url,
                    bookmark_sources.original_url
                ) AS open_url
            FROM bookmark_import_items
            INNER JOIN bookmark_sources
                ON bookmark_sources.id = bookmark_import_items.source_id
            LEFT JOIN web_snapshots
                ON web_snapshots.id = bookmark_import_items.snapshot_id
            WHERE bookmark_import_items.status = 'indexed'
            ORDER BY bookmark_import_items.updated_at DESC
            """
        )

        return [
            BookmarkIndexedDocumentLinkRecord(
                source_id=str(row[0]),
                normalized_url=str(row[1]),
                folder_path_json=str(row[2]),
                content_type=str(row[3]),
                open_url=str(row[4]),
            )
            for row in rows
        ]

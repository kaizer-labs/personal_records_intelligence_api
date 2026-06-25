from __future__ import annotations

from dataclasses import dataclass
import json
from uuid import uuid4

from app.db.connection import DatabaseManager


@dataclass(frozen=True)
class QueryRunRecord:
    query_run_id: str
    conversation_id: str | None
    question: str
    query_type: str
    answer_mode: str
    model: str
    answer_text: str
    status: str
    warning_count: int
    created_at: object


@dataclass(frozen=True)
class QueryRunSourceRecord:
    query_run_id: str
    citation_index: int
    document_id: str
    folder_name: str
    document_name: str
    relative_path: str
    excerpt: str
    score: float
    open_url: str | None


@dataclass(frozen=True)
class QueryRunWarningRecord:
    query_run_id: str
    warning_code: str | None
    message: str


@dataclass(frozen=True)
class AnswerValidationRecord:
    query_run_id: str
    validator_name: str
    status: str
    details_json: str


class AuditRepository:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    def create_query_run(
        self,
        *,
        conversation_id: str | None,
        question: str,
        selected_folders: list[str],
        query_type: str,
        answer_mode: str,
        model: str,
        answer_text: str,
        status: str,
        warning_count: int,
    ) -> str:
        query_run_id = str(uuid4())
        self._database.execute(
            """
            INSERT INTO query_runs (
                id,
                conversation_id,
                question,
                selected_folders_json,
                query_type,
                answer_mode,
                model,
                answer_text,
                status,
                warning_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                query_run_id,
                conversation_id,
                question,
                json.dumps(selected_folders),
                query_type,
                answer_mode,
                model,
                answer_text,
                status,
                warning_count,
            ],
        )
        return query_run_id

    def add_query_run_source(
        self,
        *,
        query_run_id: str,
        citation_index: int,
        document_id: str,
        folder_name: str,
        document_name: str,
        relative_path: str,
        excerpt: str,
        score: float,
        open_url: str | None,
    ) -> None:
        self._database.execute(
            """
            INSERT INTO query_run_sources (
                id,
                query_run_id,
                citation_index,
                document_id,
                folder_name,
                document_name,
                relative_path,
                excerpt,
                score,
                open_url
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                str(uuid4()),
                query_run_id,
                citation_index,
                document_id,
                folder_name,
                document_name,
                relative_path,
                excerpt,
                score,
                open_url,
            ],
        )

    def add_query_run_warning(
        self,
        *,
        query_run_id: str,
        message: str,
        warning_code: str | None = None,
    ) -> None:
        self._database.execute(
            """
            INSERT INTO query_run_warnings (id, query_run_id, warning_code, message)
            VALUES (?, ?, ?, ?)
            """,
            [str(uuid4()), query_run_id, warning_code, message],
        )

    def add_answer_validation(
        self,
        *,
        query_run_id: str,
        validator_name: str,
        status: str,
        details: dict[str, object],
    ) -> None:
        self._database.execute(
            """
            INSERT INTO answer_validations (id, query_run_id, validator_name, status, details_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            [str(uuid4()), query_run_id, validator_name, status, json.dumps(details)],
        )

    def list_query_runs(self) -> list[QueryRunRecord]:
        rows = self._database.fetchall(
            """
            SELECT
                id,
                conversation_id,
                question,
                query_type,
                answer_mode,
                model,
                answer_text,
                status,
                warning_count,
                created_at
            FROM query_runs
            ORDER BY created_at ASC
            """
        )

        return [
            QueryRunRecord(
                query_run_id=str(row[0]),
                conversation_id=str(row[1]) if row[1] else None,
                question=str(row[2]),
                query_type=str(row[3]),
                answer_mode=str(row[4]),
                model=str(row[5]),
                answer_text=str(row[6]),
                status=str(row[7]),
                warning_count=int(row[8]),
                created_at=row[9],
            )
            for row in rows
        ]

    def list_query_run_sources(self, query_run_id: str) -> list[QueryRunSourceRecord]:
        rows = self._database.fetchall(
            """
            SELECT
                query_run_id,
                citation_index,
                document_id,
                folder_name,
                document_name,
                relative_path,
                excerpt,
                score,
                open_url
            FROM query_run_sources
            WHERE query_run_id = ?
            ORDER BY citation_index ASC
            """,
            [query_run_id],
        )
        return [
            QueryRunSourceRecord(
                query_run_id=str(row[0]),
                citation_index=int(row[1]),
                document_id=str(row[2]),
                folder_name=str(row[3]),
                document_name=str(row[4]),
                relative_path=str(row[5]),
                excerpt=str(row[6]),
                score=float(row[7]),
                open_url=str(row[8]) if row[8] else None,
            )
            for row in rows
        ]

    def list_query_run_warnings(self, query_run_id: str) -> list[QueryRunWarningRecord]:
        rows = self._database.fetchall(
            """
            SELECT query_run_id, warning_code, message
            FROM query_run_warnings
            WHERE query_run_id = ?
            ORDER BY created_at ASC
            """,
            [query_run_id],
        )
        return [
            QueryRunWarningRecord(
                query_run_id=str(row[0]),
                warning_code=str(row[1]) if row[1] else None,
                message=str(row[2]),
            )
            for row in rows
        ]

    def list_answer_validations(self, query_run_id: str) -> list[AnswerValidationRecord]:
        rows = self._database.fetchall(
            """
            SELECT query_run_id, validator_name, status, details_json
            FROM answer_validations
            WHERE query_run_id = ?
            ORDER BY created_at ASC
            """,
            [query_run_id],
        )
        return [
            AnswerValidationRecord(
                query_run_id=str(row[0]),
                validator_name=str(row[1]),
                status=str(row[2]),
                details_json=str(row[3]),
            )
            for row in rows
        ]

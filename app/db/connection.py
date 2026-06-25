from __future__ import annotations

from pathlib import Path
import threading

import duckdb

from app.schemas.health import DatabaseHealthResponse


BOOTSTRAP_SQL = """
CREATE TABLE IF NOT EXISTS app_metadata (
    key VARCHAR PRIMARY KEY,
    value VARCHAR,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS folders (
    id VARCHAR PRIMARY KEY,
    name VARCHAR UNIQUE NOT NULL,
    origin VARCHAR NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR PRIMARY KEY,
    folder_id VARCHAR NOT NULL,
    filename VARCHAR NOT NULL,
    relative_path VARCHAR NOT NULL,
    storage_path VARCHAR NOT NULL,
    media_type VARCHAR NOT NULL,
    sha256 VARCHAR NOT NULL,
    extracted_text VARCHAR NOT NULL,
    char_count INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    source_url VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(folder_id, relative_path)
);

ALTER TABLE documents
ADD COLUMN IF NOT EXISTS processing_status VARCHAR;

ALTER TABLE documents
ADD COLUMN IF NOT EXISTS embedding_status VARCHAR;

ALTER TABLE documents
ADD COLUMN IF NOT EXISTS last_warning VARCHAR;

ALTER TABLE documents
ADD COLUMN IF NOT EXISTS source_url VARCHAR;

CREATE TABLE IF NOT EXISTS chunks (
    id VARCHAR PRIMARY KEY,
    document_id VARCHAR NOT NULL,
    chunk_index INTEGER NOT NULL,
    text VARCHAR NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(document_id, chunk_index)
);

CREATE TABLE IF NOT EXISTS chunk_embeddings (
    chunk_id VARCHAR NOT NULL,
    embedding_model VARCHAR NOT NULL,
    embedding_dimension INTEGER NOT NULL,
    embedding_json VARCHAR NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chunk_id, embedding_model)
);

CREATE TABLE IF NOT EXISTS chat_conversations (
    id VARCHAR PRIMARY KEY,
    title VARCHAR NOT NULL,
    folder_names_json VARCHAR NOT NULL DEFAULT '[]',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id VARCHAR PRIMARY KEY,
    conversation_id VARCHAR NOT NULL,
    role VARCHAR NOT NULL,
    content VARCHAR NOT NULL,
    meta VARCHAR,
    sources_json VARCHAR NOT NULL DEFAULT '[]',
    warnings_json VARCHAR NOT NULL DEFAULT '[]',
    sort_index INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(conversation_id, sort_index)
);

ALTER TABLE chat_messages
ADD COLUMN IF NOT EXISTS warnings_json VARCHAR;

CREATE TABLE IF NOT EXISTS bookmark_sources (
    id VARCHAR PRIMARY KEY,
    source_filename VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    original_url VARCHAR NOT NULL,
    normalized_url VARCHAR NOT NULL,
    folder_path_json VARCHAR NOT NULL DEFAULT '[]',
    add_date VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(normalized_url, folder_path_json)
);

CREATE TABLE IF NOT EXISTS bookmark_import_runs (
    id VARCHAR PRIMARY KEY,
    source_filename VARCHAR NOT NULL,
    total_bookmark_count INTEGER NOT NULL DEFAULT 0,
    selected_folder_paths_json VARCHAR NOT NULL DEFAULT '[]',
    status VARCHAR NOT NULL,
    warning_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS bookmark_import_items (
    id VARCHAR PRIMARY KEY,
    import_run_id VARCHAR NOT NULL,
    source_id VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    warning VARCHAR,
    final_url VARCHAR,
    content_type VARCHAR,
    snapshot_id VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(import_run_id, source_id)
);

CREATE TABLE IF NOT EXISTS web_snapshots (
    id VARCHAR PRIMARY KEY,
    source_id VARCHAR NOT NULL,
    original_url VARCHAR NOT NULL,
    final_url VARCHAR NOT NULL,
    content_type VARCHAR NOT NULL,
    content_hash VARCHAR NOT NULL,
    extracted_title VARCHAR,
    extracted_text VARCHAR NOT NULL,
    fetch_warning VARCHAR,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS extracted_records (
    id VARCHAR PRIMARY KEY,
    document_id VARCHAR NOT NULL,
    record_type VARCHAR NOT NULL,
    payload_json VARCHAR NOT NULL,
    confidence DOUBLE,
    source_page INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS facts (
    id VARCHAR PRIMARY KEY,
    document_id VARCHAR NOT NULL,
    record_id VARCHAR,
    fact_type VARCHAR NOT NULL,
    value_text VARCHAR,
    value_number DOUBLE,
    value_date DATE,
    unit VARCHAR,
    currency VARCHAR,
    confidence DOUBLE,
    source_page INTEGER,
    source_span VARCHAR,
    raw_evidence VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS query_runs (
    id VARCHAR PRIMARY KEY,
    conversation_id VARCHAR,
    question VARCHAR NOT NULL,
    selected_folders_json VARCHAR NOT NULL DEFAULT '[]',
    query_type VARCHAR NOT NULL,
    answer_mode VARCHAR NOT NULL,
    model VARCHAR NOT NULL,
    answer_text VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    warning_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS query_run_sources (
    id VARCHAR PRIMARY KEY,
    query_run_id VARCHAR NOT NULL,
    citation_index INTEGER NOT NULL,
    document_id VARCHAR NOT NULL,
    folder_name VARCHAR NOT NULL,
    document_name VARCHAR NOT NULL,
    relative_path VARCHAR NOT NULL,
    excerpt VARCHAR NOT NULL,
    score DOUBLE NOT NULL,
    open_url VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE query_run_sources
ADD COLUMN IF NOT EXISTS open_url VARCHAR;

CREATE TABLE IF NOT EXISTS query_run_warnings (
    id VARCHAR PRIMARY KEY,
    query_run_id VARCHAR NOT NULL,
    warning_code VARCHAR,
    message VARCHAR NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS answer_validations (
    id VARCHAR PRIMARY KEY,
    query_run_id VARCHAR NOT NULL,
    validator_name VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    details_json VARCHAR NOT NULL DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS calculation_runs (
    id VARCHAR PRIMARY KEY,
    query_run_id VARCHAR NOT NULL,
    calculator_key VARCHAR NOT NULL,
    inputs_json VARCHAR NOT NULL DEFAULT '{}',
    outputs_json VARCHAR NOT NULL DEFAULT '{}',
    trace_json VARCHAR NOT NULL DEFAULT '{}',
    warnings_json VARCHAR NOT NULL DEFAULT '[]',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

DELETE FROM app_metadata WHERE key IN ('bootstrap_status', 'schema_version');

INSERT INTO app_metadata (key, value)
VALUES
    ('bootstrap_status', 'ready'),
    ('schema_version', '7');
"""


class DatabaseManager:
    def __init__(self, database_path: str) -> None:
        self.database_path = Path(database_path)
        self._connection: duckdb.DuckDBPyConnection | None = None
        self._lock = threading.Lock()

    def connect(self) -> duckdb.DuckDBPyConnection:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = duckdb.connect(str(self.database_path))
        self.initialize()
        return self._connection

    def initialize(self) -> None:
        with self._lock:
            connection = self.connection
            connection.execute(BOOTSTRAP_SQL)

    @property
    def connection(self) -> duckdb.DuckDBPyConnection:
        if self._connection is None:
            raise RuntimeError("DuckDB connection has not been initialized.")
        return self._connection

    def health(self) -> DatabaseHealthResponse:
        with self._lock:
            version = self.connection.execute("SELECT version()").fetchone()
            table_count = self.connection.execute(
                """
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema = 'main'
                """
            ).fetchone()

        return DatabaseHealthResponse(
            status="ok",
            engine="duckdb",
            version=str(version[0]) if version else "unknown",
            path=str(self.database_path),
            table_count=int(table_count[0]) if table_count else 0,
        )

    def execute(self, query: str, params: list[object] | None = None) -> None:
        with self._lock:
            self.connection.execute(query, params or [])

    def fetchone(
        self,
        query: str,
        params: list[object] | None = None,
    ) -> tuple[object, ...] | None:
        with self._lock:
            return self.connection.execute(query, params or []).fetchone()

    def fetchall(
        self,
        query: str,
        params: list[object] | None = None,
    ) -> list[tuple[object, ...]]:
        with self._lock:
            return self.connection.execute(query, params or []).fetchall()

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

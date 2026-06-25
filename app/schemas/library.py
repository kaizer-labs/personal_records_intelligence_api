from typing import Literal

from pydantic import BaseModel, Field


FolderOrigin = Literal["api_examples", "browser_upload", "bookmark_import"]
FileStatus = Literal["ingested", "skipped"]
DocumentProcessingStatus = Literal["completed", "partial"]
EmbeddingStatus = Literal["completed", "failed"]


class DocumentSummary(BaseModel):
    id: str
    filename: str
    relative_path: str
    media_type: str
    char_count: int
    chunk_count: int
    processing_status: DocumentProcessingStatus = "completed"
    embedding_status: EmbeddingStatus = "completed"
    warning: str | None = None
    open_url: str | None = None
    updated_at: str


class FolderSummary(BaseModel):
    name: str
    origin: FolderOrigin
    document_count: int
    chunk_count: int
    updated_at: str
    documents: list[DocumentSummary] = Field(default_factory=list)


class ProcessedFileResult(BaseModel):
    folder_name: str
    relative_path: str
    filename: str
    status: FileStatus
    document_id: str | None = None
    char_count: int = 0
    chunk_count: int = 0
    reason: str | None = None
    warning: str | None = None


class FolderListResponse(BaseModel):
    folders: list[FolderSummary]


class FolderSyncResponse(BaseModel):
    folders: list[FolderSummary]
    processed_files: list[ProcessedFileResult]

from pydantic import BaseModel, Field


class BookmarkPreviewItem(BaseModel):
    title: str
    url: str
    folder_path: list[str] = Field(default_factory=list)
    add_date: str | None = None


class BookmarkPreviewFolder(BaseModel):
    name: str
    path: list[str]
    depth: int
    bookmark_count: int


class BookmarkImportPreviewResponse(BaseModel):
    source_filename: str | None = None
    total_bookmark_count: int
    preview_count: int
    truncated: bool
    folders: list[BookmarkPreviewFolder] = Field(default_factory=list)
    bookmarks: list[BookmarkPreviewItem] = Field(default_factory=list)


class BookmarkImportItemResponse(BaseModel):
    import_item_id: str
    source_id: str
    title: str
    original_url: str
    normalized_url: str
    folder_path: list[str] = Field(default_factory=list)
    status: str
    warning: str | None = None
    final_url: str | None = None
    content_type: str | None = None
    snapshot_id: str | None = None


class BookmarkImportRunResponse(BaseModel):
    import_run_id: str
    source_filename: str | None = None
    total_bookmark_count: int
    selected_folder_paths: list[list[str]] = Field(default_factory=list)
    status: str
    warning_count: int = 0
    queued_count: int = 0
    indexed_count: int = 0
    failed_count: int = 0
    items: list[BookmarkImportItemResponse] = Field(default_factory=list)

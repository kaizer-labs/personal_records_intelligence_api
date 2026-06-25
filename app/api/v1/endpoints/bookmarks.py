import json

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from starlette.concurrency import run_in_threadpool

from app.deps import BookmarkServiceDep
from app.schemas.bookmarks import BookmarkImportPreviewResponse, BookmarkImportRunResponse

router = APIRouter(prefix="/api/bookmarks", tags=["bookmarks"])


@router.post("/imports/preview", response_model=BookmarkImportPreviewResponse)
async def preview_bookmark_import(
    bookmark_service: BookmarkServiceDep,
    bookmark_file: UploadFile = File(...),
    max_bookmarks: int = Query(default=100, ge=1, le=1000),
) -> BookmarkImportPreviewResponse:
    try:
        return await run_in_threadpool(
            bookmark_service.preview_import,
            html_bytes=await bookmark_file.read(),
            source_filename=bookmark_file.filename,
            max_bookmarks=max_bookmarks,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/imports", response_model=BookmarkImportRunResponse, status_code=201)
async def create_bookmark_import_run(
    bookmark_service: BookmarkServiceDep,
    bookmark_file: UploadFile = File(...),
    selected_folder_paths_json: str = Form(default="[]"),
) -> BookmarkImportRunResponse:
    try:
        selected_folder_paths = _parse_selected_folder_paths(selected_folder_paths_json)
        return await run_in_threadpool(
            bookmark_service.create_import_run,
            html_bytes=await bookmark_file.read(),
            source_filename=bookmark_file.filename,
            selected_folder_paths=selected_folder_paths,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/imports/{import_run_id}", response_model=BookmarkImportRunResponse)
async def get_bookmark_import_run(
    import_run_id: str,
    bookmark_service: BookmarkServiceDep,
) -> BookmarkImportRunResponse:
    import_run = bookmark_service.get_import_run(import_run_id)
    if import_run is None:
        raise HTTPException(status_code=404, detail="Bookmark import run not found.")
    return import_run


@router.post("/imports/{import_run_id}/execute", response_model=BookmarkImportRunResponse)
async def execute_bookmark_import_run(
    import_run_id: str,
    bookmark_service: BookmarkServiceDep,
    batch_size: int = Query(default=25, ge=1, le=100),
) -> BookmarkImportRunResponse:
    import_run = await run_in_threadpool(
        bookmark_service.execute_import_run,
        import_run_id,
        batch_size=batch_size,
    )
    if import_run is None:
        raise HTTPException(status_code=404, detail="Bookmark import run not found.")
    return import_run


def _parse_selected_folder_paths(selected_folder_paths_json: str) -> list[list[str]]:
    try:
        parsed = json.loads(selected_folder_paths_json)
    except json.JSONDecodeError as error:
        raise ValueError("selected_folder_paths_json must be valid JSON.") from error

    if not isinstance(parsed, list):
        raise ValueError("selected_folder_paths_json must be a list of folder path arrays.")

    normalized_paths: list[list[str]] = []
    for item in parsed:
        if not isinstance(item, list) or not all(isinstance(segment, str) for segment in item):
            raise ValueError("selected_folder_paths_json must be a list of folder path arrays.")
        normalized_paths.append(item)

    return normalized_paths

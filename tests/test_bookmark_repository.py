from __future__ import annotations

import json

from app.db.connection import DatabaseManager
from app.repositories.bookmarks import BookmarkRepository


def test_bookmark_repository_persists_sources_runs_items_and_snapshots(
    database: DatabaseManager,
) -> None:
    repository = BookmarkRepository(database)

    first_source_id = repository.upsert_source(
        source_filename="bookmarks_4_13_26.html",
        title="Coinbase System Design Interview: The Complete Guide",
        original_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
        normalized_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
        folder_path=["Bookmarks Bar", "System Design References"],
        add_date="1770401738",
    )
    second_source_id = repository.upsert_source(
        source_filename="bookmarks_4_13_26.html",
        title="Caching for System Design Interviews | Hello Interview System Design in a Hurry",
        original_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        normalized_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        folder_path=["Bookmarks Bar", "System Design References"],
        add_date="1770402018",
    )

    sources = repository.list_sources()
    sources_by_id = {source.source_id: source for source in sources}
    assert set(sources_by_id) == {first_source_id, second_source_id}
    assert (
        sources_by_id[first_source_id].folder_path_json
        == '["Bookmarks Bar", "System Design References"]'
    )

    import_run_id = repository.create_import_run(
        source_filename="bookmarks_4_13_26.html",
        total_bookmark_count=1000,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
        status="queued",
    )
    first_item_id = repository.add_import_item(
        import_run_id=import_run_id,
        source_id=first_source_id,
        status="queued",
    )
    second_item_id = repository.add_import_item(
        import_run_id=import_run_id,
        source_id=second_source_id,
        status="queued",
    )

    snapshot_id = repository.create_web_snapshot(
        source_id=first_source_id,
        original_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
        final_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
        content_type="text/html",
        content_hash="hash-coinbase",
        extracted_title="Coinbase System Design Interview: The Complete Guide",
        extracted_text="Coinbase systems interview content",
        fetch_warning=None,
    )

    repository.update_import_item_result(
        import_item_id=first_item_id,
        status="indexed",
        warning=None,
        final_url="https://www.systemdesignhandbook.com/guides/coinbase-system-design-interview/",
        content_type="text/html",
        snapshot_id=snapshot_id,
    )
    repository.update_import_item_result(
        import_item_id=second_item_id,
        status="failed",
        warning="Request timed out while fetching bookmark target.",
        final_url=None,
        content_type=None,
        snapshot_id=None,
    )
    repository.update_import_run(
        import_run_id=import_run_id,
        status="partial",
        warning_count=1,
    )

    import_run = repository.get_import_run(import_run_id)
    assert import_run is not None
    assert import_run.source_filename == "bookmarks_4_13_26.html"
    assert import_run.total_bookmark_count == 1000
    assert json.loads(import_run.selected_folder_paths_json) == [
        ["Bookmarks Bar", "System Design References"]
    ]
    assert import_run.status == "partial"
    assert import_run.warning_count == 1

    items = repository.list_import_items(import_run_id)
    items_by_id = {item.import_item_id: item for item in items}
    assert set(items_by_id) == {first_item_id, second_item_id}
    assert items_by_id[first_item_id].title == "Coinbase System Design Interview: The Complete Guide"
    assert items_by_id[first_item_id].status == "indexed"
    assert items_by_id[first_item_id].snapshot_id == snapshot_id
    assert items_by_id[second_item_id].status == "failed"
    assert (
        items_by_id[second_item_id].warning
        == "Request timed out while fetching bookmark target."
    )

    snapshots = repository.list_snapshots(first_source_id)
    assert len(snapshots) == 1
    assert snapshots[0].snapshot_id == snapshot_id
    assert snapshots[0].content_hash == "hash-coinbase"


def test_bookmark_repository_upserts_existing_source_for_same_folder_path(
    database: DatabaseManager,
) -> None:
    repository = BookmarkRepository(database)

    first_source_id = repository.upsert_source(
        source_filename="bookmarks_4_13_26.html",
        title="Original title",
        original_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching?utm_source=test",
        normalized_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        folder_path=["Bookmarks Bar", "System Design References"],
        add_date="1770402018",
    )
    same_source_id = repository.upsert_source(
        source_filename="bookmarks_refreshed.html",
        title="Updated title",
        original_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        normalized_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        folder_path=["Bookmarks Bar", "System Design References"],
        add_date="1770402999",
    )

    assert same_source_id == first_source_id

    sources = repository.list_sources()
    assert len(sources) == 1
    assert sources[0].source_filename == "bookmarks_refreshed.html"
    assert sources[0].title == "Updated title"
    assert sources[0].add_date == "1770402999"


def test_bookmark_repository_returns_none_for_missing_import_run_and_reuses_item(
    database: DatabaseManager,
) -> None:
    repository = BookmarkRepository(database)

    source_id = repository.upsert_source(
        source_filename="bookmarks_4_13_26.html",
        title="Caching for System Design Interviews | Hello Interview System Design in a Hurry",
        original_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        normalized_url="https://www.hellointerview.com/learn/system-design/core-concepts/caching",
        folder_path=["Bookmarks Bar", "System Design References"],
        add_date="1770402018",
    )
    import_run_id = repository.create_import_run(
        source_filename="bookmarks_4_13_26.html",
        total_bookmark_count=1,
        selected_folder_paths=[["Bookmarks Bar", "System Design References"]],
        status="queued",
    )

    first_item_id = repository.add_import_item(
        import_run_id=import_run_id,
        source_id=source_id,
        status="queued",
    )
    same_item_id = repository.add_import_item(
        import_run_id=import_run_id,
        source_id=source_id,
        status="queued",
    )

    assert repository.get_import_run("missing-run-id") is None
    assert same_item_id == first_item_id

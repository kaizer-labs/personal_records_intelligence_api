from __future__ import annotations

import json

from app.db.connection import DatabaseManager
from app.repositories.audit import AuditRepository


def test_audit_repository_records_query_runs_sources_warnings_and_validations(
    database: DatabaseManager,
) -> None:
    repository = AuditRepository(database)

    query_run_id = repository.create_query_run(
        conversation_id="conv-1",
        question="What renews next?",
        selected_folders=["Finance"],
        query_type="semantic_search",
        answer_mode="retrieval",
        model="chat-model",
        answer_text="The gym renews on January 15.",
        status="completed",
        warning_count=1,
    )
    repository.add_query_run_source(
        query_run_id=query_run_id,
        citation_index=1,
        document_id="doc-1",
        folder_name="Finance",
        document_name="gym.pdf",
        relative_path="gym.pdf",
        excerpt="Renewal date January 15.",
        score=4.5,
        open_url="https://example.com/gym",
    )
    repository.add_query_run_warning(
        query_run_id=query_run_id,
        warning_code="lexical_only",
        message="Semantic ranking is temporarily unavailable.",
    )
    repository.add_answer_validation(
        query_run_id=query_run_id,
        validator_name="chat_response_contract",
        status="passed",
        details={"source_count": 1, "warning_count": 1},
    )

    runs = repository.list_query_runs()
    assert len(runs) == 1
    assert runs[0].query_run_id == query_run_id
    assert runs[0].conversation_id == "conv-1"
    assert runs[0].warning_count == 1

    sources = repository.list_query_run_sources(query_run_id)
    assert len(sources) == 1
    assert sources[0].document_name == "gym.pdf"
    assert sources[0].open_url == "https://example.com/gym"

    warnings = repository.list_query_run_warnings(query_run_id)
    assert warnings[0].warning_code == "lexical_only"

    validations = repository.list_answer_validations(query_run_id)
    assert validations[0].validator_name == "chat_response_contract"
    assert json.loads(validations[0].details_json) == {"source_count": 1, "warning_count": 1}
